# Folder Analyzer

A cross-platform Python utility for analyzing directory sizes, file counts and disk space distribution.

## Features

- Recursive directory sizes and file counts, including direct files.
- Size-sorted reports with binary units (KiB, MiB, GiB, TiB).
- Optional reports for nested directories and CSV export.
- Permission error reporting and symbolic link and junction protection.
- No external dependencies.

## Requirements

Python 3.9 or later on Windows, Linux or macOS.

## Usage

Run from the folder_analyzer directory:

```powershell
python folder_analyzer.py "C:\Documents"
python folder_analyzer.py "C:\Documents" --all
python folder_analyzer.py "C:\Documents" --csv report.csv
python folder_analyzer.py --help
```

## Testing

```bash
python -m unittest discover -s tests -v
```

## Limitations

Sizes represent logical file lengths, not physical disk allocation. Hard-linked files are counted once per directory entry. Links and Windows directory reparse points are skipped. Inaccessible files or directories may cause incomplete statistics and a nonzero exit code. Nested report rows overlap; do not add them together to calculate total size.
