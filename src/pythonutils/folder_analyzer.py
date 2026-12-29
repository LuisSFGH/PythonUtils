"""Analyze directory sizes and recursive file counts."""
import argparse
import csv
import os
import stat
import sys
from pathlib import Path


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


def analyze_folder(root):
    """Return recursive size/file counts, scan errors, and skipped-entry count."""
    root = Path(root).resolve()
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
    print(f"\nDirectory: {root}")
    print("-" * 90)
    print(f"{'SIZE':>15} {'FILES':>12}   FOLDER")
    print("-" * 90)
    for folder, size, count in rows:
        print(f"{format_size(size):>15} {count:>12,}   {report_label(folder, root)}")
    total_size, total_files = results[root]
    print("-" * 90)
    print(f"Total size       : {format_size(total_size)}")
    print(f"Total bytes      : {total_size:,}")
    print(f"Total files      : {total_files:,}")
    print(f"Total subfolders : {len(results) - 1:,}")
    return rows


def export_csv(filename, root, results, rows, force=False):
    """Write report rows followed by recursive root totals."""
    mode = "w" if force else "x"
    with open(filename, mode, newline="", encoding="utf-8-sig",
              errors="backslashreplace") as file:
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", help="Directory to analyze")
    parser.add_argument("--all", action="store_true", help="Show nested folders")
    parser.add_argument("--csv", metavar="FILENAME", help="Export report to CSV")
    parser.add_argument("--force", action="store_true",
                        help="Allow overwriting an existing CSV report")
    args = parser.parse_args()
    if args.force and not args.csv:
        parser.error("--force requires --csv")

    # Redirected Windows streams or surrogate-escaped Linux filenames may
    # contain characters the destination encoding cannot represent.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")

    root = Path(args.folder).expanduser().resolve()
    if not root.is_dir():
        parser.error(f"Invalid directory: {root}")
    # Fail before a long scan; export_csv still guards against later creation.
    if args.csv and not args.force and os.path.lexists(args.csv):
        parser.error(f"{args.csv} already exists. Use --force to overwrite.")
    print(f"Analyzing {root}...")
    results, errors, skipped = analyze_folder(root)
    rows = display_results(root, results, args.all)

    if skipped:
        print(f"WARNING: Skipped {skipped:,} symbolic link(s) or unsafe directory "
              "reparse point(s). Their targets are excluded.", file=sys.stderr)
    if errors:
        print(f"WARNING: {len(errors)} scanning errors. Totals may be incomplete.",
              file=sys.stderr)
        for error in errors[:10]:
            print(f"  {error}", file=sys.stderr)
        if len(errors) > 10:
            print(f"  ... {len(errors) - 10} additional errors.", file=sys.stderr)

    if args.csv:
        try:
            export_csv(args.csv, root, results, rows, force=args.force)
        except FileExistsError as error:
            parser.exit(1, f"CSV export failed: {error}. Use --force to overwrite.\n")
        except OSError as error:
            parser.exit(1, f"CSV export failed: {error}\n")
        print(f"CSV report saved to: {args.csv}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
