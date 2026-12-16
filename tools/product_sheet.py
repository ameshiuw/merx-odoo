"""The shared product spreadsheet for Odoo and the Merx website (story S1705, decision D11).

    python tools/product_sheet.py validate products.xlsx         # check the file only
    python tools/product_sheet.py odoo products.xlsx             # check against Odoo, save nothing
    python tools/product_sheet.py odoo products.xlsx --apply     # load into Odoo, all rows or none
    python tools/product_sheet.py template products-template.xlsx

The file rules are the website's PRODUCTS import rules (merx-api ProductRowMapper), so a file that
passes here passes the website's file checks too: the same columns, the same SKU rules for the whole
file, the same cell formats. Odoo-only columns (odoo_category, cost, supplier) are ignored by the
website with one warning.

Exit code 0 when there are no errors, 1 otherwise.
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

SKU = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,39}$")
DECIMAL = re.compile(r"^[+-]?\d+(\.\d+)?$")
MAX_ROWS = 10_000

# Column -> (used by, required for new products, format help, example). Order = template order.
COLUMNS = {
    "sku": ("both", True, "2-40 capital letters, digits and hyphens. The link between Odoo and the website", "BP-1001"),
    "name": ("both", True, "3-200 characters. Shown on receipts and the website", "Front brake pad set"),
    "price": ("both", True, "Selling price including VAT. Dot for decimals, no thousands separators", "8500.00"),
    "taxable": ("both", False, "yes or no. Default yes (18% VAT)", "yes"),
    "barcode": ("both", False, "Letters and digits only. Unique. Format the column as Text to keep leading zeros", "4006633001"),
    "unit": ("both", False, "each, pair, set, litre, metre or kilogram. Default each", "set"),
    "brand": ("both", False, "Brand name. Must exist on the website; Odoo creates new brands", "Bosch"),
    "mpn": ("both", False, "Manufacturer part number", "0 986 494 123"),
    "oem_numbers": ("both", False, "Vehicle maker's part numbers, separated by ;", "04465-02220; 04465-0D030"),
    "aftermarket_numbers": ("both", False, "Other brands' numbers for the same part, separated by ;", ""),
    "interchange_numbers": ("both", False, "Numbers this part can replace, separated by ;", ""),
    "superseded_numbers": ("both", False, "Old numbers this part replaced, separated by ;", ""),
    "odoo_category": ("odoo", False, "Odoo report category: Engine, Brakes, Suspension, Electrical, Filters or Cooling", "Brakes"),
    "cost": ("odoo", False, "Purchase cost excluding VAT", "6000.00"),
    "supplier": ("odoo", False, "Supplier name exactly as in Odoo", "Lanka Auto Supplies"),
    "category": ("website", True, "Website category path as in the admin, for example Brakes > Brake pads", "Brakes > Brake pads"),
    "description": ("website", False, "Plain text", "Ceramic pads for Toyota Axio 2012-2018."),
    "compare_at_price": ("website", False, "Optional \"was\" price including VAT; higher than price", ""),
    "condition": ("website", False, "new, remanufactured or used. Default new", "new"),
    "sale_step": ("website", False, "Online quantity step. Default 1; for example 0.5 for litres", "1"),
    "weight_grams": ("website", False, "Whole number, for delivery", "1200"),
    "attributes": ("website", False, "Specifications as Name=Value pairs separated by ;", "Position=Front; Material=Ceramic"),
}
PART_COLUMNS = {"oem_numbers": "OEM", "aftermarket_numbers": "AFTERMARKET",
                "interchange_numbers": "INTERCHANGE", "superseded_numbers": "SUPERSEDED"}
# The website refuses a file with these columns (merx-api ProductRowMapper.NOT_YET_SUPPORTED); with
# Odoo as stock master, stock is counted in Odoo.
REFUSED = {"opening_stock", "reorder_level", "universal_fit"}
UNITS = {"each", "pair", "set", "litre", "metre", "kilogram"}
CONDITIONS = {"new", "remanufactured", "used"}


class Issue:
    def __init__(self, row: int, column: str | None, code: str, message: str, error: bool = True):
        self.row, self.column, self.code, self.message, self.error = row, column, code, message, error


# ---- reading -------------------------------------------------------------------------------------


def read(path: Path) -> tuple[list[str], list[tuple[int, list]]]:
    """Header names and (Excel row number, cell values) for every non-empty row."""
    if path.suffix.lower() == ".xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        sheet = workbook.worksheets[0]
        lines = [list(row) for row in sheet.iter_rows(values_only=True)]
        workbook.close()
    elif path.suffix.lower() == ".csv":
        text = path.read_text(encoding="utf-8-sig")
        delimiter = ";" if text.split("\n", 1)[0].count(";") > text.split("\n", 1)[0].count(",") else ","
        lines = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    else:
        raise SystemExit("Use an .xlsx or .csv file (.xlsm and old .xls are refused, as on the website).")
    if not lines:
        return [], []
    headers = ["" if h is None else str(h) for h in lines[0]]
    rows = [(number, cells) for number, cells in enumerate(lines[1:], start=2)
            if any(_text(c) is not None for c in cells)]
    return headers, rows


def _text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, float):
        value = _excel_number(value)
    text = str(value).strip()
    return text or None


def _excel_number(value: float) -> Decimal:
    # Excel keeps 15 significant digits: 4500.000000000001 from a formula reads as 4500.
    number = Decimal(repr(value))
    return Decimal(f"{number:.15g}").normalize() if number else Decimal(0)


# ---- checking ------------------------------------------------------------------------------------


def check(headers: list[str], rows: list[tuple[int, list]]) -> tuple[list[dict], list[Issue]]:
    """Typed rows for Odoo, and the problems found. Rows are only returned when there are no errors."""
    issues: list[Issue] = []
    index: dict[str, int] = {}
    unknown, refused = [], []
    for position, header in enumerate(headers):
        name = re.sub(r"[\s-]+", "_", header.strip().lower())
        if not name:
            continue
        if name in REFUSED:
            refused.append(name)
        elif name not in COLUMNS:
            unknown.append(name)
        elif name in index:
            issues.append(Issue(1, name, "duplicate-column", "This column appears twice."))
        else:
            index[name] = position
    if "sku" not in index:
        issues.append(Issue(1, "sku", "missing-column", "The header row needs a sku column."))
    if refused:
        issues.append(Issue(0, None, "column-not-supported",
                            f"Remove {', '.join(refused)}: stock and reorder levels are set in Odoo."))
    if unknown:
        issues.append(Issue(0, None, "unknown-columns", f"Ignored columns: {', '.join(unknown)}.", error=False))
    if len(rows) > MAX_ROWS:
        issues.append(Issue(0, None, "too-many-rows", f"The file has more than {MAX_ROWS} rows. Split it."))
    if not rows and not any(i.error for i in issues):
        issues.append(Issue(0, None, "no-rows", "The file has a header but no products."))
    if any(i.error for i in issues):
        return [], issues

    def cell(cells: list, column: str):
        position = index.get(column)
        return cells[position] if position is not None and position < len(cells) else None

    # SKU rules for the whole file, as on the website.
    rows_by_key: dict[str, list[int]] = {}
    for number, cells in rows:
        text = _text(cell(cells, "sku"))
        if text is None:
            issues.append(Issue(number, "sku", "required", "Every row needs a SKU."))
        elif not SKU.match(text.upper()):
            issues.append(Issue(number, "sku", "invalid-sku",
                                "A SKU has 2-40 letters, digits or hyphens and starts with a letter or digit."))
        else:
            rows_by_key.setdefault(text.upper().replace("-", ""), []).append(number)
    for numbers in rows_by_key.values():
        for number in numbers if len(numbers) > 1 else []:
            other = next(n for n in numbers if n != number)
            issues.append(Issue(number, "sku", "duplicate-sku",
                                f"This SKU is also on row {other} (SKUs are compared ignoring case and hyphens)."))
    if any(i.error for i in issues):
        issues.append(Issue(0, "sku", "sku-rules",
                            "Every row needs a unique SKU. The rest of the file was not checked: fix the SKUs first."))
        return [], sorted(issues, key=lambda i: i.row)

    typed = []
    for number, cells in rows:
        values = {column: cell(cells, column) for column in index}
        typed.append(_typed_row(number, values, issues))
    issues.sort(key=lambda i: i.row)
    return ([] if any(i.error for i in issues) else typed), issues


def _typed_row(number: int, values: dict, issues: list[Issue]) -> dict:
    def problem(column, message):
        issues.append(Issue(number, column, "invalid-value", message))

    def text(column):
        return _text(values.get(column))

    def decimal(column, places):
        raw = values.get(column)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            return None
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            value = _excel_number(float(raw))
        else:
            if not DECIMAL.match(str(raw).strip()):
                problem(column, "Write a number with a dot for decimals and no thousands separators, like 4500.00.")
                return None
            value = Decimal(str(raw).strip())
        value = value.normalize()
        if value.as_tuple().exponent < -places:
            problem(column, f"Use at most {places} decimals.")
            return None
        return value

    def yes_no(column):
        value = text(column)
        if value is None:
            return None
        if value.lower() in ("yes", "y", "true", "1"):
            return True
        if value.lower() in ("no", "n", "false", "0"):
            return False
        problem(column, "Write yes or no.")
        return None

    def choice(column, allowed):
        value = text(column)
        if value is not None and value.lower() not in allowed:
            problem(column, f"Write one of: {', '.join(sorted(allowed))}.")
            return None
        return value and value.lower()

    for column in ("compare_at_price",):
        decimal(column, 2)
    sale_step = decimal("sale_step", 3)
    if sale_step is not None and sale_step <= 0:
        problem("sale_step", "The step must be more than 0.")
    weight = decimal("weight_grams", 0)
    if weight is not None and weight <= 0:
        problem("weight_grams", "The weight must be more than 0.")
    choice("condition", CONDITIONS)
    attributes = text("attributes")
    if attributes and any("=" not in pair or pair.strip().startswith("=")
                          for pair in attributes.split(";") if pair.strip()):
        problem("attributes", "Write specifications as Name=Value pairs separated by ;, like Voltage=12 V.")

    name = text("name")
    if name is not None and not 3 <= len(name) <= 200:
        problem("name", "A name has 3-200 characters.")
    barcode = text("barcode")
    if barcode is not None and not re.fullmatch(r"[A-Z0-9]{1,64}", barcode.upper()):
        problem("barcode", "A barcode has up to 64 letters and digits.")
    price, cost = decimal("price", 2), decimal("cost", 2)
    for column, value in (("price", price), ("cost", cost)):
        if value is not None and value < 0:
            problem(column, "The amount cannot be negative.")

    part_numbers = {}
    for column, kind in PART_COLUMNS.items():
        if column in values:
            value = text(column)
            if value is not None:
                part_numbers[kind] = [p.strip() for p in value.split(";") if p.strip()]
    return {
        "row": number,
        "sku": text("sku").upper(),
        "name": name,
        "price": None if price is None else float(price),
        "taxable": yes_no("taxable"),
        "barcode": barcode and barcode.upper(),
        "unit": choice("unit", UNITS),
        "brand": text("brand"),
        "mpn": text("mpn"),
        "odoo_category": text("odoo_category"),
        "cost": None if cost is None else float(cost),
        "supplier": text("supplier"),
        "part_numbers": part_numbers,
    }


def print_issues(issues: list[dict] | list[Issue]) -> None:
    for issue in issues:
        if isinstance(issue, Issue):
            kind, row, column, code, message = ("ERROR" if issue.error else "WARN"), issue.row, issue.column, issue.code, issue.message
        else:
            kind, row, column, code, message = "ERROR", issue["row"], issue["column"], issue["code"], issue["message"]
        where = "file" if row == 0 else f"row {row}"
        print(f"  {kind:5} {where:8} {column or '':20} {code:20} {message}")


# ---- commands ------------------------------------------------------------------------------------


def command_validate(path: Path) -> int:
    headers, rows = read(path)
    typed, issues = check(headers, rows)
    print(f"{path.name}: {len(rows)} rows")
    print_issues(issues)
    errors = sum(1 for i in issues if i.error)
    print(f"{errors} error(s). " + ("The file can be loaded into Odoo and the website." if not errors else "Fix them and check again."))
    return 1 if errors else 0


def command_odoo(path: Path, apply: bool) -> int:
    from odoo_client import Odoo

    headers, rows = read(path)
    typed, issues = check(headers, rows)
    print(f"{path.name}: {len(rows)} rows")
    if any(i.error for i in issues):
        print_issues(issues)
        print("The file has errors; nothing was sent to Odoo.")
        return 1
    print_issues([i for i in issues if not i.error])
    odoo = Odoo(timeout=1800)  # 10 000 rows run in one transaction
    result = odoo.call("merx.product.import", "import_rows", rows=typed, apply=apply)
    print_issues(result["issues"])
    print(f"  create {len(result['created'])}, update {len(result['updated'])}, unchanged {len(result['unchanged'])}")
    if result["new_brands"]:
        print(f"  new brands: {', '.join(result['new_brands'])} (they must also exist on the website)")
    if result["issues"]:
        print(f"{len(result['issues'])} error(s) in Odoo. Nothing was saved.")
        return 1
    print("Saved in Odoo." if result["applied"] else "Check passed. Nothing saved: run again with --apply.")
    return 0


def command_template(path: Path) -> int:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    fills = {"both": "DDEBF7", "odoo": "E2EFDA", "website": "FFF2CC"}
    workbook = Workbook()
    products = workbook.active
    products.title = "Products"
    products.append(list(COLUMNS))
    for position, (column, (used_by, _required, _help, _example)) in enumerate(COLUMNS.items(), start=1):
        header = products.cell(row=1, column=position)
        header.font = Font(bold=True)
        header.fill = PatternFill("solid", fgColor=fills[used_by])
        letter = header.column_letter
        wide = {"name": 36, "description": 48, "category": 28, "attributes": 36, "oem_numbers": 26, "supplier": 24}
        products.column_dimensions[letter].width = wide.get(column, max(14, len(column) + 4))
        if column in ("sku", "barcode", "mpn", "oem_numbers", "aftermarket_numbers", "interchange_numbers",
                      "superseded_numbers"):
            products.column_dimensions[letter].number_format = "@"  # keeps leading zeros
    products.freeze_panes = "B2"
    lists = {"taxable": "yes,no", "unit": ",".join(sorted(UNITS)), "condition": ",".join(sorted(CONDITIONS))}
    for column, options in lists.items():
        letter = products.cell(row=1, column=list(COLUMNS).index(column) + 1).column_letter
        validation = DataValidation(type="list", formula1=f'"{options}"', allow_blank=True)
        validation.add(f"{letter}2:{letter}{MAX_ROWS + 1}")
        products.add_data_validation(validation)

    guide = workbook.create_sheet("Instructions")
    guide.append(["How to fill in this file"])
    guide["A1"].font = Font(bold=True, size=13)
    for line in (
        "One row per product. Keep the header row; the column order does not matter.",
        "The same file is loaded into Odoo (the till and stock) and into the website. Blue columns go to both,",
        "green only to Odoo, yellow only to the website.",
        "A blank cell on an existing product leaves it unchanged, so a file with only sku and price updates prices.",
        "Before loading, run: python tools/product_sheet.py validate <file>. It rejects the whole file if any SKU",
        "is missing, repeated (ignoring hyphens) or badly formed.",
        "Do not add opening_stock or reorder_level columns: stock is counted in Odoo.",
        "",
    ):
        guide.append([line])
    guide.append(["Column", "Goes to", "Required for new products", "Format", "Example"])
    for cell in guide[guide.max_row]:
        cell.font = Font(bold=True)
    for column, (used_by, required, help_text, example) in COLUMNS.items():
        guide.append([column, {"both": "Odoo and website", "odoo": "Odoo", "website": "Website"}[used_by],
                      "yes" if required else "", help_text, example])
        guide.cell(row=guide.max_row, column=1).fill = PatternFill("solid", fgColor=fills[used_by])
    for letter, width in zip("ABCDE", (22, 18, 14, 90, 34)):
        guide.column_dimensions[letter].width = width
    for row in guide.iter_rows(min_row=10):
        row[3].alignment = Alignment(wrap_text=True)
    workbook.save(path)
    print(f"Template written to {path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate").add_argument("file", type=Path)
    odoo = sub.add_parser("odoo")
    odoo.add_argument("file", type=Path)
    odoo.add_argument("--apply", action="store_true", help="save in Odoo (default: check only)")
    sub.add_parser("template").add_argument("file", type=Path)
    args = parser.parse_args()
    if args.command == "validate":
        return command_validate(args.file)
    if args.command == "odoo":
        return command_odoo(args.file, args.apply)
    return command_template(args.file)


if __name__ == "__main__":
    sys.exit(main())
