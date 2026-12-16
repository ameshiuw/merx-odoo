"""Stock count spreadsheets for Odoo: the opening stocktake and later recounts (story S1909).

    python tools/stock_count.py template stock-count-template.xlsx
    python tools/stock_count.py odoo count.xlsx                     # check against Odoo, save nothing
    python tools/stock_count.py odoo count.xlsx --apply --name "Opening stock 2027-01-19"
    python tools/stock_count.py spot-check 20 --out spot-check.csv  # products to recount on the shelf

Columns: sku (required), counted_quantity (required), bin (optional, a location inside WH/Stock such
as "Shelf A"; default WH/Stock itself), lot (only for products tracked by lot). One row per product,
bin and lot. A count replaces Odoo's quantity there; a product counted in several bins gets one row
per bin. Loading is all rows or none.

Exit code 0 when there are no errors, 1 otherwise.
"""

from __future__ import annotations

import argparse
import csv
import random
import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from product_sheet import DECIMAL, SKU, _excel_number, _text, read  # noqa: E402

COLUMNS = {
    "sku": "The product's SKU, as in Odoo",
    "counted_quantity": "What is on the shelf, in the product's unit (decimals for litres, metres, kilograms)",
    "bin": "Optional: bin name, for example Shelf A. Empty = WH/Stock",
    "lot": "Only for products tracked by lot",
}


def check(headers: list[str], rows: list[tuple[int, list]]) -> tuple[list[dict], list[str]]:
    """Typed rows and a list of problems (empty when the file can be sent to Odoo)."""
    problems: list[str] = []
    index = {}
    for position, header in enumerate(headers):
        name = re.sub(r"[\s-]+", "_", header.strip().lower())
        if name in COLUMNS and name not in index:
            index[name] = position
    for column in ("sku", "counted_quantity"):
        if column not in index:
            problems.append(f"file: the header row needs a {column} column")
    if problems or not rows:
        return [], problems or ["file: no rows"]

    typed = []
    for number, cells in rows:
        def cell(column):
            position = index.get(column)
            return cells[position] if position is not None and position < len(cells) else None

        sku = _text(cell("sku"))
        if not sku or not SKU.match(sku.upper()):
            problems.append(f"row {number}: sku missing or not a valid SKU")
            continue
        raw = cell("counted_quantity")
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            quantity = _excel_number(float(raw))
        elif raw is not None and DECIMAL.match(str(raw).strip()):
            quantity = Decimal(str(raw).strip())
        else:
            problems.append(f"row {number}: counted_quantity must be a number like 12 or 3.5")
            continue
        typed.append({"row": number, "sku": sku.upper(), "quantity": float(quantity),
                      "bin": _text(cell("bin")), "lot": _text(cell("lot"))})
    return typed, problems


def command_odoo(path: Path, apply: bool, name: str) -> int:
    from odoo_client import Odoo

    headers, rows = read(path)
    typed, problems = check(headers, rows)
    print(f"{path.name}: {len(rows)} rows")
    if problems:
        print("\n".join(f"  ERROR {p}" for p in problems))
        print("Nothing was sent to Odoo.")
        return 1
    result = Odoo(timeout=1800).call("merx.stock.count", "import_counts", rows=typed, apply=apply, name=name)
    for issue in result["issues"]:
        where = "file" if not issue["row"] else f"row {issue['row']}"
        print(f"  ERROR {where:8} {issue['column'] or '':16} {issue['code']:16} {issue['message']}")
    print(f"  counted {result['counted']} rows, {result['units']:g} units; "
          f"{result['changed']} differ from Odoo; {result['not_counted']} stocked products not in the file")
    if result["issues"]:
        print("Nothing was saved.")
        return 1
    print(f"Saved in Odoo as \"{name}\"." if result["applied"] else "Check passed. Nothing saved: run again with --apply.")
    return 0


def command_spot_check(count: int, out: Path | None, seed: int | None) -> int:
    """A random sample of stocked products with their Odoo quantity, to recount on the shelf."""
    from odoo_client import Odoo

    odoo = Odoo(timeout=300)
    quants = odoo.search_read("stock.quant", [("location_id.usage", "=", "internal"),
                                              ("product_id.default_code", "!=", False)],
                              ["product_id", "location_id", "lot_id", "quantity"])
    rows = [q for q in quants if q["quantity"]]
    if not rows:
        print("No stock in Odoo yet.")
        return 1
    sample = random.Random(seed).sample(rows, min(count, len(rows)))
    codes = {p["id"]: p["default_code"] for p in odoo.search_read(
        "product.product", [("id", "in", [q["product_id"][0] for q in sample])], ["default_code"])}
    lines = [{"sku": codes[q["product_id"][0]], "product": q["product_id"][1], "bin": q["location_id"][1],
              "lot": q["lot_id"][1] if q["lot_id"] else "", "odoo_quantity": q["quantity"], "counted": ""}
             for q in sorted(sample, key=lambda q: q["location_id"][1])]
    for line in lines:
        print(f"  {line['bin']:28} {line['sku']:24} {line['odoo_quantity']:>8g}  {line['product'][:40]}")
    if out:
        with out.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(lines[0]))
            writer.writeheader()
            writer.writerows(lines)
        print(f"Written to {out}: fill in 'counted' on the shelf; any difference means recount that product.")
    return 0


def command_template(path: Path) -> int:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Count"
    sheet.append(list(COLUMNS))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for letter, width in zip("ABCD", (24, 18, 18, 18)):
        sheet.column_dimensions[letter].width = width
    sheet.column_dimensions["A"].number_format = "@"
    sheet.freeze_panes = "A2"
    guide = workbook.create_sheet("Instructions")
    guide.append(["Column", "What to write"])
    for column, text in COLUMNS.items():
        guide.append([column, text])
    guide.append([])
    guide.append(["One row per product and bin (and lot). Count everything sellable; damaged goods are not counted here."])
    guide.column_dimensions["A"].width = 20
    guide.column_dimensions["B"].width = 90
    workbook.save(path)
    print(f"Template written to {path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    odoo = sub.add_parser("odoo")
    odoo.add_argument("file", type=Path)
    odoo.add_argument("--apply", action="store_true")
    odoo.add_argument("--name", default="Stock count", help="name on the stock moves")
    spot = sub.add_parser("spot-check")
    spot.add_argument("count", type=int)
    spot.add_argument("--out", type=Path)
    spot.add_argument("--seed", type=int, help="repeat the same sample")
    sub.add_parser("template").add_argument("file", type=Path)
    args = parser.parse_args()
    if args.command == "odoo":
        return command_odoo(args.file, args.apply, args.name)
    if args.command == "spot-check":
        return command_spot_check(args.count, args.out, args.seed)
    return command_template(args.file)


if __name__ == "__main__":
    sys.exit(main())
