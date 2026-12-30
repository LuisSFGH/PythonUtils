import base64
import contextlib
import csv
import io
from importlib import metadata
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pythonutils import folder_analyzer as module
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pythonutils.folder_analyzer import (
    analyze_folder, console_text, display_results, export_csv, format_size,
    is_unsafe_directory_reparse_point, main, validate_csv_path, export_json,
)


class FolderAnalyzerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / "scan"
        self.root.mkdir()
        self.report = self.root.parent / "report.csv"

    def populate(self):
        (self.root / "a" / "nested").mkdir(parents=True)
        (self.root / "empty").mkdir()
        (self.root / "direct").write_bytes(b"123")
        (self.root / "a" / "item").write_bytes(b"12")
        (self.root / "a" / "nested" / "item").write_bytes(b"12345")

    def run_cli(self, *args, encoding="utf-8"):
        return subprocess.run(
            [sys.executable, "-m", "pythonutils.folder_analyzer", str(self.root), *map(str, args)],
            env={**os.environ, "PYTHONIOENCODING": encoding + ":strict"},
            capture_output=True, encoding=encoding, check=False, timeout=10,
        )

    def read_csv(self):
        with self.report.open(encoding="utf-8-sig", newline="") as file:
            return list(csv.reader(file))

    def test_empty(self):
        results, errors, skipped = analyze_folder(self.root)
        self.assertEqual(results, {self.root: [0, 0]})
        self.assertFalse(errors)
        self.assertEqual(skipped, 0)

    def test_version_without_folder(self):
        result = subprocess.run(
            [sys.executable, "-m", "pythonutils.folder_analyzer", "--version"],
            capture_output=True, text=True, check=False, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "PythonUtils 0.2.1")
        self.assertFalse(result.stderr)

    def test_package_version_matches_installed_metadata(self):
        # CI installs the project. A source-only PYTHONPATH run can omit
        # distribution metadata; verify it when the package is installed.
        try:
            version = metadata.version("pythonutils")
        except metadata.PackageNotFoundError:
            self.skipTest("Distribution metadata not installed")
        from pythonutils import __version__
        self.assertEqual(version, __version__)

    def test_cli_root_replaced_with_regular_directory_after_validation(self):
        original_scan = module._analyze_resolved_folder

        def replace_root(root, expected):
            self.root.rename(self.root.parent / "original")
            self.root.mkdir()
            (self.root / "unrelated.txt").write_bytes(b"x" * 4000)
            return original_scan(root, expected)

        report = self.report.with_suffix(".json")
        args = ["folder-analyzer", str(self.root), "--json", str(report)]
        with patch.object(sys, "argv", args), patch.object(
            module, "_analyze_resolved_folder", side_effect=replace_root,
        ), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(), 1)
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["root"], str(self.root))
        self.assertEqual(data["total_bytes"], 0)
        self.assertEqual(data["total_files"], 0)
        self.assertEqual(data["status"], "incomplete")
        self.assertGreater(data["scan_errors"], 0)

    def test_cli_root_replaced_with_symlink_after_validation(self):
        outside = self.root.parent / "outside"
        outside.mkdir()
        (outside / "unrelated.txt").write_bytes(b"x" * 4000)
        probe = self.root.parent / "probe"
        try:
            probe.symlink_to(outside, target_is_directory=True)
            probe.unlink()
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic links not supported")
        original_scan = module._analyze_resolved_folder

        def replace_root(root, expected):
            self.root.rename(self.root.parent / "original")
            self.root.symlink_to(outside, target_is_directory=True)
            return original_scan(root, expected)

        report = self.report.with_suffix(".json")
        args = ["folder-analyzer", str(self.root), "--json", str(report)]
        with patch.object(sys, "argv", args), patch.object(
            module, "_analyze_resolved_folder", side_effect=replace_root,
        ), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(), 1)
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["root"], str(self.root))
        self.assertEqual(data["total_bytes"], 0)
        self.assertEqual(data["total_files"], 0)
        self.assertEqual(data["status"], "incomplete")
        self.assertGreater(data["scan_errors"], 0)
        self.assertFalse(data["rows"])

    def test_public_api_does_not_reresolve_prepared_root(self):
        original_scan = module._analyze_resolved_folder

        def replace_root(root, expected):
            self.root.rename(self.root.parent / "original")
            self.root.mkdir()
            (self.root / "other.txt").write_bytes(b"other")
            return original_scan(root, expected)

        with patch.object(module, "_analyze_resolved_folder", side_effect=replace_root):
            results, errors, skipped = analyze_folder(self.root)
        self.assertEqual(results, {self.root: [0, 0]})
        self.assertTrue(errors)
        self.assertEqual(skipped, 0)

    def test_user_selected_root_symlink_still_resolves(self):
        alias = self.root.parent / "alias"
        try:
            alias.symlink_to(self.root, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic links not supported")
        (self.root / "direct.txt").write_bytes(b"abc")
        results, errors, skipped = analyze_folder(alias)
        self.assertEqual(results, {self.root: [3, 1]})
        self.assertFalse(errors)
        self.assertEqual(skipped, 0)

    @unittest.skipUnless(module._supports_fd_scan(), "Descriptor-relative scanning")
    def test_root_identity_rechecked_after_scan(self):
        original_entries = module._scan_entries

        @contextlib.contextmanager
        def replace_after_scan(folder, root, root_fd, expected):
            with original_entries(folder, root, root_fd, expected) as entries:
                yield entries
            if folder == self.root:
                self.root.rename(self.root.parent / "original")
                self.root.mkdir()
                (self.root / "unrelated.txt").write_bytes(b"x" * 4000)

        (self.root / "original.txt").write_bytes(b"abc")
        with patch.object(module, "_scan_entries", side_effect=replace_after_scan):
            results, errors, skipped = analyze_folder(self.root)
        self.assertEqual(results[self.root], [3, 1])
        self.assertTrue(errors)
        self.assertEqual(skipped, 0)

    def test_invalid_root_raises(self):
        file = self.root / "file"
        file.touch()
        for path in (self.root / "missing", file):
            with self.subTest(path=path), self.assertRaises(NotADirectoryError):
                analyze_folder(path)

    def test_console_text(self):
        for text, expected in [
            ("a\nb\r\tc", r"a\nb\r\tc"),
            ("\x1b[31mred", r"\x1b[31mred"),
            ("\u202egpj", r"\u202egpj"),
            ("café 日本", "café 日本"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(console_text(text), expected)

    @unittest.skipUnless(os.name == "posix", "Windows forbids control characters")
    def test_control_characters_do_not_alter_report(self):
        name = "x\x1b[31m\nTotal size       : 999 B"
        (self.root / name).mkdir()
        result = self.run_cli("--csv", self.report)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("\x1b", result.stdout)
        self.assertIn(r"x\x1b[31m\nTotal size", result.stdout)
        self.assertNotIn("\nTotal size       : 999 B", result.stdout)
        # The CSV keeps the real name.
        self.assertIn(name, [row[1] for row in self.read_csv()])

    def test_invalid_csv_path_fails_before_scan(self):
        folder = self.root.parent / "folder"
        folder.mkdir()
        for args, message in [
            (["--csv", ""], "requires a file name"),
            (["--csv", "", "--force"], "requires a file name"),
            (["--csv", folder], "is a directory"),
            (["--csv", folder, "--force"], "is a directory"),
            (["--csv", folder / "missing" / "x.csv"], "Directory does not exist"),
        ]:
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
                self.assertNotIn("Analyzing", result.stdout)

    def test_closed_output_pipe(self):
        for extra, warns in [([], False), (["--csv", str(self.report)], True)]:
            with self.subTest(extra=extra):
                process = subprocess.Popen(
                    [sys.executable, "-m", "pythonutils.folder_analyzer",
                     str(self.root), *extra],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                )
                process.stdout.close()
                stderr = process.stderr.read().decode()
                process.stderr.close()
                self.assertEqual(process.wait(), 1)
                self.assertNotIn("Traceback", stderr)
                self.assertNotIn("Exception ignored", stderr)
                self.assertEqual("Output closed early" in stderr, warns)

    def test_recursive_totals(self):
        self.populate()
        results, errors, skipped = analyze_folder(self.root)
        self.assertFalse(errors)
        self.assertEqual(skipped, 0)
        self.assertEqual(results[self.root], [10, 3])
        self.assertEqual(results[self.root / "a"], [7, 2])
        self.assertEqual(results[self.root / "a" / "nested"], [5, 1])
        self.assertEqual(results[self.root / "empty"], [0, 0])

    def test_display_and_csv(self):
        self.populate()
        results, _, _ = analyze_folder(self.root)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            rows = display_results(self.root, results)
            all_rows = display_results(self.root, results, True)
        self.assertIn("(files in root)", output.getvalue())
        self.assertEqual(len(rows), 3)
        self.assertEqual(len(all_rows), 4)
        self.assertEqual(sum(row[1] for row in rows), 10)
        self.assertEqual(sum(row[2] for row in rows), 3)
        export_csv(self.report, self.root, results, rows)
        entries = self.read_csv()
        self.assertIn(["ROOT_FILES", "(files in root)", "3", "3 B", "1", "", "", "", "2", "path:Lg=="], entries)
        self.assertEqual(entries[-1], ["SUMMARY", "TOTAL", "10", "10 B", "3", "complete", "0", "0", "2", ""])

    def test_zero_length_root_file(self):
        (self.root / "empty.txt").touch()
        results, _, _ = analyze_folder(self.root)
        with contextlib.redirect_stdout(io.StringIO()):
            rows = display_results(self.root, results)
        self.assertEqual(rows, [(self.root, 0, 1)])

    def test_format_size(self):
        for size, label in [
            (0, "0 B"), (10, "10 B"), (1023, "1,023 B"),
            (1024, "1.00 KiB"), (1048570, "1,023.99 KiB"),
            (1048575, "1.00 MiB"), (1048576, "1.00 MiB"),
            (1024 ** 3 - 1, "1.00 GiB"),
        ]:
            with self.subTest(size=size):
                self.assertEqual(format_size(size), label)

    def test_symbolic_link_cycle(self):
        self.populate()
        try:
            (self.root / "a" / "cycle").symlink_to(self.root, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic links not supported")
        results, errors, skipped = analyze_folder(self.root)
        self.assertFalse(errors)
        self.assertEqual(skipped, 1)
        self.assertEqual(results[self.root], [10, 3])
        cli = self.run_cli()
        self.assertEqual(cli.returncode, 0, cli.stderr)
        self.assertIn("Skipped 1", cli.stderr)
        self.assertNotIn("WARNING", cli.stdout)

    def test_reparse_tags(self):
        # Test Windows metadata classification without requiring Windows.
        for tag, expected in [
            (0xA0000003, True),  # Junction / mount point
            (0xA000000C, True),  # Symbolic link
            (0x9000001A, False), # Cloud placeholder
            (0, True),          # Missing tag
        ]:
            with self.subTest(tag=tag):
                info = SimpleNamespace(
                    st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
                    st_reparse_tag=tag,
                )
                self.assertEqual(is_unsafe_directory_reparse_point(info), expected)
        self.assertFalse(is_unsafe_directory_reparse_point(SimpleNamespace()))

    def test_redirected_cp1252(self):
        (self.root / "日本").mkdir()
        result = self.run_cli("--csv", self.report, encoding="cp1252")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(r"\u65e5\u672c", result.stdout)
        self.assertIn("日本", [row[1] for row in self.read_csv()])

    @unittest.skipUnless(os.name == "posix", "Requires POSIX byte filenames")
    def test_non_utf8_folder_name(self):
        raw = os.fsencode(self.root) + b"/bad_\xff"
        try:
            os.mkdir(raw)
        except OSError as exc:
            self.skipTest(f"Filesystem does not support byte filenames: {exc}")
        result = self.run_cli("--csv", self.report)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(r"bad_\udcff", result.stdout)
        entries = self.read_csv()
        self.assertIn(r"bad_\udcff", [row[1] for row in entries])
        self.assertEqual(entries[-1][:2], ["SUMMARY", "TOTAL"])

    def test_directory_replaced_with_link_before_scan(self):
        outside = self.root.parent / "outside"
        outside.mkdir()
        (outside / "outside.txt").write_bytes(b"x" * 4000)
        child = self.root / "child"
        child.mkdir()
        probe = self.root.parent / "probe"
        try:
            probe.symlink_to(outside, target_is_directory=True)
            probe.unlink()
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic links not supported")
        real_scan = module._scan_entries

        def swap(folder, root, root_fd, expected):
            if folder == child:
                child.rmdir()
                child.symlink_to(outside, target_is_directory=True)
            return real_scan(folder, root, root_fd, expected)

        with patch.object(module, "_scan_entries", side_effect=swap):
            results, errors, skipped = analyze_folder(self.root)
        self.assertEqual(results[self.root], [0, 0])
        self.assertEqual(results[child], [0, 0])
        self.assertTrue(errors)
        self.assertEqual(skipped, 0)

    def test_directory_replaced_with_regular_directory_before_scan(self):
        child = self.root / "child"
        child.mkdir()
        real_scan = module._scan_entries

        def swap(folder, root, root_fd, expected):
            if folder == child:
                child.rename(self.root.parent / "old_child")
                child.mkdir()
                (child / "new.txt").write_bytes(b"new")
            return real_scan(folder, root, root_fd, expected)

        with patch.object(module, "_scan_entries", side_effect=swap):
            results, errors, _ = analyze_folder(self.root)
        self.assertEqual(results[self.root], [0, 0])
        self.assertTrue(errors)

    @unittest.skipUnless(module._supports_fd_scan(), "Requires descriptor-relative scanning")
    def test_ancestor_replaced_with_link_before_nested_scan(self):
        child = self.root / "child"
        nested = child / "nested"
        nested.mkdir(parents=True)
        outside = self.root.parent / "outside"
        (outside / "nested").mkdir(parents=True)
        (outside / "nested" / "outside.txt").write_bytes(b"outside")
        real_scan = module._scan_entries

        def swap(folder, root, root_fd, expected):
            if folder == nested:
                child.rename(self.root.parent / "old_child")
                child.symlink_to(outside, target_is_directory=True)
            return real_scan(folder, root, root_fd, expected)

        with patch.object(module, "_scan_entries", side_effect=swap):
            results, errors, _ = analyze_folder(self.root)
        self.assertEqual(results[self.root], [0, 0])
        self.assertTrue(errors)

    def test_path_only_scan_rechecks_identity(self):
        child = self.root / "child"
        child.mkdir()
        real_scan = module._scan_entries

        def swap(folder, root, root_fd, expected):
            if folder == child:
                child.rename(self.root.parent / "old_child")
                child.mkdir()
                (child / "new.txt").touch()
            return real_scan(folder, root, root_fd, expected)

        with patch.object(module, "_supports_fd_scan", return_value=False), patch.object(
            module, "_scan_entries", side_effect=swap,
        ):
            results, errors, _ = analyze_folder(self.root)
        self.assertEqual(results[self.root], [0, 0])
        self.assertTrue(errors)

    def test_report_labels_distinguish_real_folders_from_totals(self):
        (self.root / "TOTAL").mkdir()
        (self.root / "(files in root)").mkdir()
        (self.root / "direct").write_bytes(b"123")
        result = self.run_cli("--csv", self.report)
        self.assertEqual(result.returncode, 0, result.stderr)
        labels = {tuple(row[:2]) for row in self.read_csv()[1:]}
        self.assertEqual(labels, {("DIRECTORY", "TOTAL"),
                                 ("DIRECTORY", "(files in root)"),
                                 ("ROOT_FILES", "(files in root)"),
                                 ("SUMMARY", "TOTAL")})
        self.assertIn("TYPE", result.stdout)
        self.assertIn("ROOT_FILES", result.stdout)

    def test_json_report_and_overwrite_guard(self):
        self.populate()
        report = self.report.with_suffix(".json")
        result = self.run_cli("--json", report, "--all")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 2)
        self.assertEqual(data["status"], "complete")
        self.assertEqual(data["total_bytes"], 10)
        self.assertEqual(data["total_files"], 3)
        self.assertEqual(data["scan_errors"], 0)
        self.assertTrue(data["include_nested"])
        self.assertEqual(len(data["rows"]), 4)
        self.assertIn({"row_type": "ROOT_FILES", "folder": ".", "path_id": "path:Lg==", "size_bytes": 3,
                       "readable_size": "3 B", "file_count": 1}, data["rows"])
        original = report.read_bytes()
        self.assertEqual(self.run_cli("--json", report).returncode, 2)
        self.assertEqual(report.read_bytes(), original)
        self.assertEqual(self.run_cli("--json", report, "--force").returncode, 0)

    def test_json_incomplete_scan_metadata(self):
        report = self.report.with_suffix(".json")
        args = ["folder-analyzer", str(self.root), "--json", str(report)]
        with patch.object(sys, "argv", args), patch.object(
            module, "_analyze_resolved_folder",
            return_value=({self.root: [0, 0]}, ["unreadable folder"], 2),
        ), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(), 1)
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "incomplete")
        self.assertEqual(data["scan_errors"], 1)
        self.assertEqual(data["skipped_links"], 2)
        self.assertEqual(data["errors"], ["unreadable folder"])

    def test_csv_skipped_links_do_not_mark_scan_incomplete(self):
        export_csv(self.report, self.root, {self.root: [0, 0]}, [], skipped=3)
        self.assertEqual(self.read_csv()[-1], ["SUMMARY", "TOTAL", "0", "0 B", "0",
                                             "complete", "0", "3", "2", ""])

    @unittest.skipUnless(os.name == "posix", "Requires POSIX byte filenames")
    def test_json_non_utf8_filename_is_serializable(self):
        raw = os.fsencode(self.root) + b"/bad_\xff"
        try:
            os.mkdir(raw)
        except OSError as error:
            self.skipTest(f"Filesystem does not support byte filenames: {error}")
        report = self.report.with_suffix(".json")
        result = self.run_cli("--json", report)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["rows"][0]["folder"], r"bad_\udcff")

    def test_json_cannot_be_combined_with_csv(self):
        result = self.run_cli("--csv", self.report, "--json", self.report.with_suffix(".json"))
        self.assertEqual(result.returncode, 2)
        self.assertFalse(self.report.exists())

    def test_json_failed_export_preserves_old_report(self):
        report = self.report.with_suffix(".json")
        report.write_text("old report", encoding="utf-8")
        with patch.object(os, "fsync", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                export_json(report, self.root, {self.root: [0, 0]}, [], force=True)
        self.assertEqual(report.read_text(encoding="utf-8"), "old report")
        self.assertFalse(list(report.parent.glob(".folder-analyzer-*.tmp")))

    @unittest.skipUnless(os.path.exists("/dev/full"), "Requires /dev/full")
    def test_output_full_is_reported_without_traceback(self):
        with open("/dev/full", "wb") as output:
            result = subprocess.run(
                [sys.executable, "-m", "pythonutils.folder_analyzer", str(self.root)],
                stdout=output, stderr=subprocess.PIPE, text=True, timeout=10,
            )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Output failed", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("Exception ignored", result.stderr)

    def test_csv_overwrite_requires_force(self):
        self.report.write_text("existing data", encoding="utf-8")
        result = self.run_cli("--csv", self.report)
        self.assertEqual(result.returncode, 2)
        self.assertIn("--force", result.stderr)
        self.assertNotIn("Analyzing", result.stdout)
        self.assertEqual(self.report.read_text(encoding="utf-8"), "existing data")
        result = self.run_cli("--csv", self.report, "--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_csv()[-1], ["SUMMARY", "TOTAL", "0", "0 B", "0", "complete", "0", "0", "2", ""])

    def test_csv_symlink_is_rejected(self):
        target = self.root.parent / "important.txt"
        target.write_text("keep me", encoding="utf-8")
        try:
            self.report.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic links not supported")
        for extra in ([], ["--force"]):
            with self.subTest(extra=extra):
                result = self.run_cli("--csv", self.report, *extra)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("symbolic link or reparse point", result.stderr)
                self.assertNotIn("Analyzing", result.stdout)
                self.assertTrue(self.report.is_symlink())
                self.assertEqual(target.read_text(encoding="utf-8"), "keep me")
        target.unlink()
        result = self.run_cli("--csv", self.report, "--force")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertFalse(target.exists())
        self.assertTrue(self.report.is_symlink())

    def test_csv_force_does_not_modify_hard_link_target(self):
        target = self.root.parent / "important.txt"
        target.write_text("keep me", encoding="utf-8")
        try:
            os.link(target, self.report)
        except (OSError, NotImplementedError):
            self.skipTest("Hard links not supported")
        result = self.run_cli("--csv", self.report, "--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(target.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(self.read_csv()[-1], ["SUMMARY", "TOTAL", "0", "0 B", "0", "complete", "0", "0", "2", ""])
        self.assertFalse(os.path.samefile(target, self.report))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "Requires a POSIX named pipe")
    def test_csv_fifo_is_rejected(self):
        os.mkfifo(self.report)
        for extra in ([], ["--force"]):
            with self.subTest(extra=extra):
                result = self.run_cli("--csv", self.report, *extra)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("not a regular file", result.stderr)
                self.assertNotIn("Analyzing", result.stdout)
                self.assertTrue(stat.S_ISFIFO(self.report.lstat().st_mode))

    @unittest.skipUnless(os.name == "nt", "Windows-specific names")
    def test_csv_windows_reserved_names_are_rejected(self):
        for name in ("NUL", "CON.csv", "file.csv:stream", "report.csv."):
            with self.subTest(name=name):
                result = self.run_cli("--csv", self.root.parent / name, "--force")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("reserved or unsafe file name", result.stderr)
                self.assertNotIn("Analyzing", result.stdout)

    def test_csv_reparse_point_metadata_is_rejected(self):
        real_lstat = Path.lstat

        def fake_lstat(path, *args, **kwargs):
            if path == self.report:
                return SimpleNamespace(
                    st_mode=stat.S_IFREG,
                    st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
                )
            return real_lstat(path, *args, **kwargs)

        with patch.object(Path, "lstat", autospec=True, side_effect=fake_lstat):
            with self.assertRaisesRegex(ValueError, "reparse point"):
                validate_csv_path(self.report, force=True)

    def test_csv_failed_new_export_leaves_no_report(self):
        with patch("pythonutils.folder_analyzer.os.fsync", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                export_csv(self.report, self.root, {self.root: [0, 0]}, [])
        self.assertFalse(self.report.exists())
        self.assertFalse(list(self.report.parent.glob(".folder-analyzer-*.tmp")))

    def test_csv_sync_failure_preserves_old_report_and_cleans_up(self):
        self.report.write_text("old report", encoding="utf-8")
        results = {self.root: [0, 0]}
        with patch("pythonutils.folder_analyzer.os.fsync", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                export_csv(self.report, self.root, results, [], force=True)
        self.assertEqual(self.report.read_text(encoding="utf-8"), "old report")
        self.assertFalse(list(self.report.parent.glob(".folder-analyzer-*.tmp")))

    def test_csv_publish_failure_preserves_old_report_and_cleans_up(self):
        self.report.write_text("old report", encoding="utf-8")
        results = {self.root: [0, 0]}
        with patch("pythonutils.folder_analyzer.os.replace", side_effect=OSError("denied")):
            with self.assertRaisesRegex(OSError, "denied"):
                export_csv(self.report, self.root, results, [], force=True)
        self.assertEqual(self.report.read_text(encoding="utf-8"), "old report")
        self.assertFalse(list(self.report.parent.glob(".folder-analyzer-*.tmp")))

    def test_csv_no_force_cannot_clobber_destination_created_at_publish(self):
        results = {self.root: [0, 0]}
        operation = "rename" if os.name == "nt" else "link"
        publish = getattr(os, operation)

        def race(source, destination):
            self.report.write_text("concurrent report", encoding="utf-8")
            return publish(source, destination)

        with patch(f"pythonutils.folder_analyzer.os.{operation}", side_effect=race):
            with self.assertRaises(FileExistsError):
                export_csv(self.report, self.root, results, [])
        self.assertEqual(self.report.read_text(encoding="utf-8"), "concurrent report")
        self.assertFalse(list(self.report.parent.glob(".folder-analyzer-*.tmp")))

    def test_csv_link_created_during_write_is_rejected(self):
        target = self.root.parent / "important.txt"
        target.write_text("keep me", encoding="utf-8")
        probe = self.root.parent / "probe"
        try:
            probe.symlink_to(target)
            probe.unlink()
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic links not supported")
        real_sync = os.fsync

        def race(fd):
            real_sync(fd)
            self.report.symlink_to(target)

        with patch("pythonutils.folder_analyzer.os.fsync", side_effect=race):
            with self.assertRaisesRegex(ValueError, "symbolic link or reparse point"):
                export_csv(self.report, self.root, {self.root: [0, 0]}, [], force=True)
        self.assertTrue(self.report.is_symlink())
        self.assertEqual(target.read_text(encoding="utf-8"), "keep me")
        self.assertFalse(list(self.report.parent.glob(".folder-analyzer-*.tmp")))

    def test_invalid_root_symlink_loop_is_reported(self):
        loop = self.root / "loop"
        try:
            loop.symlink_to(loop, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic links not supported")
        with self.assertRaises(NotADirectoryError):
            analyze_folder(loop)
        self.root = loop
        result = self.run_cli()
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Invalid directory", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_force_requires_csv(self):
        result = self.run_cli("--force")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--force requires --csv", result.stderr)

    def test_csv_created_during_scan_is_not_overwritten(self):
        def scan(root, expected_root):
            self.report.write_text("existing data", encoding="utf-8")
            return {self.root: [0, 0]}, [], 0

        args = ["folder-analyzer", str(self.root), "--csv", str(self.report)]
        with patch.object(sys, "argv", args), patch(
            "pythonutils.folder_analyzer._analyze_resolved_folder", side_effect=scan,
        ), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()) as stderr:
            with self.assertRaises(SystemExit) as exc:
                main()
        self.assertEqual(exc.exception.code, 1)
        self.assertIn("--force", stderr.getvalue())
        self.assertEqual(self.report.read_text(encoding="utf-8"), "existing data")

    def decode_path_id(self, value):
        self.assertTrue(value.startswith("path:"))
        return base64.urlsafe_b64decode(value[5:]).decode("utf-8", "surrogatepass")

    def test_csv_formula_escaped_labels_have_distinct_path_ids(self):
        names = {"=safe-name", "'=safe-name"}
        for name in names:
            (self.root / name).mkdir()
        result = self.run_cli("--csv", self.report)
        self.assertEqual(result.returncode, 0, result.stderr)
        with self.report.open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(rows[-1]["Path ID"], "")
        self.assertEqual({row["Folder"] for row in rows[:-1]}, {"'=safe-name"})
        self.assertEqual({self.decode_path_id(row["Path ID"]) for row in rows[:-1]}, names)
        self.assertEqual(len({row["Path ID"] for row in rows[:-1]}), 2)

    @unittest.skipUnless(os.name == "posix", "Requires POSIX byte filenames")
    def test_escaped_byte_labels_have_lossless_ids_in_both_formats(self):
        raw_name = b"bad_\xff"
        raw = os.fsencode(self.root) + b"/" + raw_name
        try:
            os.mkdir(raw)
        except OSError as error:
            self.skipTest(f"Filesystem does not support byte filenames: {error}")
        literal = r"bad_\udcff"
        (self.root / literal).mkdir()
        expected = {raw_name, os.fsencode(literal)}
        result = self.run_cli("--csv", self.report)
        self.assertEqual(result.returncode, 0, result.stderr)
        with self.report.open(encoding="utf-8-sig", newline="") as file:
            csv_rows = list(csv.DictReader(file))[:-1]
        self.assertEqual({row["Folder"] for row in csv_rows}, {literal})
        self.assertEqual({os.fsencode(self.decode_path_id(row["Path ID"])) for row in csv_rows}, expected)
        report = self.report.with_suffix(".json")
        result = self.run_cli("--json", report)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual({row["folder"] for row in data["rows"]}, {literal})
        self.assertEqual({os.fsencode(self.decode_path_id(row["path_id"])) for row in data["rows"]}, expected)
        self.assertEqual(self.decode_path_id(data["root_path_id"]), str(self.root))
        self.assertEqual({row["Path ID"] for row in csv_rows},
                         {row["path_id"] for row in data["rows"]})

    def test_path_ids_preserve_unicode_and_native_relative_paths(self):
        self.populate()
        (self.root / "日本").mkdir()
        json_report = self.report.with_suffix(".json")
        self.assertEqual(self.run_cli("--all", "--csv", self.report).returncode, 0)
        self.assertEqual(self.run_cli("--all", "--json", json_report).returncode, 0)
        with self.report.open(encoding="utf-8-sig", newline="") as file:
            csv_rows = list(csv.DictReader(file))[:-1]
        data = json.loads(json_report.read_text(encoding="utf-8"))
        expected = {".", "a", str(Path("a") / "nested"), "empty", "日本"}
        self.assertEqual({self.decode_path_id(row["Path ID"]) for row in csv_rows}, expected)
        self.assertEqual({self.decode_path_id(row["path_id"]) for row in data["rows"]}, expected)
        self.assertEqual({row["Path ID"] for row in csv_rows},
                         {row["path_id"] for row in data["rows"]})

    def test_csv_formula_protection(self):
        names = ["=cmd", "+cmd", "-cmd", "@cmd"]
        for name in names:
            (self.root / name).mkdir()
        result = self.run_cli("--csv", self.report)
        self.assertEqual(result.returncode, 0, result.stderr)
        exported = {row[1] for row in self.read_csv()[1:-1]}
        self.assertEqual(exported, {"'" + name for name in names})

    def test_scan_warning_before_export_failure(self):
        args = ["folder-analyzer", str(self.root), "--csv", str(self.report)]
        with patch.object(sys, "argv", args), patch(
            "pythonutils.folder_analyzer._analyze_resolved_folder",
            return_value=({self.root: [0, 0]}, ["unreadable directory"], 0),
        ), patch(
            "pythonutils.folder_analyzer.export_csv", side_effect=OSError("disk full"),
        ), contextlib.redirect_stdout(io.StringIO()) as stdout, \
                contextlib.redirect_stderr(io.StringIO()) as stderr:
            with self.assertRaises(SystemExit) as exc:
                main()
        self.assertEqual(exc.exception.code, 1)
        messages = stderr.getvalue()
        self.assertIn("Totals may be incomplete", messages)
        self.assertIn("CSV export failed", messages)
        self.assertLess(messages.index("Totals may be incomplete"),
                        messages.index("CSV export failed"))
        self.assertNotIn("WARNING", stdout.getvalue())

    def test_scan_warning_retained_on_successful_export(self):
        args = ["folder-analyzer", str(self.root), "--csv", str(self.report)]
        with patch.object(sys, "argv", args), patch(
            "pythonutils.folder_analyzer._analyze_resolved_folder",
            return_value=({self.root: [0, 0]}, ["unreadable directory"], 0),
        ), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(main(), 1)
        self.assertIn("Totals may be incomplete", stderr.getvalue())
        self.assertEqual(self.read_csv()[-1], ["SUMMARY", "TOTAL", "0", "0 B", "0", "incomplete", "1", "0", "2", ""])


if __name__ == "__main__":
    unittest.main()
