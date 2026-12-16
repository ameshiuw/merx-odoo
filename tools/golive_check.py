"""Is this Odoo ready to open the shop? (story S1909)

    python tools/golive_check.py config/piston-plus.toml [--website website-products.csv]

Run against the production Odoo before the doors open (and on the rehearsal copy before that). It
reads the configuration file and Odoo through the JSON-2 API and prints PASS, WARN or FAIL per item.
Exit code 1 while anything FAILs. WARN items are allowed, but someone must have looked at them.

With --website (written by tools/export_website_products.sh) it also requires zero differences
between Odoo and the website (tools/compare.py).
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from odoo_client import Odoo  # noqa: E402

# Records the local tests and checks create. None of them may reach production.
TEST_DATA_CODES = ("FG2", "E2E-", "BP-DEMO")
TEST_EMPLOYEES = ("Test Cashier", "Test Manager")

results: list[tuple[str, str, str]] = []


def report(status: str, item: str, detail: str) -> None:
    results.append((status, item, detail))
    print(f"  {status:4}  {item}: {detail}")


def check_config(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    open_items = [line.strip() for line in text.splitlines() if "TO CONFIRM" in line and not line.lstrip().startswith("# Values")]
    report("FAIL" if open_items else "PASS", "Configuration confirmed",
           f"{len(open_items)} value(s) still marked TO CONFIRM in {path.name}" if open_items else "no open values")
    for line in open_items:
        print(f"          - {line[:110]}")
    return tomllib.loads(text)


def check_company(odoo: Odoo, config: dict) -> int:
    company = odoo.search_read("res.company", [], ["name", "currency_id", "chart_template", "account_sale_tax_id"],
                               limit=1, order="id")[0]
    expected = config["company"]
    ok = (company["name"] == expected["name"] and company["currency_id"][1] == expected["currency"]
          and company["chart_template"] == expected["chart_template"])
    report("PASS" if ok else "FAIL", "Company", f"{company['name']}, {company['currency_id'][1]}, chart {company['chart_template']}")
    tax = company["account_sale_tax_id"]
    if not tax:
        report("FAIL", "VAT", "no default sale tax")
    else:
        row = odoo.search_read("account.tax", [("id", "=", tax[0])], ["name", "price_include_override"])[0]
        report("PASS" if row["price_include_override"] == "tax_included" else "FAIL", "VAT",
               f"default sale tax {row['name']}, {row['price_include_override'] or 'company default'}")
    return company["id"]


def check_till(odoo: Odoo, company_id: int) -> dict | None:
    tills = odoo.search_read("pos.config", [("company_id", "=", company_id)],
                             ["name", "module_pos_hr", "payment_method_ids", "receipt_header", "epson_printer_ip",
                              "advanced_employee_ids", "basic_employee_ids", "merx_discount_limit",
                              "set_maximum_difference", "amount_authorized_diff", "restrict_price_control"])
    if not tills:
        report("FAIL", "Till", "no point of sale configured: run tools/configure.py")
        return None
    till = tills[0]
    cash_limit = f"{till['amount_authorized_diff']:g}" if till["set_maximum_difference"] else "none"
    report("PASS" if till["module_pos_hr"] and till["restrict_price_control"] else "FAIL", "Till rights",
           f"{till['name']}: PIN login {'on' if till['module_pos_hr'] else 'OFF'}, price changes "
           f"{'managers only' if till['restrict_price_control'] else 'by anyone'}, discounts above "
           f"{till['merx_discount_limit']:g}% need a manager, cash difference limit {cash_limit}")
    header = till["receipt_header"] or ""
    report("FAIL" if not header or "TO CONFIRM" in header else "PASS", "Receipt header",
           header.replace("\n", " | ")[:100] or "empty")
    report("PASS" if till["epson_printer_ip"] else "WARN", "Receipt printer",
           till["epson_printer_ip"] or "no network printer set: receipts print through the browser")
    open_sessions = odoo.search_read("pos.session", [("config_id", "=", till["id"]), ("state", "!=", "closed")], ["name", "state"])
    report("FAIL" if open_sessions else "PASS", "Till sessions",
           ", ".join(f"{s['name']} {s['state']}" for s in open_sessions) + " still open" if open_sessions
           else "all closed: the first session opens on the day")
    return till


def check_staff(odoo: Odoo, till: dict) -> None:
    employees = {e["id"]: e for e in odoo.search_read(
        "hr.employee", [("id", "in", till["advanced_employee_ids"] + till["basic_employee_ids"])],
        ["name", "pin", "user_id"])}
    tests = [e["name"] for e in employees.values() if e["name"] in TEST_EMPLOYEES]
    report("FAIL" if tests else "PASS", "No test employees", ", ".join(tests) + " must be removed" if tests else "none")
    cashiers = [employees[i] for i in till["basic_employee_ids"] if i in employees]
    no_pin = [e["name"] for e in cashiers if not e["pin"]]
    report("FAIL" if not cashiers or no_pin else "PASS", "Cashiers",
           f"{len(cashiers)} listed" + (f"; without PIN: {', '.join(no_pin)}" if no_pin else "")
           if cashiers else "none listed in [pos.rights] cashiers")
    managers = [employees[i] for i in till["advanced_employee_ids"] if i in employees]
    with_pin = [m for m in managers if m["pin"]]
    group = odoo.ref("point_of_sale.group_pos_manager")
    pos_managers = set(odoo.search("res.users", [("all_group_ids", "in", [group])])) if group else set()
    can_close_big = [m["name"] for m in with_pin if m["user_id"] and m["user_id"][0] in pos_managers]
    report("FAIL" if not with_pin else "PASS", "Managers with a PIN",
           ", ".join(m["name"] for m in with_pin) or "none: nobody can approve discounts at the till")
    report("FAIL" if not can_close_big else "PASS", "Managers with an Odoo login",
           ", ".join(can_close_big) or "none: nobody at the till can accept a cash difference above the limit")


def check_products(odoo: Odoo) -> None:
    products = odoo.search_read("product.product", [("is_storable", "=", True), ("default_code", "!=", False)],
                                ["default_code", "lst_price", "barcode", "qty_available"])
    report("PASS" if products else "FAIL", "Products", f"{len(products)} stocked products with a SKU")
    test = [p["default_code"] for p in products if p["default_code"].startswith(TEST_DATA_CODES)]
    report("FAIL" if test else "PASS", "No test products",
           f"{len(test)} from local checks, for example {', '.join(test[:3])}" if test else "none")
    no_price = [p["default_code"] for p in products if p["lst_price"] <= 0]
    report("FAIL" if no_price else "PASS", "Prices", f"{len(no_price)} without a price, for example {', '.join(no_price[:3])}"
           if no_price else "every product has a price")
    no_barcode = [p for p in products if not p["barcode"]]
    report("WARN" if no_barcode else "PASS", "Barcodes",
           f"{len(no_barcode)} without a barcode (search by SKU or part number, or print internal labels)"
           if no_barcode else "every product has one")
    counted = [p for p in products if p["qty_available"] > 0]
    report("PASS" if counted else "FAIL", "Opening stock",
           f"{len(counted)} of {len(products)} products have stock; {len(products) - len(counted)} have none"
           + (" (check they really are out of stock)" if len(counted) < len(products) else ""))
    negative = odoo.search_read("stock.quant", [("location_id.usage", "=", "internal"), ("quantity", "<", 0)],
                                ["product_id", "quantity"], limit=5)
    report("FAIL" if negative else "PASS", "No negative stock",
           ", ".join(f"{q['product_id'][1]} {q['quantity']:g}" for q in negative) if negative else "none")


def check_website(odoo: Odoo, path: Path) -> None:
    from compare import differences, odoo_products, website_products

    found = differences(odoo_products(), website_products(path))
    report("FAIL" if found else "PASS", "Odoo and website match",
           f"{len(found)} difference(s): run tools/compare.py {path.name}" if found else "same SKUs and prices")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("config", type=Path)
    parser.add_argument("--website", type=Path, help="CSV from tools/export_website_products.sh")
    args = parser.parse_args()

    odoo = Odoo(timeout=300)
    print(f"Go-live check of {odoo.url} database {odoo.db}\n")
    config = check_config(args.config)
    company_id = check_company(odoo, config)
    till = check_till(odoo, company_id)
    if till:
        check_staff(odoo, till)
    check_products(odoo)
    if args.website:
        check_website(odoo, args.website)
    else:
        report("WARN", "Odoo and website match", "not checked: pass --website website-products.csv")

    fails = sum(1 for status, *_ in results if status == "FAIL")
    warns = sum(1 for status, *_ in results if status == "WARN")
    print(f"\n{fails} FAIL, {warns} WARN. " + ("Not ready to open." if fails else "Ready to open."))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
