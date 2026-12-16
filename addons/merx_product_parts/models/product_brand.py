from odoo import fields, models


class ProductBrand(models.Model):
    """A brand or manufacturer of parts, such as Denso or Bosch."""

    _name = "merx.product.brand"
    _description = "Product Brand"
    _order = "name"

    name = fields.Char(required=True, trim=True)
    active = fields.Boolean(default=True)
    product_count = fields.Integer(compute="_compute_product_count")

    _name_unique = models.Constraint("UNIQUE(name)", "A brand with this name already exists.")

    def _compute_product_count(self):
        counts = dict(
            self.env["product.template"]._read_group(
                [("merx_brand_id", "in", self.ids)], ["merx_brand_id"], ["__count"]
            )
        )
        for brand in self:
            brand.product_count = counts.get(brand, 0)
