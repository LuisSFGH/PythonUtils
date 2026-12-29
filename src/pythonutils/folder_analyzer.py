"""Analyze directory sizes and recursive file counts."""
import argparse
import csv
import errno
import os
import stat
import sys
import tempfile
from pathlib import Path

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


def resolve_root(root):
    """Resolve an explicitly selected scan directory, with clean path errors."""
    try:
        root = Path(root).expanduser().resolve()
        if root.is_dir():
            return root
    except (OSError, RuntimeError, ValueError) as error:
        raise NotADirectoryError(errno.ENOTDIR, str(error), str(root)) from error
    raise NotADirectoryError(errno.ENOTDIR, "Not a directory", str(root))


def analyze_folder(root):
    """Return recursive size/file counts, scan errors, and skipped-entry count.

    Raise NotADirectoryError if root is missing, invalid, or is not a directory.
    """
    root = resolve_root(root)
    results = {root: [0, 0]}
    pending = [root]
    errors = []
    skipped = 0

    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            skipped += 1
                            continue
                        info = entry.stat(follow_symlinks=False)
                        if stat.S_ISDIR(info.st_mode):
                            if is_unsafe_directory_reparse_point(info):
                                skipped += 1
                                continue
                            subfolder = Path(entry.path)
                            results[subfolder] = [0, 0]
                            pending.append(subfolder)
                        elif stat.S_ISREG(info.st_mode):
                            results[folder][0] += info.st_size
                            results[folder][1] += 1
                    except OSError as error:
                        errors.append(f"{entry.path}: {error}")
        except OSError as error:
            errors.append(f"{folder}: {error}")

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
    print(f"{'SIZE':>15} {'FILES':>12}   FOLDER")
    print("-" * 90)
    for folder, size, count in rows:
        label = console_text(report_label(folder, root))
        print(f"{format_size(size):>15} {count:>12,}   {label}")
    total_size, total_files = results[root]
    print("-" * 90)
    print(f"Total size       : {format_size(total_size)}")
    print(f"Total bytes      : {total_size:,}")
    print(f"Total files      : {total_files:,}")
    print(f"Total subfolders : {len(results) - 1:,}")
    return rows


def validate_csv_path(filename, force=False):
    """Return a destination path without following its final component."""
    if not filename:
        raise ValueError("--csv requires a file name")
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
        raise ValueError(f"{filename} is a symbolic link or reparse point, not a safe CSV destination")
    if stat.S_ISDIR(info.st_mode):
        raise ValueError(f"{filename} is a directory, not a file name")
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"{filename} is not a regular file")
    if not force:
        raise FileExistsError(f"{filename} already exists")
    return path


def export_csv(filename, root, results, rows, force=False):
    """Publish a complete CSV without opening or truncating its destination."""
    path = validate_csv_path(filename, force)
    temporary = None
    try:
        # Stage in the same directory so publishing cannot cross filesystems.
        with tempfile.NamedTemporaryFile(
            mode="w", dir=path.parent, prefix=".folder-analyzer-",
            suffix=".tmp", delete=False, newline="", encoding="utf-8-sig",
            errors="backslashreplace",
        ) as file:
            temporary = Path(file.name)
            writer = csv.writer(file)
            writer.writerow(["Folder", "Size in Bytes", "Readable Size", "Total Files"])
            for folder, size, count in rows:
                relative = report_label(folder, root)
                # Prevent spreadsheet formulas in user-controlled filenames.
                if relative.startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
                    relative = "'" + relative
                writer.writerow([relative, size, format_size(size), count])
            size, count = results[root]
            writer.writerow(["TOTAL", size, format_size(size), count])
            file.flush()
            os.fsync(file.fileno())

        # Check again in case the destination changed while writing.
        validate_csv_path(path, force)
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


def csv_path_problem(filename, force=False):
    """Return why a CSV path cannot be used, or None if it looks usable."""
    try:
        validate_csv_path(filename, force)
    except FileExistsError as error:
        return f"{error}. Use --force to overwrite."
    except (OSError, RuntimeError, ValueError) as error:
        return str(error)
    return None


def main():
    """Run the command-line tool and return its exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", help="Directory to analyze")
    parser.add_argument("--all", action="store_true", help="Show nested folders")
    parser.add_argument("--csv", metavar="FILENAME", help="Export report to CSV")
    parser.add_argument("--force", action="store_true",
                        help="Allow overwriting an existing CSV report")
    args = parser.parse_args()
    if args.force and args.csv is None:
        parser.error("--force requires --csv")

    # Redirected Windows streams or surrogate-escaped Linux filenames may
    # contain characters the destination encoding cannot represent.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")

    try:
        code = run(parser, args)
        sys.stdout.flush()
        return code
    except OSError as error:
        # Windows can report a closed pipe as EINVAL instead of EPIPE.
        closed_pipe = isinstance(error, BrokenPipeError) or (
            os.name == "nt" and error.errno == errno.EINVAL
        )
        if not closed_pipe:
            raise
        # The reader (such as head) stopped early. Discard remaining output so
        # Python does not fail again when it flushes stdout at exit.
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        os.close(devnull)
        if args.csv:
            print("WARNING: Output closed early. The CSV report may not have been "
                  "saved.", file=sys.stderr)
        return 1


def run(parser, args):
    """Validate arguments, scan, and report. Return the exit code."""
    try:
        root = resolve_root(args.folder)
    except NotADirectoryError as error:
        parser.error(f"Invalid directory: {console_text(error)}")
    # Fail before a long scan; export_csv still guards against later creation.
    if args.csv is not None:
        problem = csv_path_problem(args.csv, args.force)
        if problem:
            parser.error(console_text(problem))
    print(f"Analyzing {console_text(root)}...")
    try:
        results, errors, skipped = analyze_folder(root)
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

    if args.csv is not None:
        try:
            export_csv(args.csv, root, results, rows, force=args.force)
        except FileExistsError as error:
            parser.exit(1, f"CSV export failed: {console_text(error)}. Use --force to overwrite.\n")
        except (OSError, RuntimeError, ValueError) as error:
            parser.exit(1, f"CSV export failed: {console_text(error)}\n")
        print(f"CSV report saved to: {console_text(args.csv)}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
