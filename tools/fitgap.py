"""Odoo 19 Community fit-gap checks (story S1701, decision D11).

    python tools/fitgap.py            # run every check, print a table, write fit-gap-results.json

Runs against a configured Odoo (tools/configure.py first) through the JSON-2 API, the same way the
Merx ERP adapter will. Every run creates its own products, partners and orders, prefixed with the
run id, so it can be repeated on a development database. Never run it against production.

Each check prints PASS, FAIL (the behaviour D11 relies on is missing: use the fallback) or INFO
(a fact to record, no expectation). Checks 2 and 9 are answered from Odoo's source and docs and
are recorded in docs/fit-gap.md, not here.
"""

from __future__ import annotations

import datetime
import json
import sys
import time
import traceback
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from odoo_client import Odoo, OdooError  # noqa: E402

RUN = "FG" + datetime.datetime.now().strftime("%y%m%d%H%M%S")
results: list[dict] = []


def record(check: str, title: str, status: str, detail: str) -> None:
    results.append({"check": check, "title": title, "status": status, "detail": detail})
    print(f"{status:5} {check:4} {title}: {detail}")


def check(number: str, title: str):
    """Runs the decorated function as one check; an exception is recorded as ERROR."""

    def wrap(func):
        def run(ctx):
            try:
                func(ctx, lambda status, detail: record(number, title, status, detail))
            except Exception as error:  # noqa: BLE001 - every failure must end up in the report
                detail = str(error) if isinstance(error, OdooError) else traceback.format_exc(limit=3)
                record(number, title, "ERROR", detail.strip().splitlines()[-1][:400])

        run.number = number
        return run

    return wrap


# ------------------------------------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------------------------------------


