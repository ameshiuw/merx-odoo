from odoo import _, api, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain

from .codes import SKU_PATTERN, upper_trim


_CODE_OPERATORS = ("=", "ilike", "=ilike", "like", "=like")


class ProductProduct(models.Model):
    _inherit = "product.product"

    # Supports the SKU check below, which compares SKUs ignoring hyphens.
    _merx_sku_key_index = models.Index("((replace(default_code, '-', '')))")

    @api.model
    def _search_display_name(self, operator, value):
        # Used by every many2one product field and by the product template's name search.
        domain = super()._search_display_name(operator, value)
        if operator in _CODE_OPERATORS and isinstance(value, str):
            code_domain = self.env["product.template"]._merx_code_domain(value)
            if code_domain:
                domain = Domain.OR([domain, [("product_tmpl_id", "any", code_domain)]])
        return domain

    @api.model
    def name_search(self, name="", domain=None, operator="ilike", limit=100):
        # product.product's own name search tries SKU, barcode and name only; add part numbers.
        result = super().name_search(name, domain, operator, limit)
        if not name or operator not in _CODE_OPERATORS or (limit and len(result) >= limit):
            return result
        code_domain = self.env["product.template"]._merx_code_domain(name)
        if not code_domain:
            return result
        found = {product_id for product_id, _name in result}
        extra = self.search_fetch(
            Domain(domain or Domain.TRUE)
            & Domain("id", "not in", list(found))
            & Domain("product_tmpl_id", "any", code_domain),
            ["display_name"],
            limit=limit and limit - len(result),
        )
        return result + [(product.id, product.display_name) for product in extra.sudo()]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if "default_code" in vals:
                vals["default_code"] = upper_trim(vals["default_code"])
        return super().create(vals_list)

    def write(self, vals):
        if "default_code" in vals:
            vals = dict(vals, default_code=upper_trim(vals["default_code"]))
        return super().write(vals)

    @api.constrains("default_code")
    def _check_merx_sku(self):
        """The SKU links each Odoo product to its website product (D11), so it must follow the
        website's rule and be unique, archived products included."""
        for product in self.filtered("default_code"):
            if not SKU_PATTERN.match(product.default_code):
                raise ValidationError(
                    _(
                        "Internal reference %(sku)s is not a valid SKU: use 2 to 40 capital letters, "
                        "digits and hyphens, starting with a letter or digit.",
                        sku=product.default_code,
                    )
                )
        codes = [code for code in self.mapped("default_code") if code]
        if not codes:
            return
        # Like the website, "AB-12" and "AB12" are the same SKU at the counter.
        keys = [code.replace("-", "") for code in codes]
        if len(keys) != len(set(keys)):
            raise ValidationError(_("The same internal reference is used twice."))
        self.flush_model(["default_code"])
        self.env.cr.execute(
            "SELECT default_code FROM product_product"
            " WHERE replace(default_code, '-', '') = ANY(%s) AND NOT (id = ANY(%s)) LIMIT 1",
            [keys, self.ids],
        )
        duplicate = self.env.cr.fetchone()
        if duplicate:
            raise ValidationError(
                _(
                    "Internal reference %(sku)s is already used, or differs from one in use only by hyphens.",
                    sku=duplicate[0],
                )
            )
