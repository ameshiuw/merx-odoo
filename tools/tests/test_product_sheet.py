"""Tests for tools/product_sheet.py: the file rules must match the website's PRODUCTS import.

    python -m unittest discover -s tools/tests
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import product_sheet  # noqa: E402
from product_sheet import check  # noqa: E402


def codes(issues, errors_only=True):
    return [(i.row, i.column, i.code) for i in issues if i.error or not errors_only]


class SkuRules(unittest.TestCase):
    def test_valid_file(self):
        rows, issues = check(["sku", "name", "price"], [(2, ["bp-1", "Brake pads", 8500]), (3, ["OF-100", "Filter", "1500.50"])])
        self.assertEqual(codes(issues), [])
        self.assertEqual([r["sku"] for r in rows], ["BP-1", "OF-100"])
        self.assertEqual(rows[1]["price"], 1500.5)

    def test_missing_invalid_and_duplicate_skus_reject_the_whole_file(self):
        rows, issues = check(
            ["sku", "name"],
            [(2, [None, "A"]), (3, ["-AB", "B"]), (4, ["AB-12", "C"]), (5, ["ab12", "D"]), (6, ["OK-1", "E"])],
        )
        self.assertEqual(rows, [])
        self.assertEqual(
            codes(issues),
            [(0, "sku", "sku-rules"), (2, "sku", "required"), (3, "sku", "invalid-sku"),
             (4, "sku", "duplicate-sku"), (5, "sku", "duplicate-sku")],
        )

    def test_missing_sku_column(self):
        _rows, issues = check(["name"], [(2, ["A"])])
        self.assertEqual(codes(issues), [(1, "sku", "missing-column")])


class Columns(unittest.TestCase):
    def test_headers_are_normalized_and_odoo_columns_known(self):
        rows, issues = check(["SKU", "Odoo Category", "oem-numbers"], [(2, ["A1", "Brakes", "1; 2 ;"])])
        self.assertEqual(codes(issues, errors_only=False), [])
        self.assertEqual(rows[0]["odoo_category"], "Brakes")
        self.assertEqual(rows[0]["part_numbers"], {"OEM": ["1", "2"]})

    def test_unknown_columns_are_a_warning(self):
        rows, issues = check(["sku", "image_files"], [(2, ["A1", "a.jpg"])])
        self.assertTrue(rows)
        self.assertEqual(codes(issues, errors_only=False), [(0, None, "unknown-columns")])

    def test_stock_columns_are_refused(self):
        _rows, issues = check(["sku", "opening_stock"], [(2, ["A1", 5])])
        self.assertEqual(codes(issues), [(0, None, "column-not-supported")])

    def test_duplicate_column(self):
        _rows, issues = check(["sku", "price", "Price"], [(2, ["A1", 1, 2])])
        self.assertEqual(codes(issues), [(1, "price", "duplicate-column")])


class Cells(unittest.TestCase):
    def one(self, headers, cells):
        return check(["sku", *headers], [(2, ["A1", *cells])])

    def test_number_formats(self):
        for value, ok in (("4500.00", True), (4500.0000000000001, True), ("4,500.00", False),
                          ("12.345", False), ("abc", False)):
            with self.subTest(value=value):
                _rows, issues = self.one(["price"], [value])
                self.assertEqual(not codes(issues), ok)

    def test_blank_cells_mean_unchanged(self):
        rows, _issues = self.one(["name", "price", "taxable", "oem_numbers"], [None, "", None, None])
        row = rows[0]
        self.assertEqual((row["name"], row["price"], row["taxable"]), (None, None, None))
        self.assertEqual(row["part_numbers"], {})

    def test_yes_no_units_and_barcodes(self):
        rows, issues = self.one(["taxable", "unit", "barcode"], ["No", "Litre", "abc123"])
        self.assertEqual(codes(issues), [])
        self.assertEqual((rows[0]["taxable"], rows[0]["unit"], rows[0]["barcode"]), (False, "litre", "ABC123"))
        _rows, issues = self.one(["taxable", "unit", "barcode"], ["maybe", "gallon", "12-34"])
        self.assertEqual({c for _r, c, _code in codes(issues)}, {"taxable", "unit", "barcode"})

    def test_website_only_columns_are_checked_too(self):
        _rows, issues = self.one(["condition", "sale_step", "weight_grams", "attributes"],
                                 ["broken", "0", "1.5", "no equals sign"])
        self.assertEqual({c for _r, c, _code in codes(issues)}, {"condition", "sale_step", "weight_grams", "attributes"})


class Files(unittest.TestCase):
    def test_template_reads_back_as_a_header_only_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "template.xlsx"
            product_sheet.command_template(path)
            headers, rows = product_sheet.read(path)
        self.assertEqual(headers, list(product_sheet.COLUMNS))
        self.assertEqual(rows, [])

    def test_semicolon_csv(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "products.csv"
            path.write_text("﻿sku;name;price\nBP-1;Pads;8500\n\n", encoding="utf-8")
            headers, rows = product_sheet.read(path)
        self.assertEqual(headers, ["sku", "name", "price"])
        self.assertEqual(rows, [(2, ["BP-1", "Pads", "8500"])])


if __name__ == "__main__":
    unittest.main()
