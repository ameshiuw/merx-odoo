from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged("post_install", "-at_install", "merx")
class TestPosControls(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.env["pos.config"].create({"name": "Test till", "merx_discount_limit": 10})

    def test_limit_is_a_percentage(self):
        with mute_logger("odoo.sql_db"), self.assertRaises(Exception), self.cr.savepoint():
            self.config.merx_discount_limit = 120

    def test_till_loads_the_approver_field(self):
        fields = self.env["pos.order.line"]._load_pos_data_fields(self.config)
        self.assertIn("merx_discount_approver_id", fields)

    def test_settings_edit_the_limit(self):
        settings = self.env["res.config.settings"].create({"pos_config_id": self.config.id})
        self.assertEqual(settings.pos_merx_discount_limit, 10)

    def test_approval_log_lists_discounts_above_the_limit(self):
        action = self.env.ref("merx_pos_controls.pos_order_line_action_merx_discount")
        self.assertEqual(action.res_model, "pos.order.line")
        self.assertIn("merx_discount_over_limit", action.domain)
