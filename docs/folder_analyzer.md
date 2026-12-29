# Folder Analyzer

Reports folder sizes, file counts and disk space distribution. See the
[installation guide](../README.md#install-and-run) for Windows, Linux and macOS.

## Command line

The commands below assume the virtual environment is active. Quote any path
that contains spaces.

```text
folder-analyzer FOLDER [--all] [--csv FILENAME | --json FILENAME] [--force]
```

| Option | What it does |
|---|---|
| `FOLDER` | Directory to analyze |
| `--all` | Include nested folders, not just the first level |
| `--csv FILENAME` | Also save the report as a CSV file (schema v2) |
| `--json FILENAME` | Also save a structured JSON report (schema v2) |
| `--force` | Allow the selected report format to replace an existing regular file |
| `--help` | Show help |

| Task | Windows | Linux and macOS |
|---|---|---|
| Analyze a folder | `folder-analyzer "C:\Documents"` | `folder-analyzer ~/Documents` |
| Include nested folders | `folder-analyzer "C:\Documents" --all` | `folder-analyzer ~/Documents --all` |
| Save a CSV | `folder-analyzer "C:\Documents" --csv report.csv` | `folder-analyzer ~/Documents --csv report.csv` |
| Save JSON | `folder-analyzer "C:\Documents" --json report.json` | `folder-analyzer ~/Documents --json report.json` |
| Replace a CSV | `folder-analyzer "C:\Documents" --csv report.csv --force` | `folder-analyzer ~/Documents --csv report.csv --force` |

You can also run it as a module: `python -m pythonutils.folder_analyzer FOLDER`.

## Report formats

Choose at most one of `--csv` and `--json` per invocation.
Version 0.2.0 introduces a new CSV schema; consumers of the old four-column
CSV must update their parsers. See [sample CSV](../examples/sample_report.csv)
and [sample JSON](../examples/sample_report.json).

### CSV schema v2

| Column | Meaning |
|---|---|
| Row Type | `DIRECTORY`, `ROOT_FILES`, or `SUMMARY` |
| Folder | Relative folder label; root files use `(files in root)` and the summary uses `TOTAL` |
| Size in Bytes | Logical file bytes |
| Readable Size | Formatted binary size |
| Total Files | Number of regular file entries |
| Scan Status | `complete` or `incomplete` on the summary row |
| Scan Errors | Number of scan errors on the summary row |
| Skipped Links | Number of intentionally skipped links/reparse points on the summary row |
| Schema Version | `2` |

Use Row Type rather than the Folder label to identify summary rows. For
example, a real folder named TOTAL is still a DIRECTORY. Metadata is on the
final SUMMARY row; directory sizes may be incomplete whenever that row says
incomplete. The console also displays the row type.

### JSON schema v2

The JSON report includes the root, schema version, status, recursive byte and
file totals, subfolder count, number of scan errors and skipped links, error
messages, whether nested rows were requested, and typed rows with numeric
counts. ROOT_FILES uses the relative path `.`. JSON totals are top-level
fields rather than an extra row. JSON strings preserve normal Unicode and
represent non-UTF-8 filesystem bytes using literal backslash escapes.

A complete report means no scan errors were detected, not that all links were
followed or that the filesystem was unchanged. An incomplete report is still
exported (if requested) with exit code 1. With `--all`, recursive directory
rows overlap and must not be added together.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Completed; skipped links do not change this |
| 1 | Some items could not be read, a report export failed, or console output failed or was closed early |
| 2 | Invalid arguments, including an unusable report path or an existing report without `--force` |

Warnings go to stderr, so redirecting the report to a file leaves them on screen.

### Report file safety

- A report destination must be a new path or, with `--force`, an existing regular
  file. Symbolic links, Windows reparse-point destinations, special files and
  reserved Windows file names are rejected.
- Reports are written to a temporary file in the destination directory and
  published only after the write, flush and file sync succeed. A failed write
  or publish does not truncate an existing report.
- `--force` replaces the destination directory entry rather than modifying
  its contents in place. Other hard links to the old file keep their contents.
  The replacement is a new file and may have different permissions or metadata.
- Without `--force`, Windows uses a non-overwriting rename; POSIX uses an
  exclusive hard-link creation. Filesystems that do not support the required
  operation fail safely rather than risk overwriting an existing report.
- Use a trusted destination directory. This is not a security boundary against
  concurrent changes to parent directories by other processes. An abrupt process
  termination can leave a temporary `.folder-analyzer-*.tmp` file behind.

## Python

```python
from pythonutils.folder_analyzer import analyze_folder, format_size

results, errors, skipped = analyze_folder(".")
for folder, (size, count) in results.items():
    print(folder, format_size(size), count)
```

- `results` maps each folder's `Path` to `[size_in_bytes, file_count]`, including
  everything in its subfolders.
- `analyze_folder` raises `NotADirectoryError` if the path is missing or is not a
  directory or cannot be resolved.
- `errors` lists the items that could not be read.
- `skipped` is the number of links that were not followed.

## Limitations

- Sizes are logical file lengths, not physical disk allocation. Hard-linked
  files are counted once per directory entry.
- Symbolic links and directory reparse points that redirect traversal (such as
  Windows junctions) are skipped and counted in a warning. Missing or zero
  reparse tags are skipped conservatively.
- Cloud placeholder folders are not deliberately skipped, but access can still
  fail.
- Inaccessible or changed files or directories may cause incomplete statistics.
  This is a live scan, not a point-in-time snapshot.
- On platforms supporting descriptor-relative opens (including Linux and
  macOS), the scanner anchors traversal to an open root directory, opens
  each relative component without following links and checks directory
  identity. On platforms without those APIs (including Windows), it checks
  directory identity and reparse metadata before and after path-based
  enumeration and discards a directory's collected rows if validation fails.
  Path-based checks cannot guarantee an atomic no-follow open. Neither
  approach is a security sandbox against hostile changes to the filesystem.
- Characters the console or CSV cannot represent are shown as backslash escapes.
  Control characters, such as line breaks, are escaped in the console but kept
  in the CSV.
- The default report's rows add up to the total. It includes a
  `(files in root)` row when the root contains files. Rows overlap with `--all`,
  so do not add those together.
- Save reports outside the scanned folder if you do not want an existing report
  included in the totals.