class Context:
    def __init__(self, odoo: Odoo):
        self.odoo = odoo
        self.company = odoo.search("res.company", [], limit=1, order="id")[0]
        wh = odoo.search_read("stock.warehouse", [("company_id", "=", self.company)],
                              ["lot_stock_id", "view_location_id", "in_type_id", "out_type_id", "int_type_id"],
                              limit=1, order="id")[0]
        self.warehouse = wh["id"]
        self.stock = wh["lot_stock_id"][0]
        self.in_type, self.out_type, self.int_type = wh["in_type_id"][0], wh["out_type_id"][0], wh["int_type_id"][0]
        self.bins = {b["name"]: b["id"] for b in odoo.search_read(
            "stock.location", [("location_id", "=", self.stock), ("usage", "=", "internal")], ["name"])}
        self.damaged = odoo.search("stock.location", [("location_id", "=", wh["view_location_id"][0]),
                                                      ("name", "=", "Damaged")], limit=1)
        self.supplier_loc = odoo.ref("stock.stock_location_suppliers")
        self.customer_loc = odoo.ref("stock.stock_location_customers")
        self.unit = odoo.ref("uom.product_uom_unit")
        self.litre = odoo.ref("uom.product_uom_litre")
        self.category = odoo.search("product.category", [("name", "=", "Filters")], limit=1)[0]
        self.sale_tax = odoo.search_read("res.company", [("id", "=", self.company)],
                                         ["account_sale_tax_id"])[0]["account_sale_tax_id"][0]
        self.supplier = odoo.create("res.partner", {"name": f"{RUN} Supplier", "is_company": True})
        self.customer = odoo.create("res.partner", {"name": f"{RUN} Customer"})
        self.counter = 0

    def product(self, price: float = 1180.0, **values) -> dict:
        """A storable product; returns {'tmpl': id, 'id': variant id, 'sku': ...}."""
        self.counter += 1
        sku = f"{RUN}-{self.counter:02d}"
        tmpl = self.odoo.create("product.template", {
            "name": f"{RUN} part {self.counter}", "default_code": sku, "type": "consu", "is_storable": True,
            "list_price": price, "categ_id": self.category, "taxes_id": [(6, 0, [self.sale_tax])],
            "available_in_pos": True, **values,
        })
        variant = self.odoo.search_read("product.product", [("product_tmpl_id", "=", tmpl)], ["id"])[0]["id"]
        return {"tmpl": tmpl, "id": variant, "sku": sku}

    def set_qty(self, product: dict, qty: float, location: int | None = None, lot: int | None = None) -> None:
        values = {"product_id": product["id"], "location_id": location or self.stock, "inventory_quantity": qty}
        if lot:
            values["lot_id"] = lot
        quant = self.odoo.call("stock.quant", "create", vals_list=[values], context={"inventory_mode": True})
        self.odoo.call("stock.quant", "action_apply_inventory", ids=quant)

    def quants(self, product: dict, location: int | None = None) -> list[dict]:
        return self.odoo.search_read(
            "stock.quant", [("product_id", "=", product["id"]), ("location_id", "child_of", location or self.stock)],
            ["location_id", "quantity", "reserved_quantity", "write_date", "lot_id"])

    def on_hand(self, product: dict, location: int | None = None) -> tuple[float, float]:
        rows = self.quants(product, location)
        return sum(r["quantity"] for r in rows), sum(r["reserved_quantity"] for r in rows)

    def validate(self, picking: int, lot_name: str | None = None) -> None:
        """Sets done quantities to the demand (with a new lot if given) and validates the transfer."""
        odoo = self.odoo
        odoo.call("stock.picking", "action_assign", ids=[picking])
        moves = odoo.search_read("stock.move", [("picking_id", "=", picking)], ["product_uom_qty", "move_line_ids"])
        for move in moves:
            if lot_name:
                for line in move["move_line_ids"]:
                    odoo.write("stock.move.line", [line], {"lot_name": lot_name})
            odoo.write("stock.move", [move["id"]], {"quantity": move["product_uom_qty"], "picked": True})
        result = odoo.call("stock.picking", "button_validate", ids=[picking])
        if isinstance(result, dict) and result.get("res_model"):
            raise RuntimeError(f"validation opened a wizard: {result['res_model']}")

    def transfer(self, picking_type: int, source: int, dest: int, product: dict, qty: float, partner=None) -> int:
        return self.odoo.create("stock.picking", {
            "picking_type_id": picking_type, "location_id": source, "location_dest_id": dest,
            "partner_id": partner,
            "move_ids": [(0, 0, {"product_id": product["id"], "product_uom_qty": qty,
                                 "location_id": source, "location_dest_id": dest})],
        })

    def sale_order(self, product: dict, qty: float, price: float | None = None, ref: str | None = None) -> int:
        line = {"product_id": product["id"], "product_uom_qty": qty}
        if price is not None:
            line["price_unit"] = price
        return self.odoo.create("sale.order", {
            "partner_id": self.customer, "client_order_ref": ref, "order_line": [(0, 0, line)],
        })


