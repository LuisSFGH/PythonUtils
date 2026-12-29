# PythonUtils

Cross-platform Python utilities for filesystem analysis and automation.
Version 0.2.0 works on Windows, Linux and macOS with Python 3.9 or later,
and has no third-party runtime dependencies.

| Tool | What it does |
|---|---|
| [Folder Analyzer](docs/folder_analyzer.md) | Reports the size and file count of every folder in a directory, with optional CSV or JSON export |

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
CSV reports you want to keep first.

## Troubleshooting

| Problem | Solution |
|---|---|
| `py` is not recognized (Windows) | Try `python` instead, or reinstall Python from python.org and open a new window |
| `folder-analyzer` is not recognized or not found | Activate the virtual environment, or use the full path to the command inside `.venv` |
| `externally-managed-environment` (Linux, macOS) | Create and activate the virtual environment before running `pip install` |
| `ensurepip is not available` (Debian, Ubuntu) | Run `sudo apt install python3-venv`, then create `.venv` again |
| `report.csv already exists` | Choose another file name, or add `--force` to replace it |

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

GitHub Actions runs the same tests on Windows, Linux and macOS for each pull
request and each push to `main`.

## License

[MIT](LICENSE)
