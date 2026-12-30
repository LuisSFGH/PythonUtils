# PythonUtils

Cross-platform Python utilities for filesystem analysis and automation. The first
utility, Folder Analyzer, helps administrators and data engineers understand
directory contents, track logical file sizes, and export results for scripts
and reporting workflows.

Current package version: **0.2.1**. See [GitHub Releases](https://github.com/LuisSFGH/PythonUtils/releases) for published versions.

## Available utilities

| Tool | What it does |
|---|---|
| [Folder Analyzer](docs/folder_analyzer.md) | Calculates recursive directory sizes and file counts, displays first-level folders by default, and optionally exports CSV or JSON reports |

## Features

- Recursive logical file sizes, regular file counts and overall subfolder counts.
- First-level directory rows by default, with recursive totals; `--all` displays
  nested directory rows as well.
- Separate root-file rows, descending size sorting and human-readable binary
  units (KiB, MiB, GiB and TiB).
- CSV and JSON schema v2 exports with typed rows, scan completion status,
  error counts and skipped-link counts; JSON also includes error messages.
- Directory identity checks, safer link handling and atomic report publication.
- Existing report files are protected from accidental replacement unless
  `--force` is explicitly supplied.
- Unicode filename support with escaped output for unrepresentable characters.
- Reversible path IDs in CSV and JSON for unambiguous automation.

Use Folder Analyzer for capacity inventory, backup directory size checks,
filesystem housekeeping and automated storage reporting. It measures logical
file sizes, not physical disk space or backup integrity.

## Requirements

- Python 3.9 or later.
- Windows, Linux or macOS.
- Git if installing from the repository.
- No third-party runtime dependencies. Installation from source requires the
  build tooling specified in `pyproject.toml`.

## What changed in 0.2.1

- Resolve the selected scan root once and verify its identity before traversal
  and after scanning; report detected replacements as incomplete.
- Add reversible path identifiers to CSV and JSON, even when readable folder
  labels collide after escaping or spreadsheet formula protection.
- Add `folder-analyzer --version` and regression tests for both fixes.

**Compatibility:** schema version remains 2. CSV appends the `Path ID` column;
JSON adds `root_path_id` and row-level `path_id`. Consumers that require an exact
number of columns or reject unknown keys must update their parsers. See
[report formats](docs/folder_analyzer.md#report-formats).

## What changed in 0.2.0

- Safer directory traversal, including detection of replaced directories.
- Explicit scan completion status and unambiguous directory and summary rows.
- Structured JSON reports for automation, alongside CSV schema v2.
- Clear output-failure messages and atomic report publication.

**CSV compatibility:** version 0.2.0 changes the CSV columns. Consumers of
the previous four-column format need to update their parsers.
See the [report format documentation](docs/folder_analyzer.md#report-formats)
and [changelog](CHANGELOG.md).

## Install and run

Choose your system: [Windows](#windows) · [Linux](#linux) · [macOS](#macos)

Each guide installs PythonUtils in a virtual environment (`.venv`), a private
folder that keeps it separate from your other Python packages.

### Windows

Use PowerShell.

1. Install [Python](https://www.python.org/downloads/windows/) and
   [Git](https://git-scm.com/download/win), then open a new PowerShell window
   and check both:

   ```powershell
   py --version
   git --version
   ```

2. Download and install PythonUtils:

   ```powershell
   git clone https://github.com/LuisSFGH/PythonUtils.git
   cd PythonUtils
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install .
   ```

3. Analyze a folder:

   ```powershell
   .\.venv\Scripts\folder-analyzer.exe "C:\Documents"
   .\.venv\Scripts\folder-analyzer.exe "$HOME\Downloads" --csv report.csv
   ```

To type just `folder-analyzer`, activate the environment first. Do this once in
each new PowerShell window:

```powershell
.\.venv\Scripts\Activate.ps1
folder-analyzer "C:\Documents"
```

If PowerShell says running scripts is disabled, use the full
`.\.venv\Scripts\folder-analyzer.exe` path instead. It needs no activation.

**Trailing backslash:** write `"C:\My Files"`, not `"C:\My Files\"`. The final
`\"` can be read as part of the folder name.

### Linux

1. Install Python and Git:

   ```bash
   # Debian or Ubuntu
   sudo apt update && sudo apt install python3 python3-venv git

   # Fedora
   sudo dnf install python3 git
   ```

2. Check that Python is 3.9 or later:

   ```bash
   python3 --version
   ```

3. Download and install PythonUtils:

   ```bash
   git clone https://github.com/LuisSFGH/PythonUtils.git
   cd PythonUtils
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install .
   ```

4. Analyze a folder:

   ```bash
   folder-analyzer ~/Documents
   folder-analyzer /var/log --csv report.csv
   ```

In each new terminal, run `source .venv/bin/activate` from the PythonUtils
folder first.

Some system folders need administrator access. If you see permission warnings
and are allowed to read those folders, run the tool with `sudo` and its full
path:

```bash
sudo .venv/bin/folder-analyzer /var/log
```

### macOS

Use the Terminal app.

1. Install Python from [python.org](https://www.python.org/downloads/macos/),
   or with [Homebrew](https://brew.sh/):

   ```bash
   brew install python git
   ```

2. Check both. If macOS offers to install the command line developer tools,
   accept; they include Git.

   ```bash
   python3 --version
   git --version
   ```

3. Download and install PythonUtils:

   ```bash
   git clone https://github.com/LuisSFGH/PythonUtils.git
   cd PythonUtils
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install .
   ```

4. Analyze a folder:

   ```bash
   folder-analyzer ~/Downloads
   folder-analyzer ~/Documents --csv report.csv
   ```

In each new Terminal window, run `source .venv/bin/activate` from the
PythonUtils folder first.

If you see `Operation not permitted`, macOS is protecting that folder. You can
allow Terminal under **System Settings > Privacy & Security > Full Disk
Access**, then reopen Terminal. This gives every program you run in Terminal
access to those files, so turn it off again if you no longer need it.

## Command-line reference

```text
folder-analyzer FOLDER [--all] [--csv FILENAME | --json FILENAME] [--force]
folder-analyzer --version
```

| Argument | Description |
|---|---|
| `FOLDER` | Existing directory to analyze |
| `--all` | Display nested directory rows alongside first-level rows |
| `--csv FILENAME` | Save a CSV report (schema v2) |
| `--json FILENAME` | Save a structured JSON report (schema v2) |
| `--force` | Replace an existing regular report file; requires `--csv` or `--json` |
| `--help` | Display command-line help |
| `--version` | Display the installed PythonUtils version and exit |

CSV and JSON exports are mutually exclusive for a single invocation.
The normal console report is displayed even when a file export is requested.

## Usage examples

These examples assume the virtual environment is active. Use an existing
directory that you have permission to read.

### Windows (PowerShell)

```powershell
# First-level directory rows with recursive totals
folder-analyzer "$HOME\Documents"

# Display nested directories
folder-analyzer "$HOME\Documents" --all

# CSV or JSON report
folder-analyzer "$HOME\Documents" --csv report.csv
folder-analyzer "$HOME\Documents" --json report.json

# Replace an existing regular JSON report
folder-analyzer "$HOME\Documents" --json report.json --force
```

### Linux and macOS

```bash
# First-level directory rows with recursive totals
folder-analyzer "$HOME/Documents"

# Display nested directories
folder-analyzer "$HOME/Documents" --all

# Export CSV or JSON, including nested rows
folder-analyzer "$HOME/Documents" --csv report.csv
folder-analyzer "$HOME/Documents" --all --json report.json

# Replace an existing regular CSV report
folder-analyzer "$HOME/Documents" --csv report.csv --force
```

Use `python -m pythonutils.folder_analyzer FOLDER` if you prefer to invoke the
installed module. For unattended jobs, use the full path to the virtual
environment's Python executable or console script rather than relying on
shell activation.

### Sample console output

Illustrative output corresponding to the sample reports:

```text
Analyzing /example...

Directory: /example
------------------------------------------------------------------------------------------
           SIZE        FILES   TYPE         FOLDER
------------------------------------------------------------------------------------------
       1.00 GiB           20   DIRECTORY    Database Backups
       5.00 MiB           50   DIRECTORY    Documents
------------------------------------------------------------------------------------------
Total size       : 1.00 GiB
Total bytes      : 1,078,984,704
Total files      : 70
Total subfolders : 2
```

## Report formats

- [Sample CSV report](examples/sample_report.csv): tabular data for spreadsheets
  and downstream processing. Use `Row Type` to identify the `SUMMARY` row
  containing status, error counts and skipped-link counts.
- [Sample JSON report](examples/sample_report.json): structured data for
  automation, with numeric totals, `schema_version`, `status`, `scan_errors`,
  `skipped_links`, `errors` and typed `rows`.

The default rows add up to the total. With `--all`, recursive rows overlap;
use the CSV `SUMMARY` row or JSON top-level totals rather than adding all
rows. The `ROOT_FILES` row represents files directly in the selected root;
`DIRECTORY` identifies a subfolder.

See [report formats](docs/folder_analyzer.md#report-formats) for the full schema,
encoding details and CSV v2 compatibility information. Use the reversible
`Path ID` or `path_id` for directory identification within each report instead
of the readable folder label.

## Automation readiness

### Exit codes

| Code | Meaning | Recommended action |
|---|---|---|
| 0 | Scan completed without detected errors; requested export succeeded | Validate metadata and consume the report |
| 1 | Scan was incomplete, export failed, or console output failed/closed early | Retain diagnostics; do not treat the report as a successful inventory |
| 2 | Invalid arguments or unusable report destination | Correct configuration before retrying |

The console warnings are written to stderr. A report can exist even when the
command returns 1, and a previous report can remain when a later export fails.
Check the process exit code before consuming a report. Then check its schema
version and completion status. `complete` means no scan errors were detected;
intentionally skipped links may still be present in the metadata.

### Bash and PowerShell checks

Run these in a trusted working directory outside the scanned folder. Each job
should choose a fresh report name (the examples use `report.json`); an existing
file is rejected unless `--force` is specified.

```bash
if folder-analyzer "$HOME/Documents" --json report.json; then
    python - <<'PY'
import json
from pathlib import Path

data = json.loads(Path("report.json").read_text(encoding="utf-8"))
if data.get("schema_version") != 2 or data.get("status") != "complete":
    raise SystemExit("Unexpected schema or incomplete scan")
PY
else
    rc=$?
    echo "Folder Analyzer failed (exit $rc)" >&2
    exit "$rc"
fi
```

The `if` condition handles nonzero exit codes even when the script uses
`set -e`. The metadata check also returns nonzero for an unexpected schema or
incomplete report.

```powershell
folder-analyzer "$HOME\Documents" --json report.json
$rc = $LASTEXITCODE
if ($rc -ne 0) {
    [Console]::Error.WriteLine("Folder Analyzer failed (exit $rc)")
    exit $rc
}
$data = Get-Content -Raw -LiteralPath report.json -ErrorAction Stop |
    ConvertFrom-Json -ErrorAction Stop
if ($data.schema_version -ne 2 -or $data.status -ne "complete") {
    [Console]::Error.WriteLine("Unexpected schema or incomplete scan")
    exit 1
}
```

### Python example: validate and consume a JSON report

Run the script with PythonUtils installed in the same environment. It uses no
third-party packages, creates a fresh temporary report, rejects failed or
incomplete scans, and reads the top-level totals (including when `--all` is used).
Choose a scan directory outside the temporary report directory.

```python
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

folder = Path.home() / "Documents"

with TemporaryDirectory(prefix="pythonutils-") as temp_dir:
    report = Path(temp_dir) / "inventory.json"
    result = subprocess.run(
        [
            sys.executable, "-m", "pythonutils.folder_analyzer",
            str(folder), "--all", "--json", str(report),
        ],
        check=False,
    )

    if result.returncode != 0:
        raise SystemExit(result.returncode)

    data = json.loads(report.read_text(encoding="utf-8"))
    if data.get("schema_version") != 2 or data.get("status") != "complete":
        raise SystemExit("Unexpected schema or incomplete scan")

    print("Bytes:", data["total_bytes"])
    print("Files:", data["total_files"])
    print("Subfolders:", data["total_subfolders"])
    print("Skipped links:", data["skipped_links"])
```

The temporary report is cleaned up when the script exits. For scheduled audit
jobs that need historical reports, use a dedicated report directory and a
unique filename per run; retain exit codes, stderr and incomplete reports
separately. JSON can be consumed by standard Python, ETL processes or monitoring
scripts without scraping console text.

## Filesystem safety and limitations

- Logical file lengths are not allocated disk space; hard-linked regular
  files are counted per directory entry.
- Symbolic links and unsafe directory reparse points are skipped. A scan may
  be incomplete due to inaccessible or changed entries.
- The selected root is resolved once and checked for identity changes.
- This is a live scan, not a point-in-time filesystem snapshot. Descriptor-
  relative traversal is used where available; path-based checks are not an
  atomic security boundary against hostile concurrent filesystem changes.
- Report destinations must be new paths or, with `--force`, existing regular
  files. Symbolic-link and unsafe reparse-point destinations are rejected.
- Reports are staged in a temporary file and published atomically; a failed
  write does not truncate an existing report. Filesystems must support the
  required publication operation.
- Save reports in a trusted directory outside the scan root to avoid including
  existing reports in the inventory.

See [Folder Analyzer documentation](docs/folder_analyzer.md#limitations) for
details and [report file safety](docs/folder_analyzer.md#report-file-safety)
for export limitations.

## Update

From the PythonUtils folder:

```powershell
# Windows
git pull
.\.venv\Scripts\python.exe -m pip install --upgrade .
```

```bash
# Linux or macOS
git pull
.venv/bin/python -m pip install --upgrade .
```

## Uninstall

Delete the PythonUtils folder. The virtual environment is inside it. Move any
CSV and JSON reports you want to keep first.

## Troubleshooting

| Problem | Solution |
|---|---|
| `py` is not recognized (Windows) | Try `python` instead, or reinstall Python from python.org and open a new window |
| `folder-analyzer` is not recognized or not found | Activate the virtual environment, or use the full path to the command inside `.venv` |
| `externally-managed-environment` (Linux, macOS) | Create and activate the virtual environment before running `pip install` |
| `ensurepip is not available` (Debian, Ubuntu) | Run `sudo apt install python3-venv`, then create `.venv` again |
| Report already exists | Choose a new filename, or add `--force` to intentionally replace an existing regular file |
| Scan reports incomplete totals | Check stderr, review permissions and concurrent filesystem changes, and rerun before consuming the report |
| Invalid report destination | Choose a trusted existing parent directory and a new or regular file path; do not use symbolic links or special files |
| `--csv` and `--json` used together | Choose one format per invocation |

## Run the tests

Install the package in editable mode, so your code changes take effect without
reinstalling, then run the tests from the PythonUtils folder:

```powershell
# Windows
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m unittest discover -v
```

```bash
# Linux or macOS
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e .
.venv/bin/python -m unittest discover -v
```

Verify the installed version with `folder-analyzer --version`.

GitHub Actions runs the tests on Windows and Linux with Python 3.9 and 3.13,
and macOS with Python 3.13, for each pull request and push to `main`.
Platform-specific tests may be skipped when a feature is unavailable.
See [CI workflow results](https://github.com/LuisSFGH/PythonUtils/actions).

## License

[MIT](LICENSE)