class Pos:
    """Opens a POS session and records counter sales the way the POS front end sends them."""

    def __init__(self, ctx: Context):
        self.ctx = ctx
        odoo = ctx.odoo
        self.config = odoo.search("pos.config", [("company_id", "=", ctx.company)], limit=1)[0]
        open_sessions = odoo.search("pos.session", [("config_id", "=", self.config), ("state", "!=", "closed")])
        if open_sessions:
            self.session = open_sessions[0]
        else:
            self.session = odoo.create("pos.session", {"config_id": self.config})
            odoo.call("pos.session", "set_opening_control", ids=[self.session], cashbox_value=0, notes=RUN)
        session = odoo.search_read("pos.session", [("id", "=", self.session)], ["payment_method_ids"])[0]
        methods = odoo.search_read("pos.payment.method", [("id", "in", session["payment_method_ids"])],
                                   ["is_cash_count"])
        self.cash = next(m["id"] for m in methods if m["is_cash_count"])
        self.card = next((m["id"] for m in methods if not m["is_cash_count"]), None)
        self.pricelist = odoo.search_read("pos.config", [("id", "=", self.config)], ["pricelist_id"])[0]["pricelist_id"]

    def sell(self, product: dict, qty: float, price_incl: float, method: int | None = None,
             refund_of: int | None = None) -> int:
        """A paid counter sale of ``qty`` at ``price_incl`` (VAT included), as one line.

        A negative ``qty`` with ``refund_of`` (the original order line) is a refund, paid back with
        ``method`` (default cash), the way the till sends it.
        """
        total = round(qty * price_incl, 2)
        untaxed = round(total / 1.18, 2)
        now = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d %H:%M:%S")
        line = {
            "uuid": str(uuid.uuid4()), "product_id": product["id"], "qty": qty, "price_unit": price_incl,
            "price_subtotal": untaxed, "price_subtotal_incl": total, "discount": 0,
            "tax_ids": [(6, 0, [self.ctx.sale_tax])], "full_product_name": product["sku"],
        }
        if refund_of:
            line["refunded_orderline_id"] = refund_of
        order = {
            "uuid": str(uuid.uuid4()),
            "session_id": self.session,
            "pricelist_id": self.pricelist and self.pricelist[0],
            "partner_id": False,
            "state": "paid",
            "amount_paid": total, "amount_total": total, "amount_tax": round(total - untaxed, 2),
            "amount_return": 0,
            "date_order": now,
            "lines": [(0, 0, line)],
            "payment_ids": [(0, 0, {"payment_method_id": method or self.cash, "amount": total, "payment_date": now})],
        }
        result = self.ctx.odoo.call("pos.order", "sync_from_ui", orders=[order])
        return result["pos.order"][0]["id"]

    def close(self) -> None:
        self.ctx.odoo.call("pos.session", "action_pos_session_closing_control", ids=[self.session])


# ------------------------------------------------------------------------------------------------
# D11 checks
# ------------------------------------------------------------------------------------------------


@check("D1", "JSON-2 API (/json/2/<model>/<method>, bearer API key)")
def check_json2(ctx, result):
    version = ctx.odoo.call("ir.module.module", "search_read", domain=[("name", "=", "base")],
                            fields=["latest_version"])[0]["latest_version"]
    result("PASS", f"every call in this run used JSON-2; base module {version}")


@check("D3", "External API on self-hosted Community")
def check_external_api(ctx, result):
    enterprise = ctx.odoo.search("ir.module.module", [("name", "=", "web_enterprise")])
    result("PASS" if not enterprise else "INFO",
           "API key access works on this self-hosted Community server" + ("" if not enterprise else " (Enterprise modules present)"))


@check("D4", "stock.quant write_date changes on every stock change")
def check_quant_write_date(ctx, result):
    odoo = ctx.odoo
    product = ctx.product()
    ctx.set_qty(product, 5)
    stamps = [max(q["write_date"] for q in ctx.quants(product))]
    steps = []

    def after(label):
        time.sleep(1.1)  # write_date has one-second precision
        steps.append(label)
        rows = ctx.quants(product)
        stamps.append(max((q["write_date"] for q in rows), default=None))

    time.sleep(1.1)
    receipt = ctx.transfer(ctx.in_type, ctx.supplier_loc, ctx.stock, product, 2, ctx.supplier)
    ctx.validate(receipt)
    after("receipt +2")
    delivery = ctx.transfer(ctx.out_type, ctx.stock, ctx.customer_loc, product, 1, ctx.customer)
    odoo.call("stock.picking", "action_confirm", ids=[delivery])
    odoo.call("stock.picking", "action_assign", ids=[delivery])
    after("reservation of 1")
    ctx.validate(delivery)
    after("delivery -1")
    ctx.set_qty(product, 0)
    after("count to 0")
    changed = [f"{label}: {'changed' if new and new != old else 'NOT changed'}"
               for label, old, new in zip(steps, stamps, stamps[1:])]
    left = ctx.quants(product)
    gone = "quant removed at 0" if not left else f"{len(left)} quant(s) kept at 0"
    ok = all("NOT" not in c for c in changed[:-1])
    result("PASS" if ok else "FAIL", "; ".join(changed) + f"; {gone}")


