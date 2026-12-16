from odoo import api, fields, models

from .codes import normalize, upper_trim


class ProductTemplate(models.Model):
    _inherit = "product.template"

    merx_brand_id = fields.Many2one("merx.product.brand", string="Brand", index=True)
    merx_mpn = fields.Char(
        "Manufacturer Part Number",
        trim=True,
        help="The brand's own part number, as printed on the box.",
    )
    merx_mpn_normalized = fields.Char(compute="_compute_merx_mpn_normalized", store=True, index=True)
    merx_part_number_ids = fields.One2many(
        "merx.product.part.number", "product_tmpl_id", string="Alternative Part Numbers", copy=True
    )
    merx_search_codes = fields.Char(
        compute="_compute_merx_search_codes",
        store=True,
        help="MPN and alternative part numbers in normalized form, separated by spaces (for searches).",
    )
    merx_part_code = fields.Char(
        "Part Code",
        compute="_compute_merx_part_code",
        search="_search_merx_part_code",
        help="Search only: matches the MPN or any alternative part number, ignoring spaces and hyphens.",
    )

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

    @api.depends("merx_mpn")
    def _compute_merx_mpn_normalized(self):
        for template in self:
            template.merx_mpn_normalized = normalize(template.merx_mpn)

    @api.depends("merx_mpn", "merx_part_number_ids.value")
    def _compute_merx_search_codes(self):
        for template in self:
            codes = [normalize(template.merx_mpn)] + [normalize(n.value) for n in template.merx_part_number_ids]
            template.merx_search_codes = " ".join(dict.fromkeys(c for c in codes if c)) or False

    def _compute_merx_part_code(self):
        self.merx_part_code = False

    def _search_merx_part_code(self, operator, value):
        if operator not in ("=", "ilike") or not isinstance(value, str):
            return NotImplemented
        return self._merx_code_domain(value) or [(0, "=", 1)]

    @api.model
    def _merx_code_domain(self, text):
        """Templates whose MPN or alternative part number equals ``text`` once normalized."""
        code = normalize(text)
        if not code:
            return []
        return [
            "|",
            ("merx_mpn_normalized", "=", code),
            ("merx_part_number_ids.value_normalized", "=", code),
        ]
