import contextlib
import csv
import io
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pythonutils.folder_analyzer import (
    analyze_folder, console_text, display_results, export_csv, format_size,
    is_unsafe_directory_reparse_point, main, validate_csv_path,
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
        self.assertIn(name, [row[0] for row in self.read_csv()])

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
        self.assertIn(["(files in root)", "3", "3 B", "1"], entries)
        self.assertEqual(entries[-1], ["TOTAL", "10", "10 B", "3"])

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
        self.assertIn("日本", [row[0] for row in self.read_csv()])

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
        self.assertIn(r"bad_\udcff", [row[0] for row in entries])
        self.assertEqual(entries[-1][0], "TOTAL")

    def test_csv_overwrite_requires_force(self):
        self.report.write_text("existing data", encoding="utf-8")
        result = self.run_cli("--csv", self.report)
        self.assertEqual(result.returncode, 2)
        self.assertIn("--force", result.stderr)
        self.assertNotIn("Analyzing", result.stdout)
        self.assertEqual(self.report.read_text(encoding="utf-8"), "existing data")
        result = self.run_cli("--csv", self.report, "--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_csv()[-1], ["TOTAL", "0", "0 B", "0"])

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
        self.assertEqual(self.read_csv()[-1], ["TOTAL", "0", "0 B", "0"])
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
        def scan(root):
            self.report.write_text("existing data", encoding="utf-8")
            return {self.root: [0, 0]}, [], 0

        args = ["folder-analyzer", str(self.root), "--csv", str(self.report)]
        with patch.object(sys, "argv", args), patch(
            "pythonutils.folder_analyzer.analyze_folder", side_effect=scan,
        ), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()) as stderr:
            with self.assertRaises(SystemExit) as exc:
                main()
        self.assertEqual(exc.exception.code, 1)
        self.assertIn("--force", stderr.getvalue())
        self.assertEqual(self.report.read_text(encoding="utf-8"), "existing data")

    def test_csv_formula_protection(self):
        names = ["=cmd", "+cmd", "-cmd", "@cmd"]
        for name in names:
            (self.root / name).mkdir()
        result = self.run_cli("--csv", self.report)
        self.assertEqual(result.returncode, 0, result.stderr)
        exported = {row[0] for row in self.read_csv()[1:-1]}
        self.assertEqual(exported, {"'" + name for name in names})

    def test_scan_warning_before_export_failure(self):
        args = ["folder-analyzer", str(self.root), "--csv", str(self.report)]
        with patch.object(sys, "argv", args), patch(
            "pythonutils.folder_analyzer.analyze_folder",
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
            "pythonutils.folder_analyzer.analyze_folder",
            return_value=({self.root: [0, 0]}, ["unreadable directory"], 0),
        ), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(main(), 1)
        self.assertIn("Totals may be incomplete", stderr.getvalue())
        self.assertEqual(self.read_csv()[-1][0], "TOTAL")


if __name__ == "__main__":
    unittest.main()