@check("D5", "sale.order.client_order_ref is searchable")
def check_client_order_ref(ctx, result):
    product = ctx.product()
    ref = f"{RUN}-WEB-0001"
    order = ctx.sale_order(product, 1, ref=ref)
    found = ctx.odoo.search("sale.order", [("client_order_ref", "=", ref)])
    result("PASS" if found == [order] else "FAIL", f"search by client_order_ref returned {found}, expected [{order}]")


@check("D6", "A confirmed online sale order reserves stock the POS cannot sell")
def check_reservation_vs_pos(ctx, result):
    odoo = ctx.odoo
    product = ctx.product()
    ctx.set_qty(product, 1)
    order = ctx.sale_order(product, 1, ref=f"{RUN}-WEB-0002")
    odoo.call("sale.order", "action_confirm", ids=[order])
    qty, reserved = ctx.on_hand(product)
    pos = Pos(ctx)
    pos.sell(product, 1, 1180.0)
    qty_after, reserved_after = ctx.on_hand(product)
    pickings = odoo.search_read("stock.picking", [("sale_id", "=", order)], ["state"])
    detail = (f"before POS: on hand {qty:g}, reserved {reserved:g}; POS sale of the reserved unit accepted; "
              f"after: on hand {qty_after:g}, reserved {reserved_after:g}, online delivery {pickings[0]['state']}")
    result("FAIL" if qty_after < 0 or pickings[0]["state"] != "assigned" else "PASS", detail)


@check("D7", "POS sells below zero (counter pre-orders)")
def check_pos_negative(ctx, result):
    product = ctx.product()
    pos = Pos(ctx)
    pos.sell(product, 2, 1180.0)
    qty, _ = ctx.on_hand(product)
    result("INFO", f"POS sale of 2 with no stock accepted; on hand now {qty:g}"
                   + (" (negative stock allowed)" if qty < 0 else ""))


@check("D8", "Decimal quantities in litres (POS and stock)")
def check_decimal_uom(ctx, result):
    product = ctx.product(price=2500.0, uom_id=ctx.litre)
    ctx.set_qty(product, 4)
    Pos(ctx).sell(product, 0.5, 2500.0)
    qty, _ = ctx.on_hand(product)
    rounding = ctx.odoo.search_read("uom.uom", [("id", "=", ctx.litre)], ["rounding", "name"])[0]
    result("PASS" if abs(qty - 3.5) < 1e-6 else "FAIL",
           f"4 L less a 0.5 L counter sale leaves {qty:g} L (unit rounding {rounding['rounding']})")


@check("D10", "Prices including 18% VAT: Odoo's split for the website to match")
def check_tax_included(ctx, result):
    odoo = ctx.odoo
    product = ctx.product()
    rows = []
    for price in (1180.0, 999.0, 33.0, 1250.5):
        order = ctx.sale_order(product, 1, price=price)
        so = odoo.search_read("sale.order", [("id", "=", order)], ["amount_untaxed", "amount_tax", "amount_total"])[0]
        expected_tax = round(price - round(price / 1.18, 2), 2)
        rows.append((price, so["amount_untaxed"], so["amount_tax"], so["amount_total"], expected_tax))
    method = odoo.search_read("res.company", [("id", "=", ctx.company)], ["tax_calculation_rounding_method"])[0]
    same = all(abs(total - price) < 0.005 and abs(tax - exp) < 0.005 for price, _u, tax, total, exp in rows)
    detail = "; ".join(f"{p:g} = {u:.2f} + VAT {t:.2f}" for p, u, t, _tot, _e in rows)
    result("PASS" if same else "FAIL",
           f"{detail}. Total stays the shelf price; VAT = price - round(price / 1.18, 2); "
           f"rounding {method['tax_calculation_rounding_method']}")


# ------------------------------------------------------------------------------------------------
# Scope requirements: inventory and purchasing (S1702, S1703)
# ------------------------------------------------------------------------------------------------


