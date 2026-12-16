from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install", "merx")
class TestPosParts(TransactionCase):
    def test_till_loads_the_search_codes(self):
        config = self.env["pos.config"].search([], limit=1) or self.env["pos.config"].create({"name": "Test till"})
        fields = self.env["product.template"]._load_pos_data_fields(config.id)
        self.assertIn("merx_search_codes", fields)

    def test_server_fallback_domain_finds_part_numbers(self):
        product = self.env["product.template"].create(
            {
                "name": "Brake pad set",
                "default_code": "BP-1001",
                "available_in_pos": True,
                "merx_part_number_ids": [(0, 0, {"kind": "OEM", "value": "04465-02220"})],
            }
        )
        # The domain the patched till sends when the product is not loaded in the browser.
        domain = [
            "|",
            ("merx_part_code", "=", "04465 02220"),
            ("name", "ilike", "04465 02220"),
            ("available_in_pos", "=", True),
            ("sale_ok", "=", True),
        ]
        self.assertEqual(self.env["product.template"].search(domain), product)
