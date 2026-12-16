from odoo import fields, models


class PosSession(models.Model):
    _inherit = "pos.session"

    # Odoo computes the cash difference only while a session is open; keep it, so past variances
    # can be listed and checked (story S1907).
    merx_cash_difference = fields.Monetary(
        "Cash Difference", readonly=True, copy=False,
        help="Counted cash minus expected cash when the session was closed.",
    )
    merx_cash_difference_over_limit = fields.Boolean(
        "Above Allowed Difference", readonly=True, copy=False,
        help="The difference was larger than the till's allowed difference, so a manager had to close it.",
    )

    def _validate_session(self, balancing_account=False, amount_to_balance=0, bank_payment_method_diffs=None):
        for session in self.filtered(lambda s: s.state != "closed"):
            difference = session.cash_register_difference
            config = session.config_id
            session.write({
                "merx_cash_difference": difference,
                "merx_cash_difference_over_limit": bool(
                    config.set_maximum_difference
                    and session.currency_id.compare_amounts(abs(difference), config.amount_authorized_diff) > 0
                ),
            })
        return super()._validate_session(balancing_account, amount_to_balance, bank_payment_method_diffs)