@check("I1", "Receive against a PO with supplier lead time and a lot")
def check_purchase_receipt(ctx, result):
    odoo = ctx.odoo
    product = ctx.product(tracking="lot")
    odoo.create("product.supplierinfo", {"partner_id": ctx.supplier, "product_tmpl_id": product["tmpl"],
                                         "price": 700, "delay": 3, "min_qty": 1})
    po = odoo.create("purchase.order", {"partner_id": ctx.supplier,
                                        "order_line": [(0, 0, {"product_id": product["id"], "product_qty": 10})]})
    odoo.call("purchase.order", "button_confirm", ids=[po])
    order = odoo.search_read("purchase.order", [("id", "=", po)], ["state", "picking_ids", "order_line"])[0]
    line = odoo.search_read("purchase.order.line", [("id", "in", order["order_line"])], ["price_unit", "date_planned"])[0]
    receipt = order["picking_ids"][0]
    lot = f"{RUN}-LOT1"
    ctx.validate(receipt, lot_name=lot)
    qty, _ = ctx.on_hand(product)
    lots = {q["lot_id"][1] for q in ctx.quants(product) if q["lot_id"]}
    planned = datetime.datetime.fromisoformat(line["date_planned"]).date()
    lead = (planned - datetime.date.today()).days
    ok = qty == 10 and lots == {lot} and line["price_unit"] == 700 and lead == 3
    result("PASS" if ok else "FAIL",
           f"PO {order['state']}, supplier price {line['price_unit']:g}, expected in {lead} days, "
           f"received {qty:g} in lot {', '.join(lots)}")
    ctx.lot_product, ctx.lot_receipt = product, receipt


@check("I2", "Return goods to the supplier")
def check_supplier_return(ctx, result):
    odoo = ctx.odoo
    product, receipt = ctx.lot_product, ctx.lot_receipt
    wizard = odoo.call("stock.return.picking", "create", vals_list=[{"picking_id": receipt}],
                       context={"active_id": receipt, "active_model": "stock.picking"})[0]
    lines = odoo.search_read("stock.return.picking.line", [("wizard_id", "=", wizard)], ["id"])
    odoo.write("stock.return.picking.line", [lines[0]["id"]], {"quantity": 2})
    action = odoo.call("stock.return.picking", "action_create_returns", ids=[wizard])
    ret = action["res_id"]
    ctx.validate(ret)
    qty, _ = ctx.on_hand(product)
    po_line = odoo.search_read("purchase.order.line", [("product_id", "=", product["id"])], ["qty_received"])[0]
    result("PASS" if qty == 8 and po_line["qty_received"] == 8 else "FAIL",
           f"returned 2 of 10: on hand {qty:g}, PO received quantity now {po_line['qty_received']:g}")


@check("I3", "Move stock to a bin and to the Damaged location")
def check_bins(ctx, result):
    product = ctx.product()
    ctx.set_qty(product, 6)
    shelf = ctx.bins.get("Shelf A")
    ctx.validate(ctx.transfer(ctx.int_type, ctx.stock, shelf, product, 4))
    damaged = ctx.damaged[0]
    ctx.validate(ctx.transfer(ctx.int_type, shelf, damaged, product, 1))
    sellable, _ = ctx.on_hand(product)
    on_shelf, _ = ctx.on_hand(product, shelf)
    in_damaged, _ = ctx.on_hand(product, damaged)
    ok = (sellable, on_shelf, in_damaged) == (5, 3, 1)
    result("PASS" if ok else "FAIL",
           f"WH/Stock incl. bins {sellable:g} (Shelf A {on_shelf:g}); Damaged {in_damaged:g}, outside sellable stock")


@check("I4", "Stock count and scrap")
def check_count_and_scrap(ctx, result):
    odoo = ctx.odoo
    product = ctx.product()
    ctx.set_qty(product, 10)
    ctx.set_qty(product, 9)  # count finds one missing
    scrap = odoo.create("stock.scrap", {"product_id": product["id"], "scrap_qty": 2, "location_id": ctx.stock})
    odoo.call("stock.scrap", "action_validate", ids=[scrap])
    qty, _ = ctx.on_hand(product)
    state = odoo.search_read("stock.scrap", [("id", "=", scrap)], ["state", "scrap_location_id"])[0]
    result("PASS" if qty == 7 and state["state"] == "done" else "FAIL",
           f"count 10 -> 9, scrap 2 to {state['scrap_location_id'][1]}: on hand {qty:g}")


