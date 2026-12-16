from odoo import api, fields, models

from .codes import normalize


class ProductPartNumber(models.Model):
    """An alternative part number of a product, matching the website's ``ProductIdentifier``."""

    _name = "merx.product.part.number"
    _description = "Alternative Part Number"
    _order = "product_tmpl_id, sequence, id"
    _rec_name = "value"

    product_tmpl_id = fields.Many2one(
        "product.template", string="Product", required=True, ondelete="cascade", index=True
    )
    sequence = fields.Integer(default=10)
    kind = fields.Selection(
        [
            ("OEM", "OEM"),
            ("AFTERMARKET", "Aftermarket"),
            ("INTERCHANGE", "Interchange"),
            ("SUPERSEDED", "Superseded"),
        ],
        required=True,
        default="OEM",
        help="OEM: the vehicle manufacturer's number. Aftermarket: another brand's number for the same "
        "part. Interchange: a number this part can replace. Superseded: an old number this part replaced.",
    )
    value = fields.Char("Part Number", required=True, trim=True)
    value_normalized = fields.Char(compute="_compute_value_normalized", store=True, index=True)
    brand_name = fields.Char(
        trim=True, help="Whose number this is, for example Toyota for an OEM number."
    )

    _value_unique = models.Constraint(
        "UNIQUE(product_tmpl_id, kind, value_normalized)",
        "This part number is already listed for the product.",
    )

    @api.depends("value")
    def _compute_value_normalized(self):
        for number in self:
            number.value_normalized = normalize(number.value)
