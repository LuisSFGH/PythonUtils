# Folder Analyzer

Reports folder sizes, file counts and disk space distribution. See the
[installation guide](../README.md#install-and-run) for Windows, Linux and macOS.

## Command line

The commands below assume the virtual environment is active. Quote any path
that contains spaces.

```text
folder-analyzer FOLDER [--all] [--csv FILENAME] [--force]
```

| Option | What it does |
|---|---|
| `FOLDER` | Directory to analyze |
| `--all` | Include nested folders, not just the first level |
| `--csv FILENAME` | Also save the report as a CSV file |
| `--force` | Allow `--csv` to replace an existing regular file |
| `--help` | Show help |

| Task | Windows | Linux and macOS |
|---|---|---|
| Analyze a folder | `folder-analyzer "C:\Documents"` | `folder-analyzer ~/Documents` |
| Include nested folders | `folder-analyzer "C:\Documents" --all` | `folder-analyzer ~/Documents --all` |
| Save a CSV | `folder-analyzer "C:\Documents" --csv report.csv` | `folder-analyzer ~/Documents --csv report.csv` |
| Replace a CSV | `folder-analyzer "C:\Documents" --csv report.csv --force` | `folder-analyzer ~/Documents --csv report.csv --force` |

You can also run it as a module: `python -m pythonutils.folder_analyzer FOLDER`.

See [sample_report.csv](../examples/sample_report.csv) for an example report.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Completed; skipped links do not change this |
| 1 | Some items could not be read, the CSV export failed, or the output was closed early (for example, by `head`) |
| 2 | Invalid arguments, including an unusable CSV path or an existing CSV without `--force` |

Warnings go to stderr, so redirecting the report to a file leaves them on screen.

### CSV file safety

- A CSV destination must be a new path or, with `--force`, an existing regular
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
- Inaccessible files or directories may cause incomplete statistics.
- Characters the console or CSV cannot represent are shown as backslash escapes.
  Control characters, such as line breaks, are escaped in the console but kept
  in the CSV.
- The default report's rows add up to the total. It includes a
  `(files in root)` row when the root contains files. Rows overlap with `--all`,
  so do not add those together.
- Save the CSV outside the scanned folder if you do not want an existing report
  included in the totals.
