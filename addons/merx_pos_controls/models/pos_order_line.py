from odoo import api, fields, models


class PosOrderLine(models.Model):
    _inherit = "pos.order.line"

    merx_discount_approver_id = fields.Many2one(
        "hr.employee", string="Discount Approved By", index="btree_not_null", readonly=True
    )
    merx_discount_over_limit = fields.Boolean(
        "Above Discount Limit",
        compute="_compute_merx_discount_over_limit",
        store=True,
        help="The discount was above the till's limit when the line was recorded.",
    )
    merx_discount_cashier_id = fields.Many2one(related="order_id.employee_id", string="Cashier")

    # Depends on the discount only: changing the till's limit later does not rewrite history.
    @api.depends("discount")
    def _compute_merx_discount_over_limit(self):
        for line in self:
            limit = line.order_id.config_id.merx_discount_limit
            line.merx_discount_over_limit = bool(limit) and line.discount > limit

    @api.model
    def _load_pos_data_fields(self, config):
        return [*super()._load_pos_data_fields(config), "merx_discount_approver_id"]
