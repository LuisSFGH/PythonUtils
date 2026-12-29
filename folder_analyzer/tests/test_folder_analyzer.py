import contextlib
import csv
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from folder_analyzer import analyze_folder, display_results, export_csv, format_size


class FolderAnalyzerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def populate(self):
        (self.root / "a" / "nested").mkdir(parents=True)
        (self.root / "empty").mkdir()
        (self.root / "direct").write_bytes(b"123")
        (self.root / "a" / "item").write_bytes(b"12")
        (self.root / "a" / "nested" / "item").write_bytes(b"12345")

    def test_empty(self):
        results, errors = analyze_folder(self.root)
        self.assertEqual(results, {self.root: [0, 0]})
        self.assertFalse(errors)

    def test_recursive_totals(self):
        self.populate()
        results, errors = analyze_folder(self.root)
        self.assertFalse(errors)
        self.assertEqual(results[self.root], [10, 3])
        self.assertEqual(results[self.root / "a"], [7, 2])
        self.assertEqual(results[self.root / "a" / "nested"], [5, 1])
        self.assertEqual(results[self.root / "empty"], [0, 0])

    def test_display_and_csv(self):
        self.populate()
        results, _ = analyze_folder(self.root)
        with contextlib.redirect_stdout(io.StringIO()):
            rows = display_results(self.root, results)
            all_rows = display_results(self.root, results, True)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(all_rows), 3)
        output = self.root / "report.csv"
        export_csv(output, self.root, results, rows)
        with output.open(encoding="utf-8-sig", newline="") as file:
            entries = list(csv.reader(file))
        self.assertEqual(entries[-1], ["TOTAL", "10", "10.00 B", "3"])

    def test_format_size(self):
        self.assertEqual(format_size(1024), "1.00 KiB")

    def test_symbolic_link_cycle(self):
        self.populate()
        try:
            (self.root / "a" / "cycle").symlink_to(self.root, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic links not supported")
        results, errors = analyze_folder(self.root)
        self.assertFalse(errors)
        self.assertEqual(results[self.root], [10, 3])


if __name__ == "__main__":
    unittest.main()