@check("I5", "Reordering rule creates a purchase request")
def check_reorder(ctx, result):
    odoo = ctx.odoo
    product = ctx.product()
    odoo.create("product.supplierinfo", {"partner_id": ctx.supplier, "product_tmpl_id": product["tmpl"],
                                         "price": 500, "delay": 2})
    ctx.set_qty(product, 1)
    rule = odoo.create("stock.warehouse.orderpoint", {"product_id": product["id"], "location_id": ctx.stock,
                                                      "warehouse_id": ctx.warehouse, "product_min_qty": 3,
                                                      "product_max_qty": 10, "trigger": "manual"})
    odoo.call("stock.warehouse.orderpoint", "action_replenish", ids=[rule])
    lines = odoo.search_read("purchase.order.line", [("product_id", "=", product["id"])],
                             ["product_qty", "order_id", "partner_id"])
    rfq = odoo.search_read("purchase.order", [("id", "=", lines[0]["order_id"][0])], ["state"])[0] if lines else None
    ok = bool(lines) and lines[0]["product_qty"] == 9 and rfq["state"] in ("draft", "sent")
    result("PASS" if ok else "FAIL",
           f"on hand 1, min 3, max 10: " + (f"RFQ for {lines[0]['product_qty']:g} from {lines[0]['partner_id'][1]} ({rfq['state']})"
                                            if lines else "no RFQ created"))


@check("I6", "Customer return of an online order")
def check_customer_return(ctx, result):
    odoo = ctx.odoo
    product = ctx.product()
    ctx.set_qty(product, 3)
    order = ctx.sale_order(product, 1, ref=f"{RUN}-WEB-0003")
    odoo.call("sale.order", "action_confirm", ids=[order])
    delivery = odoo.search("stock.picking", [("sale_id", "=", order)])[0]
    ctx.validate(delivery)
    wizard = odoo.call("stock.return.picking", "create", vals_list=[{"picking_id": delivery}],
                       context={"active_id": delivery, "active_model": "stock.picking"})[0]
    lines = odoo.search_read("stock.return.picking.line", [("wizard_id", "=", wizard)], ["id"])
    odoo.write("stock.return.picking.line", [lines[0]["id"]], {"quantity": 1})
    ret = odoo.call("stock.return.picking", "action_create_returns", ids=[wizard])["res_id"]
    ctx.validate(ret)
    qty, _ = ctx.on_hand(product)
    delivered = odoo.search_read("sale.order.line", [("order_id", "=", order)], ["qty_delivered"])[0]["qty_delivered"]
    result("PASS" if qty == 3 and delivered == 0 else "FAIL",
           f"sold 1 of 3 and returned it: on hand {qty:g}, delivered quantity on the order {delivered:g}")


@check("P2", "Refund a counter sale against the original order (cash and card)")
def check_pos_refund(ctx, result):
    odoo = ctx.odoo
    product = ctx.product()
    ctx.set_qty(product, 5)
    pos = Pos(ctx)
    details = []
    for label, method in (("cash", pos.cash), ("card", pos.card)):
        sale = pos.sell(product, 2, 1180.0, method=method)
        line = odoo.search_read("pos.order.line", [("order_id", "=", sale)], ["id"])[0]["id"]
        refund = pos.sell(product, -1, 1180.0, method=method, refund_of=line)
        refund_row = odoo.search_read("pos.order", [("id", "=", refund)], ["amount_total", "state"])[0]
        payment = odoo.search_read("pos.payment", [("pos_order_id", "=", refund)], ["payment_method_id", "amount"])[0]
        refunded = odoo.search_read("pos.order.line", [("id", "=", line)], ["refunded_qty"])[0]["refunded_qty"]
        details.append(f"{label}: refund {refund_row['amount_total']:g} paid back by "
                       f"{payment['payment_method_id'][1]}, original line refunded {refunded:g}")
    qty, _ = ctx.on_hand(product)
    result("PASS" if qty == 3 else "FAIL", "; ".join(details) + f"; stock 5 - 4 sold + 2 back = {qty:g}")


