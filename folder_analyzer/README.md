# Folder Analyzer

A cross-platform Python utility for analyzing directory sizes, file counts and disk space distribution.

## Features

- Recursive directory sizes and file counts, including direct files.
- Size-sorted reports with binary units (KiB, MiB, GiB, TiB).
- Optional reports for nested directories and CSV export.
- Permission error and skipped-entry warnings on stderr.
- Root-level file totals in the console and CSV reports.
- Safe CSV creation: existing reports are protected unless --force is supplied.
- No external dependencies.

## Requirements

Python 3.9 or later on Windows, Linux or macOS.

## Usage

Run from the folder_analyzer directory:

```powershell
python folder_analyzer.py "C:\Documents"
python folder_analyzer.py "C:\Documents" --all
python folder_analyzer.py "C:\Documents" --csv report.csv
python folder_analyzer.py "C:\Documents" --csv report.csv --force
python folder_analyzer.py --help
```

## Testing

```bash
python -m unittest discover -s tests -v
```

## Limitations

Sizes represent logical file lengths, not physical disk allocation. Hard-linked files are counted once per directory entry. Symbolic links and directory reparse points that redirect traversal (such as Windows junctions) are skipped and counted in a warning. Non-name-surrogate reparse tags, including cloud placeholder tags, are not deliberately skipped; hydration or access can still fail. Missing or zero reparse tags are skipped conservatively. Inaccessible files or directories may cause incomplete statistics and a nonzero exit code. Warnings are emitted before CSV export. Characters that cannot be represented in the console or UTF-8 CSV are shown as backslash escapes. The default report includes a synthetic (files in root) row when the root contains files; its rows add up to the total. Nested report rows overlap; do not add them together to calculate total size. Export outside the scanned directory if you do not want an existing report included in the measured totals.
