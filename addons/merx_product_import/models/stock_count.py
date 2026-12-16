"""Loads a stock count spreadsheet into Odoo (story S1909: the opening stocktake).

tools/stock_count.py reads the file and sends rows; this model checks them against Odoo and, with
``apply``, sets each counted quantity as an inventory adjustment named after the count. All rows or
none, like the product import: a dry run or a file with any error saves nothing.

A count replaces Odoo's quantity for that product at that bin (and lot): that is what a count means,
for the opening stocktake as for any later recount.
"""

from odoo import api, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare, float_round

from odoo.addons.merx_product_parts.models.codes import upper_trim

from .product_import import _issue, _Rollback


class StockCount(models.AbstractModel):
    _name = "merx.stock.count"
    _description = "Stock count spreadsheet import"

    @api.model
    def import_counts(self, rows, apply=False, name="Stock count"):
        """Checks, and with ``apply`` saves, counted quantities.

        :param list rows: dicts with ``row``, ``sku``, ``quantity`` and optional ``bin`` (a location
            inside the warehouse's stock location, by name) and ``lot``.
        :param bool apply: save when every row is valid; otherwise always roll back.
        :param str name: shown on the stock moves, for example "Opening stock 2027-01-19".
        :returns: dict with ``applied``, ``counted`` (rows), ``changed`` (rows whose quantity differs
            from Odoo's), ``units`` (total counted), ``not_counted`` (stocked products with a SKU
            that are not in the file) and ``issues``.
        """
        self.env["stock.quant"].check_access("write")
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id)], limit=1)
        stock = warehouse.lot_stock_id
        result = {"applied": False, "counted": 0, "changed": 0, "units": 0.0, "not_counted": 0, "issues": []}
        seen = {}
        lines = []
        Product = self.env["product.product"]
        Location = self.env["stock.location"]
        for row in rows:
            issues = []
            sku = upper_trim(row.get("sku"))
            product = Product.search([("default_code", "=", sku)], limit=1) if sku else Product
            if not product:
                issues.append(_issue(row, "sku", "unknown-sku", "No active product in Odoo has this SKU."))
            elif not product.is_storable:
                issues.append(_issue(row, "sku", "not-stocked", "This product is not tracked in stock."))
            location = stock
            if row.get("bin"):
                location = Location.search([("name", "=ilike", row["bin"].strip()), ("id", "child_of", stock.id),
                                            ("usage", "=", "internal")], limit=1)
                if not location:
                    issues.append(_issue(row, "bin", "unknown-bin",
                                         f"No bin with this name inside {stock.complete_name}."))
            quantity = row.get("quantity")
            if quantity is None:
                issues.append(_issue(row, "counted_quantity", "required", "Every row needs the counted quantity."))
            elif quantity < 0:
                issues.append(_issue(row, "counted_quantity", "invalid-value", "A count cannot be negative."))
            elif product and float_compare(
                float_round(quantity, precision_rounding=product.uom_id.rounding), quantity,
                precision_rounding=product.uom_id.rounding / 10,
            ):
                issues.append(_issue(row, "counted_quantity", "invalid-value",
                                     f"Too many decimals for {product.uom_id.name}."))
            lot_name = (row.get("lot") or "").strip()
            if product and product.tracking != "none" and not lot_name:
                issues.append(_issue(row, "lot", "required", "This product is tracked by lot: give the lot."))
            if product and product.tracking == "none" and lot_name:
                issues.append(_issue(row, "lot", "invalid-value", "This product is not tracked by lot."))
            key = (product.id, location.id if location else 0, lot_name)
            if product and key in seen:
                issues.append(_issue(row, "sku", "duplicate-count",
                                     f"Counted twice for the same bin and lot (also on row {seen[key]})."))
            if not issues:  # a row with its own errors is not the "first" count of anything
                seen.setdefault(key, row.get("row", 0))
            result["issues"].extend(issues)
            if not issues:
                lines.append((row, product, location, lot_name, quantity))

        counted_products = {product.id for _row, product, *_rest in lines}
        result["not_counted"] = Product.search_count([
            ("is_storable", "=", True), ("default_code", "!=", False), ("id", "not in", list(counted_products)),
        ])
        if result["issues"]:
            return result

        try:
            with self.env.cr.savepoint():
                Quant = self.env["stock.quant"].with_context(inventory_mode=True, inventory_name=name)
                quants = Quant
                for _row, product, location, lot_name, quantity in lines:
                    lot = self.env["stock.lot"]
                    if lot_name:
                        lot = lot.search([("product_id", "=", product.id), ("name", "=", lot_name)], limit=1) \
                            or lot.create({"product_id": product.id, "name": lot_name})
                    current = Quant.search([("product_id", "=", product.id), ("location_id", "=", location.id),
                                            ("lot_id", "=", lot.id or False)], limit=1)
                    on_hand = sum(current.mapped("quantity"))
                    if float_compare(on_hand, quantity, precision_rounding=product.uom_id.rounding):
                        result["changed"] += 1
                    result["counted"] += 1
                    result["units"] += quantity
                    quants |= Quant.create({
                        "product_id": product.id, "location_id": location.id, "lot_id": lot.id or False,
                        "inventory_quantity": quantity,
                    })
                quants.action_apply_inventory()
                if not apply:
                    raise _Rollback()
                result["applied"] = True
        except _Rollback:
            self.env.invalidate_all()
        except (UserError, ValidationError) as error:
            self.env.invalidate_all()
            result["issues"].append({"row": 0, "sku": None, "column": None, "code": "rejected",
                                     "message": str(error.args[0] if error.args else error)[:300]})
        return result