@check("P3", "Close with a cash count, difference recorded, daily sales report")
def check_pos_closing(ctx, result):
    odoo = ctx.odoo
    product = ctx.product()
    ctx.set_qty(product, 2)
    open_sessions = odoo.search("pos.session", [("state", "!=", "closed")])
    for session in open_sessions:  # start from a fresh session
        odoo.call("pos.session", "action_pos_session_closing_control", ids=[session])
    pos = Pos(ctx)
    pos.sell(product, 1, 1180.0)
    pos.sell(product, 1, 1180.0, method=pos.card)
    expected = odoo.search_read("pos.session", [("id", "=", pos.session)], ["cash_register_balance_end"])[0]
    counted = expected["cash_register_balance_end"] - 100  # the drawer is 100 short
    odoo.call("pos.session", "post_closing_cash_details", ids=[pos.session], counted_cash=counted)
    odoo.call("pos.session", "update_closing_control_state_session", ids=[pos.session], notes=f"{RUN} count")
    closed = odoo.call("pos.session", "close_session_from_ui", ids=[pos.session])
    session = odoo.search_read("pos.session", [("id", "=", pos.session)],
                               ["state", "merx_cash_difference", "merx_cash_difference_over_limit"])[0]
    report = odoo.call("report.point_of_sale.report_saledetails", "get_sale_details", session_ids=[pos.session])
    payments = {p["name"]: p["total"] for p in report.get("payments", [])}
    ok = (session["state"] == "closed" and session["merx_cash_difference"] == -100
          and not session["merx_cash_difference_over_limit"] and abs(report["currency"]["total_paid"] - 2360) < 0.01)
    result("PASS" if ok else "FAIL",
           f"closing {closed.get('successful')}: counted {counted:g} for {expected['cash_register_balance_end']:g} expected, "
           f"difference {session['merx_cash_difference']:g} recorded (within the allowed difference); "
           f"daily report total {report['currency']['total_paid']:g}, payments {payments}")


@check("P1", "POS counter sale, then session close")
def check_pos_close(ctx, result):
    odoo = ctx.odoo
    product = ctx.product()
    ctx.set_qty(product, 2)
    pos = Pos(ctx)
    order = pos.sell(product, 1, 1180.0)
    pos.close()
    session = odoo.search_read("pos.session", [("id", "=", pos.session)], ["state", "move_id"])[0]
    qty, _ = ctx.on_hand(product)
    state = odoo.search_read("pos.order", [("id", "=", order)], ["state"])[0]["state"]
    result("PASS" if session["state"] == "closed" and qty == 1 else "FAIL",
           f"order {state}, session {session['state']}, journal entry {'posted' if session['move_id'] else 'none'}, "
           f"on hand {qty:g}")


CHECKS = [check_json2, check_external_api, check_quant_write_date, check_client_order_ref,
          check_reservation_vs_pos, check_pos_negative, check_decimal_uom, check_tax_included,
          check_purchase_receipt, check_supplier_return, check_bins, check_count_and_scrap, check_reorder,
          check_customer_return, check_pos_refund, check_pos_close, check_pos_closing]


def main() -> None:
    odoo = Odoo()
    print(f"Fit-gap run {RUN} on {odoo.url} database {odoo.db}\n")
    ctx = Context(odoo)
    for run in CHECKS:
        run(ctx)
    out = Path("fit-gap-results.json")
    out.write_text(json.dumps({"run": RUN, "odoo": odoo.url, "results": results}, indent=2), encoding="utf-8")
    failed = [r for r in results if r["status"] in ("FAIL", "ERROR")]
    print(f"\n{len(results)} checks, {len(failed)} failed or errored. Results in {out}")


if __name__ == "__main__":
    main()
