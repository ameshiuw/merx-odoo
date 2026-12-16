"""Lists every SKU or price that differs between Odoo and the Merx website (story S1705).

    tools/export_website_products.sh > website-products.csv
    python tools/compare.py website-products.csv [--out differences.csv]

Before go-live the report must be empty (exit code 0). Odoo is read through the JSON-2 API
(stocked products only: the till's own Tips and discount products are not website products); the
website through a CSV with the columns sku, price, taxable and status, as written by
tools/export_website_products.sh.

Differences reported, per SKU:
  only-in-odoo, only-on-website   the SKU exists in one system only (archived products included)
  price                           selling price including VAT differs
  taxable                         VAT on one side, none on the other
  archived                        archived in Odoo but not on the website, or the other way round
"""

from __future__ import annotations

import argparse
import csv
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


def odoo_products() -> dict[str, dict]:
    from odoo_client import Odoo

    odoo = Odoo(timeout=300)
    # Stocked products only: Odoo's own helper products (the till's Tips, discounts) are not stocked
    # and never reach the website. The spreadsheet import makes every product stocked.
    rows = odoo.search_read("product.product", [("default_code", "!=", False), ("is_storable", "=", True)],
                            ["default_code", "lst_price", "taxes_id", "active"], context={"active_test": False})
    return {
        r["default_code"].upper(): {
            "price": Decimal(str(r["lst_price"])).quantize(Decimal("0.01")),
            "taxable": bool(r["taxes_id"]),
            "archived": not r["active"],
        }
        for r in rows
    }


def website_products(path: Path) -> dict[str, dict]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    missing = {"sku", "price", "taxable", "status"} - set(rows[0] if rows else {})
    if rows and missing:
        raise SystemExit(f"{path} lacks the columns {', '.join(sorted(missing))}")
    return {
        r["sku"].upper(): {
            "price": Decimal(r["price"]).quantize(Decimal("0.01")),
            "taxable": r["taxable"].strip().lower() in ("t", "true", "yes", "1"),
            "archived": r["status"].strip().upper() == "ARCHIVED",
        }
        for r in rows
    }


def differences(odoo: dict[str, dict], website: dict[str, dict]) -> list[dict]:
    found = []
    for sku in sorted(set(odoo) | set(website)):
        o, w = odoo.get(sku), website.get(sku)
        if o is None:
            found.append({"sku": sku, "difference": "only-on-website", "odoo": "", "website": str(w["price"])})
        elif w is None:
            found.append({"sku": sku, "difference": "only-in-odoo", "odoo": str(o["price"]), "website": ""})
        else:
            for field in ("price", "taxable", "archived"):
                if o[field] != w[field]:
                    found.append({"sku": sku, "difference": field, "odoo": str(o[field]), "website": str(w[field])})
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("website_csv", type=Path)
    parser.add_argument("--out", type=Path, help="also write the differences to this CSV file")
    args = parser.parse_args()

    odoo, website = odoo_products(), website_products(args.website_csv)
    found = differences(odoo, website)
    print(f"Odoo {len(odoo)} SKUs, website {len(website)} SKUs, {len(found)} difference(s)")
    for d in found:
        print(f"  {d['sku']:42} {d['difference']:16} odoo={d['odoo']:12} website={d['website']}")
    if args.out:
        with args.out.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=["sku", "difference", "odoo", "website"])
            writer.writeheader()
            writer.writerows(found)
        print(f"Written to {args.out}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
