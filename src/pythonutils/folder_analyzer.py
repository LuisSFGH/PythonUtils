"""Analyze directory sizes and recursive file counts."""
import argparse
import base64
from contextlib import contextmanager
import csv
import errno
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

from pythonutils import __version__

# Characters that can move the cursor, add lines, or reorder terminal text.
_CONTROL_CODES = (
    *range(0x20), *range(0x7F, 0xA0), 0x2028, 0x2029,
    *range(0x202A, 0x202F), *range(0x2066, 0x206A),
)
_CONSOLE_ESCAPES = {
    code: chr(code).encode("unicode_escape").decode("ascii")
    for code in _CONTROL_CODES
}


def console_text(value):
    """Escape control characters so untrusted names cannot alter the console."""
    return str(value).translate(_CONSOLE_ESCAPES)


def format_size(size):
    """Convert bytes to readable binary units."""
    if size < 1024:
        return f"{size:,} B"

    divisor = 1024
    for unit in ("KiB", "MiB", "GiB", "TiB"):
        # Round to hundredths without losing precision for large integers.
        hundredths = (size * 100 + divisor // 2) // divisor
        if hundredths < 102400 or unit == "TiB":
            whole, fraction = divmod(hundredths, 100)
            return f"{whole:,}.{fraction:02d} {unit}"
        divisor *= 1024


def is_unsafe_directory_reparse_point(info):
    """Skip Windows name-surrogate reparse points that can redirect traversal."""
    if not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return False
    tag = getattr(info, "st_reparse_tag", 0)
    # The name-surrogate bit covers junctions and other directory redirects.
    # An absent or zero tag is skipped conservatively.
    return not tag or bool(tag & 0x20000000)


def _prepare_root(root):
    """Resolve the selected root once and capture its non-following identity."""
    try:
        root = Path(root).expanduser().resolve()
        info = root.lstat()
        expected = _identity(info)
        _verify_directory(info, expected, root)
        return root, expected
    except (OSError, RuntimeError, ValueError) as error:
        raise NotADirectoryError(errno.ENOTDIR, str(error), str(root)) from error


def resolve_root(root):
    """Resolve an explicitly selected scan directory, with clean path errors."""
    return _prepare_root(root)[0]


def _supports_fd_scan():
    return (os.open in os.supports_dir_fd and os.scandir in os.supports_fd
            and hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW"))


def _directory_flags():
    return os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _identity(info):
    return info.st_dev, info.st_ino


def _verify_directory(info, expected, folder):
    if (not stat.S_ISDIR(info.st_mode)
            or is_unsafe_directory_reparse_point(info)
            or _identity(info) != expected):
        raise OSError(errno.EIO, "Directory changed or became unsafe during scan", str(folder))


@contextmanager
def _scan_entries(folder, root, root_fd, expected):
    if root_fd is None:
        # Windows and other path-only platforms: reject changed entries before
        # opening and recheck afterwards. This is not an atomic no-follow open.
        _verify_directory(folder.lstat(), expected, folder)
        with os.scandir(folder) as entries:
            yield entries
        _verify_directory(folder.lstat(), expected, folder)
        return

    # Anchor every lookup to the opened root and disallow links at every
    # component. Reopen one component at a time to avoid holding an FD per
    # pending directory (or per depth).
    fd = os.dup(root_fd)
    try:
        for component in folder.relative_to(root).parts:
            next_fd = os.open(component, _directory_flags(), dir_fd=fd)
            os.close(fd)
            fd = next_fd
        _verify_directory(os.fstat(fd), expected, folder)
        with os.scandir(fd) as entries:
            yield entries
    finally:
        os.close(fd)


def analyze_folder(root):
    """Return recursive size/file counts, scan errors, and skipped-entry count.

    Raise NotADirectoryError if root is missing, invalid, or is not a directory.
    """
    root, expected = _prepare_root(root)
    return _analyze_resolved_folder(root, expected)


def _analyze_resolved_folder(root, expected_root):
    """Scan only the previously resolved and identified root."""
    results = {root: [0, 0]}
    errors = []
    skipped = 0
    root_fd = None
    try:
        _verify_directory(root.lstat(), expected_root, root)
        if _supports_fd_scan():
            root_fd = os.open(root, _directory_flags())
            _verify_directory(os.fstat(root_fd), expected_root, root)
        pending = [(root, expected_root)]
        while pending:
            folder, expected = pending.pop()
            # Commit entries only after the directory's scan and final
            # validation succeed. Avoid publishing data from a changed path.
            size = count = local_skipped = 0
            children = []
            try:
                with _scan_entries(folder, root, root_fd, expected) as entries:
                    for entry in entries:
                        entry_path = folder / entry.name
                        try:
                            if entry.is_symlink():
                                local_skipped += 1
                                continue
                            info = entry.stat(follow_symlinks=False)
                            if stat.S_ISDIR(info.st_mode):
                                if is_unsafe_directory_reparse_point(info):
                                    local_skipped += 1
                                    continue
                                # Windows DirEntry.stat may omit inode/device
                                # identity. Obtain it from lstat for revalidation.
                                if root_fd is None:
                                    info = entry_path.lstat()
                                    _verify_directory(info, _identity(info), entry_path)
                                children.append((entry_path, _identity(info)))
                            elif stat.S_ISREG(info.st_mode):
                                size += info.st_size
                                count += 1
                        except OSError as error:
                            errors.append(f"{entry_path}: {error}")
                results[folder] = [size, count]
                skipped += local_skipped
                for subfolder, identity in children:
                    results[subfolder] = [0, 0]
                    pending.append((subfolder, identity))
            except OSError as error:
                errors.append(f"{folder}: {error}")
        # If the original root was renamed/replaced after opening, report the
        # change even when descriptor-based traversal stayed on the old inode.
        _verify_directory(root.lstat(), expected_root, root)
    except OSError as error:
        errors.append(f"{root}: {error}")
    finally:
        if root_fd is not None:
            os.close(root_fd)

    for folder in reversed(list(results)):
        if folder != root:
            size, count = results[folder]
            results[folder.parent][0] += size
            results[folder.parent][1] += count
    return results, errors, skipped


def report_label(folder, root):
    return "(files in root)" if folder == root else str(folder.relative_to(root))


def display_results(root, results, show_all=False):
    """Print a table sorted by recursive size and return its rows."""
    rows = [
        (folder, size, count)
        for folder, (size, count) in results.items()
        if folder != root and (show_all or folder.parent == root)
    ]
    # Root-level file totals are not included in any child directory.
    root_size, root_count = results[root]
    for folder, (size, count) in results.items():
        if folder != root and folder.parent == root:
            root_size -= size
            root_count -= count
    if root_count:
        rows.append((root, root_size, root_count))

    rows.sort(key=lambda row: (-row[1], report_label(row[0], root)))
    print(f"\nDirectory: {console_text(root)}")
    print("-" * 90)
    print(f"{'SIZE':>15} {'FILES':>12}   {'TYPE':<12} FOLDER")
    print("-" * 90)
    for folder, size, count in rows:
        label = console_text(report_label(folder, root))
        print(f"{format_size(size):>15} {count:>12,}   {_row_type(folder, root):<12} {label}")
    total_size, total_files = results[root]
    print("-" * 90)
    print(f"Total size       : {format_size(total_size)}")
    print(f"Total bytes      : {total_size:,}")
    print(f"Total files      : {total_files:,}")
    print(f"Total subfolders : {len(results) - 1:,}")
    return rows


def validate_report_path(filename, force=False, option="--csv"):
    """Return a destination path without following its final component."""
    if not filename:
        raise ValueError(f"{option} requires a file name")
    path = Path(filename)
    if os.name == "nt":
        # Reject DOS devices, alternate data streams, and ambiguous names.
        isreserved = getattr(os.path, "isreserved", None)
        reserved = (isreserved(path.name) if isreserved else
                    path.is_reserved() or ":" in path.name or
                    path.name.endswith((".", " ")))
        if reserved:
            raise ValueError(f"{filename} is a reserved or unsafe file name")
    if not path.parent.is_dir():
        raise ValueError(f"Directory does not exist: {path.parent}")
    # Resolve the parent, not the output entry itself.
    path = path.parent.resolve() / path.name
    try:
        info = path.lstat()
    except FileNotFoundError:
        return path
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError(f"{filename} is a symbolic link or reparse point, not a safe report destination")
    if stat.S_ISDIR(info.st_mode):
        raise ValueError(f"{filename} is a directory, not a file name")
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"{filename} is not a regular file")
    if not force:
        raise FileExistsError(f"{filename} already exists")
    return path


def validate_csv_path(filename, force=False):
    """Validate a CSV destination (public compatibility wrapper)."""
    return validate_report_path(filename, force)


@contextmanager
def _atomic_report(filename, force, option, encoding):
    """Stage and publish a report without opening or truncating its destination."""
    path = validate_report_path(filename, force, option)
    temporary = None
    try:
        # Stage in the same directory so publishing cannot cross filesystems.
        with tempfile.NamedTemporaryFile(
            mode="w", dir=path.parent, prefix=".folder-analyzer-",
            suffix=".tmp", delete=False, newline="", encoding=encoding,
            errors="backslashreplace",
        ) as file:
            temporary = Path(file.name)
            yield file
            file.flush()
            os.fsync(file.fileno())

        # Check again in case the destination changed while writing.
        validate_report_path(path, force, option)
        if force:
            # Replace the directory entry, never write through a link.
            os.replace(temporary, path)
            temporary = None
        elif os.name == "nt":
            # Windows rename fails if the destination already exists.
            os.rename(temporary, path)
            temporary = None
        else:
            # POSIX rename would overwrite. An exclusive hard-link creation
            # publishes atomically and refuses a concurrently created target.
            os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


REPORT_SCHEMA_VERSION = 2
CSV_HEADER = [
    "Row Type", "Folder", "Size in Bytes", "Readable Size", "Total Files",
    "Scan Status", "Scan Errors", "Skipped Links", "Schema Version", "Path ID",
]


def _row_type(folder, root):
    return "ROOT_FILES" if folder == root else "DIRECTORY"


def _scan_status(errors):
    return "incomplete" if errors else "complete"


def _path_id(path):
    """Encode a native path string losslessly, separately from display labels."""
    raw = str(path).encode("utf-8", "surrogatepass")
    return "path:" + base64.urlsafe_b64encode(raw).decode("ascii")


def _csv_text(text):
    # Prevent spreadsheet formulas in user-controlled filenames.
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r", "\n")) else text


def export_csv(filename, root, results, rows, force=False, errors=(), skipped=0):
    """Publish CSV schema v2, with scan metadata on its SUMMARY row."""
    with _atomic_report(filename, force, "--csv", "utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(CSV_HEADER)
        for folder, size, count in rows:
            relative = _csv_text(report_label(folder, root))
            writer.writerow([_row_type(folder, root), relative, size,
                             format_size(size), count, "", "", "", REPORT_SCHEMA_VERSION,
                             _path_id(folder.relative_to(root))])
        size, count = results[root]
        writer.writerow(["SUMMARY", "TOTAL", size, format_size(size), count,
                         _scan_status(errors), len(errors), skipped, REPORT_SCHEMA_VERSION, ""])


def _json_text(text):
    # Preserve Unicode but represent surrogate-escaped filesystem bytes as
    # literal backslash escapes instead of unpaired JSON surrogates.
    return str(text).encode("utf-8", "backslashreplace").decode("utf-8")


def export_json(filename, root, results, rows, force=False, errors=(), skipped=0,
                show_all=False):
    """Publish a structured report, including individual scan errors."""
    size, count = results[root]
    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "root": _json_text(root),
        "root_path_id": _path_id(root),
        "status": _scan_status(errors),
        "total_bytes": size,
        "total_files": count,
        "total_subfolders": len(results) - 1,
        "scan_errors": len(errors),
        "skipped_links": skipped,
        "errors": [_json_text(error) for error in errors],
        "include_nested": show_all,
        "rows": [
            {"row_type": _row_type(folder, root),
             "folder": _json_text(folder.relative_to(root)),
             "path_id": _path_id(folder.relative_to(root)),
             "size_bytes": size, "readable_size": format_size(size),
             "file_count": count}
            for folder, size, count in rows
        ],
    }
    with _atomic_report(filename, force, "--json", "utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)
        file.write("\n")


def csv_path_problem(filename, force=False, option="--csv"):
    """Return why a report destination cannot be used, or None."""
    try:
        validate_report_path(filename, force, option)
    except FileExistsError as error:
        return f"{error}. Use --force to overwrite."
    except (OSError, RuntimeError, ValueError) as error:
        return str(error)
    return None


def main():
    """Run the command-line tool and return its exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"PythonUtils {__version__}")
    parser.add_argument("folder", help="Directory to analyze")
    parser.add_argument("--all", action="store_true", help="Show nested folders")
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument("--csv", metavar="FILENAME", help="Export report to CSV")
    formats.add_argument("--json", metavar="FILENAME", help="Export report to JSON")
    parser.add_argument("--force", action="store_true",
                        help="Allow replacing an existing report")
    args = parser.parse_args()
    if args.force and args.csv is None and args.json is None:
        parser.error("--force requires --csv or --json")

    # Redirected Windows streams or surrogate-escaped Linux filenames may
    # contain characters the destination encoding cannot represent.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")

    try:
        try:
            code = run(parser, args)
        finally:
            # Check buffered output even if run() raises SystemExit.
            sys.stdout.flush()
        return code
    except OSError as error:
        closed_pipe = isinstance(error, BrokenPipeError) or (
            os.name == "nt" and error.errno == errno.EINVAL
        )
        # Redirect the failed stream so interpreter shutdown does not retry
        # buffered writes and replace exit code 1 with exit code 120.
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            try:
                os.dup2(devnull, sys.stdout.fileno())
            finally:
                os.close(devnull)
        except (OSError, ValueError):
            pass
        try:
            if not closed_pipe:
                print(f"Output failed: {console_text(error)}", file=sys.stderr)
            if args.csv is not None or args.json is not None:
                prefix = "Output closed early. " if closed_pipe else ""
                print(f"WARNING: {prefix}The requested report may not have been saved.",
                      file=sys.stderr)
        except OSError:
            pass
        return 1


def run(parser, args):
    """Validate arguments, scan, and report. Return the exit code."""
    try:
        root, expected_root = _prepare_root(args.folder)
    except NotADirectoryError as error:
        parser.error(f"Invalid directory: {console_text(error)}")
    # Fail before a long scan; export_csv still guards against later creation.
    filename = args.csv if args.csv is not None else args.json
    option = "--csv" if args.csv is not None else "--json"
    if filename is not None:
        problem = csv_path_problem(filename, args.force, option)
        if problem:
            parser.error(console_text(problem))
    print(f"Analyzing {console_text(root)}...")
    try:
        results, errors, skipped = _analyze_resolved_folder(root, expected_root)
    except NotADirectoryError as error:
        parser.exit(1, f"Scan failed: {console_text(error)}\n")
    rows = display_results(root, results, args.all)

    if skipped:
        print(f"WARNING: Skipped {skipped:,} symbolic link(s) or unsafe directory "
              "reparse point(s). Their targets are excluded.", file=sys.stderr)
    if errors:
        print(f"WARNING: {len(errors)} scanning errors. Totals may be incomplete.",
              file=sys.stderr)
        for error in errors[:10]:
            print(f"  {console_text(error)}", file=sys.stderr)
        if len(errors) > 10:
            print(f"  ... {len(errors) - 10} additional errors.", file=sys.stderr)

    if filename is not None:
        kind = "CSV" if args.csv is not None else "JSON"
        try:
            if args.csv is not None:
                export_csv(filename, root, results, rows, force=args.force,
                           errors=errors, skipped=skipped)
            else:
                export_json(filename, root, results, rows, force=args.force,
                            errors=errors, skipped=skipped, show_all=args.all)
        except FileExistsError as error:
            parser.exit(1, f"{kind} export failed: {console_text(error)}. Use --force to overwrite.\n")
        except (OSError, RuntimeError, ValueError) as error:
            parser.exit(1, f"{kind} export failed: {console_text(error)}\n")
        print(f"{kind} report saved to: {console_text(filename)}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
