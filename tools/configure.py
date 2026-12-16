"""Applies a business configuration file to Odoo through the JSON-2 API (stories S1702, S1703).

    python tools/configure.py config/piston-plus.toml

Safe to run again: every step looks up what exists and changes only what differs from the file,
so the file in the repository is the record of how Odoo is set up.
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from odoo_client import Odoo  # noqa: E402


def log(message: str) -> None:
    print(f"  {message}")


def main(path: str) -> None:
    config = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    odoo = Odoo()
    company_id = odoo.search("res.company", [], limit=1, order="id")[0]

    print("Company")
    configure_company(odoo, company_id, config["company"])
    print("Modules")
    install_modules(odoo, config["modules"]["install"])
    print("Accounting")
    load_chart(odoo, company_id, config["company"])
    configure_tax(odoo, company_id, config["tax"])
    print("Settings")
    apply_settings(odoo, company_id, config["settings"], config["company"])
    print("Warehouse")
    configure_warehouse(odoo, company_id, config["warehouse"])
    print("Product categories")
    configure_categories(odoo, config.get("categories", []), config.get("replenishment", {}))
    if "pos" in config:
        print("Point of sale")
        configure_pos(odoo, company_id, config["pos"])
    print("Done")


def configure_company(odoo: Odoo, company_id: int, company: dict) -> None:
    country = odoo.search("res.country", [("code", "=", company["country"])], limit=1)[0]
    currency = odoo.search(
        "res.currency", [("name", "=", company["currency"])], limit=1, context={"active_test": False}
    )[0]
    odoo.write("res.currency", [currency], {"active": True})
    current = odoo.search_read("res.company", [("id", "=", company_id)], ["name", "country_id", "currency_id"])[0]
    values = {}
    if current["name"] != company["name"]:
        values["name"] = company["name"]
    if not current["country_id"] or current["country_id"][0] != country:
        values["country_id"] = country
    if current["currency_id"][0] != currency:
        values["currency_id"] = currency
    if values:
        odoo.write("res.company", [company_id], values)
        log(f"updated {', '.join(values)}")
    else:
        log("unchanged")


def install_modules(odoo: Odoo, names: list[str]) -> None:
    odoo.call("ir.module.module", "update_list")
    modules = odoo.search_read("ir.module.module", [("name", "in", names)], ["name", "state"])
    missing = set(names) - {m["name"] for m in modules}
    if missing:
        raise SystemExit(f"Unknown modules (is merx-odoo/addons mounted?): {', '.join(sorted(missing))}")
    to_install = [m["id"] for m in modules if m["state"] != "installed"]
    if to_install:
        odoo.timeout = 600  # installing Inventory, Purchase and POS takes a few minutes
        odoo.call("ir.module.module", "button_immediate_install", ids=to_install)
        odoo.timeout = 30
        log("installed " + ", ".join(m["name"] for m in modules if m["id"] in to_install))
    else:
        log("all installed")
    # This repository's add-ons change with it: upgrade them so the database matches the code.
    ours = [m["id"] for m in modules if m["name"].startswith("merx_") and m["id"] not in to_install]
    if ours:
        odoo.timeout = 600
        odoo.call("ir.module.module", "button_immediate_upgrade", ids=ours)
        odoo.timeout = 30
        log("upgraded " + ", ".join(m["name"] for m in modules if m["id"] in ours))


def load_chart(odoo: Odoo, company_id: int, company: dict) -> None:
    current = odoo.search_read("res.company", [("id", "=", company_id)], ["chart_template"])[0]["chart_template"]
    if current == company["chart_template"]:
        log(f"chart of accounts {current}")
        return
    if current:
        raise SystemExit(f"Company already uses chart {current}; changing it needs a new database")
    odoo.timeout = 600
    odoo.call("account.chart.template", "try_loading", template_code=company["chart_template"], company=company_id)
    odoo.timeout = 30
    log(f"loaded chart of accounts {company['chart_template']}")


def configure_tax(odoo: Odoo, company_id: int, tax: dict) -> None:
    # Chart templates create taxes with the external id account.<company id>_<template id>.
    tax_id = odoo.ref(f"account.{company_id}_{tax['sale_tax']}")
    if not tax_id:
        raise SystemExit(f"Tax {tax['sale_tax']} not found: was the chart of accounts loaded?")
    wanted = "tax_included" if tax["price_included"] else "tax_excluded"
    odoo.ensure("account.tax", [("id", "=", tax_id)], {"price_include_override": wanted})
    odoo.ensure("res.company", [("id", "=", company_id)], {"account_sale_tax_id": tax_id})
    name = odoo.search_read("account.tax", [("id", "=", tax_id)], ["name"])[0]["name"]
    log(f"default sale tax {name}, {wanted.replace('_', ' ')}")


def apply_settings(odoo: Odoo, company_id: int, settings: dict, company: dict) -> None:
    odoo.ensure("res.company", [("id", "=", company_id)], {"cost_method": company["cost_method"]})
    defaults = odoo.call("res.config.settings", "default_get", fields=list(settings))
    changed = {key: value for key, value in settings.items() if defaults.get(key) != value}
    if not changed:
        log("unchanged")
        return
    wizard = odoo.create("res.config.settings", changed)
    odoo.timeout = 600
    odoo.call("res.config.settings", "execute", ids=[wizard])
    odoo.timeout = 30
    log("set " + ", ".join(f"{k}={v}" for k, v in changed.items()))


def configure_warehouse(odoo: Odoo, company_id: int, warehouse: dict) -> None:
    wh = odoo.search_read(
        "stock.warehouse", [("company_id", "=", company_id)], ["lot_stock_id", "view_location_id"], limit=1, order="id"
    )[0]
    odoo.ensure("stock.warehouse", [("id", "=", wh["id"])], {"name": warehouse["name"], "code": warehouse["code"]})
    log(f"{warehouse['code']} {warehouse['name']}")
    stock, view = wh["lot_stock_id"][0], wh["view_location_id"][0]
    for name in warehouse["bins"]:
        _, created = odoo.ensure(
            "stock.location",
            [("name", "=", name), ("location_id", "=", stock)],
            {"name": name, "location_id": stock, "usage": "internal", "active": True},
        )
        log(f"bin {name}{' (new)' if created else ''}")
    damaged = warehouse["damaged_location"]
    _, created = odoo.ensure(
        "stock.location",
        [("name", "=", damaged), ("location_id", "=", view)],
        {"name": damaged, "location_id": view, "usage": "internal", "active": True},
    )
    log(f"damaged goods location {damaged}{' (new)' if created else ''}")
    # Odoo 19 has no separate Scrap location: scrap orders post to the company's first
    # inventory-loss location and are listed under Inventory > Operations > Scrap.
    scrap = odoo.search_read(
        "stock.location", [("usage", "=", "inventory"), ("company_id", "=", company_id)],
        ["complete_name"], limit=1, order="id",
    )
    if not scrap:
        raise SystemExit("No inventory-loss location for scrap orders")
    log(f"scrap orders post to {scrap[0]['complete_name']}")

def configure_categories(odoo: Odoo, categories: list[dict], replenishment: dict) -> None:
    root = odoo.ref("product.product_category_all")
    buy = odoo.ref("purchase_stock.route_warehouse0_buy") if replenishment.get("buy_route") else None
    for category in categories:
        values = {"name": category["name"], "parent_id": root}
        category_id, created = odoo.ensure(
            "product.category", [("name", "=", category["name"]), ("parent_id", "=", root)], values
        )
        if buy:
            odoo.write("product.category", [category_id], {"route_ids": [(4, buy)]})
        log(f"{category['name']}{' (new)' if created else ''}{', Buy route' if buy else ''}")


def configure_pos(odoo: Odoo, company_id: int, pos: dict) -> None:
    # Odoo's "retail" start creates the till with Cash, Card and Customer Account payment methods.
    configs = odoo.search("pos.config", [("company_id", "=", company_id)], limit=1)
    if configs:
        config_id, created = configs[0], False
    else:
        config_id, created = odoo.call("pos.config", "load_onboarding_retail_scenario", with_demo_data=False)["config_id"], True
    log(f"{pos['name']}{' (new)' if created else ''}")

    methods = []
    for name in pos.get("payment_methods", []):
        found = odoo.search("pos.payment.method", [("name", "=", name), ("company_id", "=", company_id)], limit=1)
        if not found:
            raise SystemExit(f"Payment method {name} not found: create it in Point of Sale > Configuration first")
        methods.append(found[0])

    rights = pos.get("rights", {})
    values = {
        "name": pos["name"],
        "receipt_header": pos.get("receipt_header") or False,
        "receipt_footer": pos.get("receipt_footer") or False,
        "is_header_or_footer": bool(pos.get("receipt_header") or pos.get("receipt_footer")),
        "iface_tax_included": pos.get("tax_display", "total"),
        "iface_print_auto": pos.get("auto_print_receipt", False),
        "other_devices": bool(pos.get("epson_printer_ip")),
        "epson_printer_ip": pos.get("epson_printer_ip") or False,
        "manual_discount": True,
        "module_pos_hr": True,
        "restrict_price_control": rights.get("price_changes_by_managers_only", True),
        "merx_discount_limit": rights.get("discount_limit", 0),
        "set_maximum_difference": "max_cash_difference" in pos,
        "amount_authorized_diff": pos.get("max_cash_difference", 0),
    }
    current = odoo.search_read("pos.config", [("id", "=", config_id)], ["payment_method_ids", "current_session_id"])[0]
    if methods and sorted(current["payment_method_ids"]) != sorted(methods):
        if current["current_session_id"]:
            raise SystemExit("The till has an open session: close it, then run this again "
                             "(Odoo does not change payment methods during a session).")
        values["payment_method_ids"] = [(6, 0, methods)]
    for key, role_field in (("managers", "advanced_employee_ids"), ("cashiers", "basic_employee_ids")):
        names = rights.get(key) or []
        if not names:
            continue
        employees = odoo.search_read("hr.employee", [("name", "in", names), ("company_id", "=", company_id)], ["name"])
        missing = set(names) - {e["name"] for e in employees}
        if missing:
            raise SystemExit(f"Employees not found in Odoo: {', '.join(sorted(missing))}")
        values[role_field] = [(6, 0, [e["id"] for e in employees])]
    odoo.write("pos.config", [config_id], values)

    config = odoo.search_read("pos.config", [("id", "=", config_id)],
                              ["payment_method_ids", "advanced_employee_ids", "basic_employee_ids"])[0]
    names = [m["name"] for m in odoo.search_read("pos.payment.method", [("id", "in", config["payment_method_ids"])], ["name"])]
    log(f"payment methods: {', '.join(names)}")
    log(f"employee login with PIN; managers {len(config['advanced_employee_ids'])}, "
        f"cashiers {len(config['basic_employee_ids']) or 'all employees'}")
    log(f"discounts above {values['merx_discount_limit']:g}% need a manager; "
        f"price changes by {'managers only' if values['restrict_price_control'] else 'anyone'}")
    log(f"receipt printer {values['epson_printer_ip'] or 'not set (browser printing)'}")
    if values["set_maximum_difference"]:
        log(f"cash differences above {values['amount_authorized_diff']:g} need a manager at closing")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
