from odoo import fields, models


class PosConfig(models.Model):
    _inherit = "pos.config"

    merx_discount_limit = fields.Float(
        "Discount Limit (%)",
        default=0.0,
        help="Line discounts above this percentage need a manager's PIN at the till. 0 means no limit.",
    )

    _merx_discount_limit_range = models.Constraint(
        "CHECK (merx_discount_limit >= 0 AND merx_discount_limit <= 100)",
        "The discount limit is a percentage between 0 and 100.",
    )
