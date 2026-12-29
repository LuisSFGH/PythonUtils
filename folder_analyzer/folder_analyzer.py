"""Analyze directory sizes and recursive file counts."""
import argparse
import csv
import os
import stat
from pathlib import Path


def format_size(size):
    """Convert bytes to readable binary units."""
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:,.2f} {unit}"
        size /= 1024


def analyze_folder(root):
    """Return recursive size and file counts, plus scanning errors."""
    root = Path(root).resolve()
    results = {root: [0, 0]}
    pending = [root]
    errors = []

    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        info = entry.stat(follow_symlinks=False)
                        if stat.S_ISDIR(info.st_mode):
                            if getattr(info, "st_file_attributes", 0) & 0x400:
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
    return results, errors


def display_results(root, results, show_all=False):
    """Print a table sorted by recursive size and return its rows."""
    rows = [
        (folder, size, count)
        for folder, (size, count) in results.items()
        if folder != root and (show_all or folder.parent == root)
    ]
    rows.sort(key=lambda row: (-row[1], str(row[0])))
    print(f"\nDirectory: {root}")
    print("-" * 90)
    print(f"{'SIZE':>15} {'FILES':>12}   FOLDER")
    print("-" * 90)
    for folder, size, count in rows:
        print(f"{format_size(size):>15} {count:>12,}   {folder.relative_to(root)}")
    total_size, total_files = results[root]
    print("-" * 90)
    print(f"Total size       : {format_size(total_size)}")
    print(f"Total bytes      : {total_size:,}")
    print(f"Total files      : {total_files:,}")
    print(f"Total subfolders : {len(results) - 1:,}")
    return rows


def export_csv(filename, root, results, rows):
    """Write report rows followed by recursive root totals."""
    with open(filename, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(["Folder", "Size in Bytes", "Readable Size", "Total Files"])
        for folder, size, count in rows:
            relative = str(folder.relative_to(root))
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
    args = parser.parse_args()
    root = Path(args.folder).expanduser().resolve()
    if not root.is_dir():
        parser.error(f"Invalid directory: {root}")
    print(f"Analyzing {root}...")
    results, errors = analyze_folder(root)
    rows = display_results(root, results, args.all)
    if args.csv:
        try:
            export_csv(args.csv, root, results, rows)
        except OSError as error:
            parser.exit(1, f"CSV export failed: {error}\n")
        print(f"CSV report saved to: {args.csv}")
    if errors:
        print(f"\nWARNING: {len(errors)} scanning errors. Totals may be incomplete.")
        for error in errors[:10]:
            print(f"  {error}")
        if len(errors) > 10:
            print(f"  ... {len(errors) - 10} additional errors.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
