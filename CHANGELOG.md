# Changelog

## 0.2.1

### Added

- `--version` displays the installed PythonUtils version.
- Reversible relative path IDs in CSV and JSON, with an absolute root ID in JSON.
- Regression tests for root replacement, filename collisions and version metadata.

### Fixed

- Resolve the selected scan root only once and validate its identity before
  traversal and after scanning, rather than silently scanning a replacement root.
- Distinguish actual paths whose readable labels collide after escaping or CSV
  formula protection.

### Compatibility

- Schema v2 is retained with additive fields: CSV appends `Path ID`; JSON adds
  `root_path_id` and row-level `path_id`. Strict consumers must accommodate them.
- Python 3.9+ and zero third-party runtime dependencies remain unchanged.
- A live scan is not a security sandbox or snapshot.

## 0.2.0

### Added

- JSON schema v2 with recursive totals, typed rows, scan status, skipped-link counts and individual error messages.
- CSV schema v2 with row types, scan completion status, error and skipped-link counts, and schema version.
- Regression tests for changing directories, report metadata, ambiguous labels and output failures.

### Fixed

- Descriptor-relative, non-following directory traversal where supported; directory identity validation before and after path-based scanning on other platforms.
- Clear failures for changed directories and output errors, including full redirected output destinations.
- Distinguishable directory, root-file and summary rows in console and CSV reports.
- Atomic report publication, safer destinations, and no-following of output links; existing reports are not truncated when a write fails.

### Compatibility

- CSV schema v2 is a breaking change from the original four-column format. Consumers must use the new column names and Row Type field.
- `--csv` and `--json` are mutually exclusive; `--force` is supported by both.
- Python 3.9+ and zero third-party runtime dependencies are unchanged.
- Path-based scanning is not a security sandbox; see the [documented limitations](docs/folder_analyzer.md#limitations).

## 0.1.0

- Initial packaged Folder Analyzer with console/CSV reporting, recursive file counts and logical file sizes, cross-platform install instructions and CI.
