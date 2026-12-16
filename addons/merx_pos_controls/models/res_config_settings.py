from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    pos_merx_discount_limit = fields.Float(related="pos_config_id.merx_discount_limit", readonly=False)
