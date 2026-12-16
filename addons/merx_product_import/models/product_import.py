"""Applies rows of the shared product spreadsheet to Odoo (story S1705).

The client script (tools/product_sheet.py) reads the file, checks the whole-file SKU rules and the
cell formats exactly like the website's import, and sends typed rows. This model checks what only
Odoo can know (categories, suppliers, barcodes already used) and writes the products.

Rules shared with the website's PRODUCTS import:
- the SKU matches the product: a new SKU creates it, a known SKU updates it;
- a value that is None (blank cell, or no such column) leaves the field unchanged: an import never
  clears a field;
- a part number column replaces that kind's list for the product;
- all rows or none: a dry run, or a file with any error, saves nothing.
"""

from psycopg2 import IntegrityError

from odoo import api, models
from odoo.exceptions import UserError, ValidationError

from odoo.addons.merx_product_parts.models.codes import normalize, upper_trim

UNITS = {
    "each": "uom.product_uom_unit",
    "pair": "merx_product_import.uom_pair",
    "set": "merx_product_import.uom_set",
    "litre": "uom.product_uom_litre",
    "metre": "uom.product_uom_meter",
    "kilogram": "uom.product_uom_kgm",
}
PART_KINDS = ("OEM", "AFTERMARKET", "INTERCHANGE", "SUPERSEDED")


class _Rollback(Exception):
    """Raised to undo a dry run or a file with errors."""


class ProductImport(models.AbstractModel):
    _name = "merx.product.import"
    _description = "Product spreadsheet import"

    @api.model
    def import_rows(self, rows, apply=False):
        """Checks, and with ``apply`` saves, spreadsheet rows.

        :param list rows: dicts with ``row`` (spreadsheet row number) and the typed columns
            ``sku``, ``name``, ``barcode``, ``price``, ``taxable``, ``unit``, ``brand``, ``mpn``,
            ``odoo_category``, ``cost``, ``supplier`` and ``part_numbers`` (kind -> list). ``None``
            or a missing key leaves the field unchanged.
        :param bool apply: save when every row is valid; otherwise always roll back.
        :returns: dict with ``applied``, ``created``, ``updated``, ``unchanged`` (SKU lists),
            ``new_brands`` and ``issues`` (dicts with row, column, code, message).
        """
        self.env["product.template"].check_access("create")
        result = {"applied": False, "created": [], "updated": [], "unchanged": [], "new_brands": [], "issues": []}
        context = _ImportContext(self.env)
        try:
            with self.env.cr.savepoint():
                for row in rows:
                    issues = []
                    try:
                        with self.env.cr.savepoint():
                            outcome = self._import_row(row, context, issues)
                            if issues:
                                raise _Rollback()
                    except _Rollback:
                        outcome = None
                    except (ValidationError, UserError) as error:
                        issues.append(_issue(row, None, "rejected", str(error.args[0] if error.args else error)))
                        outcome = None
                    except IntegrityError as error:
                        issues.append(_issue(row, None, "rejected", error.pgerror or str(error)))
                        outcome = None
                    result["issues"].extend(issues)
                    if outcome:
                        result[outcome].append(row["sku"])
                result["new_brands"] = sorted(context.new_brands)
                if result["issues"] or not apply:
                    raise _Rollback()
                result["applied"] = True
        except _Rollback:
            self.env.invalidate_all()
        return result

    # ---------------------------------------------------------------------------------------------

    def _import_row(self, row, context, issues):
        Product = self.env["product.product"].with_context(active_test=False)
        sku = upper_trim(row["sku"])
        product = Product.search([("default_code", "=", sku)], limit=1)
        template = product.product_tmpl_id
        if not product:
            similar = context.find_sku_ignoring_hyphens(sku)
            if similar:
                issues.append(_issue(row, "sku", "sku-conflict",
                                     f"Odoo already has {similar}, the same SKU apart from hyphens."))
                return None

        values = {}
        name = row.get("name")
        if name is not None:
            if not 3 <= len(name) <= 200:
                issues.append(_issue(row, "name", "invalid-value", "A name has 3-200 characters."))
            values["name"] = name
        elif not product:
            issues.append(_issue(row, "name", "required", "A new product needs a name."))

        price = row.get("price")
        if price is not None:
            if price < 0:
                issues.append(_issue(row, "price", "invalid-value", "The price cannot be negative."))
            values["list_price"] = price
        elif not product:
            issues.append(_issue(row, "price", "required", "A new product needs a price: the till sells at it."))

        barcode = upper_trim(row.get("barcode"))
        if barcode:
            values["barcode"] = barcode

        if row.get("taxable") is not None:
            values["taxes_id"] = [(6, 0, context.sale_tax.ids if row["taxable"] else [])]

        unit = row.get("unit")
        if unit is not None:
            uom = context.unit(unit)
            if not uom:
                issues.append(_issue(row, "unit", "invalid-value", "Units are each, pair, set, litre, metre or kilogram."))
            else:
                values["uom_id"] = uom.id

        if row.get("odoo_category") is not None:
            category = context.category(row["odoo_category"])
            if not category:
                issues.append(_issue(row, "odoo_category", "unknown-category",
                                     "No Odoo product category has this name. Check the spelling or ask for it to be added."))
            else:
                values["categ_id"] = category.id

        if row.get("brand") is not None:
            values["merx_brand_id"] = context.brand(row["brand"]).id
        if row.get("mpn") is not None:
            values["merx_mpn"] = row["mpn"]
        if row.get("cost") is not None:
            values["standard_price"] = row["cost"]

        supplier = None
        if row.get("supplier") is not None:
            supplier = context.supplier(row["supplier"])
            if not supplier:
                issues.append(_issue(row, "supplier", "unknown-supplier",
                                     "No supplier has this name. Add the supplier in Odoo first."))

        if issues:
            return None

        part_commands = self._part_number_commands(template, row.get("part_numbers") or {})

        if not product:
            extra = {"available_in_pos": True} if "available_in_pos" in self.env["product.template"]._fields else {}
            template = self.env["product.template"].create({
                **extra,
                "default_code": sku,
                "type": "consu",
                "is_storable": True,
                "sale_ok": True,
                "purchase_ok": True,
                "taxes_id": [(6, 0, context.sale_tax.ids)],
                **values,
                "merx_part_number_ids": part_commands,
            })
            outcome = "created"
        else:
            changed = {key: value for key, value in values.items() if not _same(template[key], value)}
            if part_commands:
                changed["merx_part_number_ids"] = part_commands
            if changed:
                template.write(changed)
            outcome = "updated" if changed else "unchanged"

        if supplier and not template.seller_ids.filtered(lambda s: s.partner_id == supplier):
            template.write({"seller_ids": [(0, 0, {"partner_id": supplier.id, "price": row.get("cost") or 0})]})
            outcome = "updated" if outcome == "unchanged" else outcome
        return outcome

    def _part_number_commands(self, template, part_numbers):
        """Commands that replace each given kind's numbers, or [] when nothing changes."""
        commands = []
        for kind in PART_KINDS:
            wanted = part_numbers.get(kind)
            if wanted is None:
                continue
            current = template.merx_part_number_ids.filtered(lambda n, k=kind: n.kind == k) if template else []
            wanted_keys = list(dict.fromkeys(normalize(v) for v in wanted if normalize(v)))
            if [normalize(n.value) for n in current] == wanted_keys:
                continue
            commands += [(2, n.id) for n in current]
            seen = set()
            for sequence, value in enumerate(wanted, start=1):
                key = normalize(value)
                if key and key not in seen:
                    seen.add(key)
                    commands.append((0, 0, {"kind": kind, "value": value, "sequence": sequence}))
        return commands


