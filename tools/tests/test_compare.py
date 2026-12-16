"""Tests for tools/compare.py."""

import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from compare import differences  # noqa: E402


def product(price, taxable=True, archived=False):
    return {"price": Decimal(price), "taxable": taxable, "archived": archived}


class Differences(unittest.TestCase):
    def test_identical_systems_have_no_differences(self):
        same = {"BP-1": product("8500.00"), "OF-1": product("1650.50", taxable=False)}
        self.assertEqual(differences(same, dict(same)), [])

    def test_every_kind_of_difference_is_listed(self):
        odoo = {"A": product("10.00"), "B": product("5.00"), "C": product("1.00", archived=True), "D": product("2.00")}
        web = {"A": product("12.00"), "B": product("5.00", taxable=False), "C": product("1.00"), "E": product("3.00")}
        found = [(d["sku"], d["difference"]) for d in differences(odoo, web)]
        self.assertEqual(found, [("A", "price"), ("B", "taxable"), ("C", "archived"),
                                 ("D", "only-in-odoo"), ("E", "only-on-website")])


if __name__ == "__main__":
    unittest.main()
