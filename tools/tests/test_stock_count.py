"""Tests for tools/stock_count.py file checks."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import stock_count  # noqa: E402
from product_sheet import read  # noqa: E402


class Check(unittest.TestCase):
    def test_valid_rows(self):
        rows, problems = stock_count.check(
            ["SKU", "Counted Quantity", "bin", "lot"],
            [(2, ["pad-1", 4, "Shelf A", None]), (3, ["OIL-1", "7.5", None, None]), (4, ["BAT-1", 3.0, None, "L1"])],
        )
        self.assertEqual(problems, [])
        self.assertEqual([(r["sku"], r["quantity"], r["bin"], r["lot"]) for r in rows],
                         [("PAD-1", 4.0, "Shelf A", None), ("OIL-1", 7.5, None, None), ("BAT-1", 3.0, None, "L1")])

    def test_bad_rows_are_listed(self):
        _rows, problems = stock_count.check(["sku", "counted_quantity"],
                                            [(2, [None, 1]), (3, ["-X", 1]), (4, ["OK-1", "a few"])])
        self.assertEqual(len(problems), 3)

    def test_missing_columns(self):
        _rows, problems = stock_count.check(["sku"], [(2, ["A1"])])
        self.assertEqual(problems, ["file: the header row needs a counted_quantity column"])

    def test_template_reads_back(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "count.xlsx"
            stock_count.command_template(path)
            headers, rows = read(path)
        self.assertEqual(headers, list(stock_count.COLUMNS))
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