class _ImportContext:
    """Lookups cached for one import."""

    def __init__(self, env):
        self.env = env
        self.sale_tax = env.company.account_sale_tax_id
        self._categories = {}
        self._suppliers = {}
        self._brands = {}
        self.new_brands = set()

    def unit(self, name):
        xml_id = UNITS.get(name.lower())
        return self.env.ref(xml_id, raise_if_not_found=False) if xml_id else None

    def category(self, name):
        if name not in self._categories:
            Category = self.env["product.category"]
            found = Category.search([("complete_name", "=ilike", name)], limit=2)
            if not found:
                found = Category.search([("name", "=ilike", name)], limit=2)
            self._categories[name] = found if len(found) == 1 else None
        return self._categories[name]

    def supplier(self, name):
        if name not in self._suppliers:
            found = self.env["res.partner"].search([("name", "=ilike", name), ("parent_id", "=", False)], limit=2)
            self._suppliers[name] = found if len(found) == 1 else None
        return self._suppliers[name]

    def brand(self, name):
        key = name.strip().lower()
        if key not in self._brands or not self._brands[key].exists():  # a rolled-back row may have made it
            Brand = self.env["merx.product.brand"].with_context(active_test=False)
            brand = Brand.search([("name", "=ilike", name.strip())], limit=1)
            if not brand:
                brand = Brand.create({"name": name.strip()})
                self.new_brands.add(brand.name)
            self._brands[key] = brand
        return self._brands[key]

    def find_sku_ignoring_hyphens(self, sku):
        self.env.cr.execute(
            "SELECT default_code FROM product_product WHERE replace(default_code, '-', '') = %s LIMIT 1",
            [sku.replace("-", "")],
        )
        found = self.env.cr.fetchone()
        return found and found[0]


def _issue(row, column, code, message):
    return {"row": row.get("row", 0), "sku": row.get("sku"), "column": column, "code": code, "message": message[:300]}


def _same(current, wanted):
    if hasattr(current, "_name"):  # a recordset: many2one id, or many2many [(6, 0, ids)]
        wanted_ids = wanted[0][2] if isinstance(wanted, list) else [wanted]
        return sorted(current.ids) == sorted(wanted_ids)
    if isinstance(current, float) and isinstance(wanted, (int, float)):
        return abs(current - wanted) < 0.005
    return (current or None) == (wanted or None)
