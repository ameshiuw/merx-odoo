from psycopg2 import IntegrityError

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger

from ..models.codes import normalize


@tagged("post_install", "-at_install", "merx")
class TestCodes(TransactionCase):
    def test_normalize_matches_the_website(self):
        self.assertEqual(normalize("04465-02220"), "0446502220")
        self.assertEqual(normalize(" 04465 02220 "), "0446502220")
        self.assertEqual(normalize("bp.12/34"), "BP1234")
        self.assertFalse(normalize(" - "))
        self.assertFalse(normalize(False))


@tagged("post_install", "-at_install", "merx")
class TestProductParts(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.denso = cls.env["merx.product.brand"].create({"name": "Denso"})
        cls.plug = cls.env["product.template"].create(
            {
                "name": "Spark plug K20TT",
                "default_code": "SP-K20TT",
                "merx_brand_id": cls.denso.id,
                "merx_mpn": "K20-TT",
                "merx_part_number_ids": [
                    (0, 0, {"kind": "OEM", "value": "90919-01164", "brand_name": "Toyota"}),
                    (0, 0, {"kind": "SUPERSEDED", "value": "90919 01191"}),
                ],
            }
        )

    # SKU ---------------------------------------------------------------------------------------

    def test_sku_is_stored_upper_case_and_trimmed(self):
        product = self.env["product.template"].create({"name": "Oil filter", "default_code": " of-90915 "})
        self.assertEqual(product.default_code, "OF-90915")

    def test_invalid_sku_is_refused(self):
        for bad in ("-AB", "A", "AB_12", "AB 12", "X" * 41):
            with self.subTest(sku=bad), self.assertRaises(ValidationError):
                self.env["product.template"].create({"name": "Bad", "default_code": bad})

    def test_duplicate_sku_is_refused_even_when_archived(self):
        self.plug.action_archive()
        with self.assertRaises(ValidationError):
            self.env["product.template"].create({"name": "Copy", "default_code": "sp-k20tt"})

    def test_sku_differing_only_by_hyphens_is_refused(self):
        with self.assertRaises(ValidationError):
            self.env["product.template"].create({"name": "Copy", "default_code": "SPK20TT"})

    def test_product_without_sku_is_allowed(self):
        product = self.env["product.template"].create({"name": "Gift wrap"})
        self.assertFalse(product.default_code)

    # Part numbers ------------------------------------------------------------------------------

    def test_codes_are_normalized(self):
        self.assertEqual(self.plug.merx_mpn_normalized, "K20TT")
        self.assertEqual(
            sorted(self.plug.merx_part_number_ids.mapped("value_normalized")),
            ["9091901164", "9091901191"],
        )

    def test_same_number_twice_on_one_product_is_refused(self):
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError), self.cr.savepoint():
            self.plug.write({"merx_part_number_ids": [(0, 0, {"kind": "OEM", "value": "9091901164"})]})

    def test_same_number_on_two_products_is_allowed(self):
        other = self.env["product.template"].create(
            {
                "name": "Spark plug (other brand)",
                "default_code": "SP-OTHER",
                "merx_part_number_ids": [(0, 0, {"kind": "INTERCHANGE", "value": "90919-01164"})],
            }
        )
        self.assertTrue(other.merx_part_number_ids)

    # Search ------------------------------------------------------------------------------------

    def test_part_code_search_finds_mpn_and_alternative_numbers(self):
        Template = self.env["product.template"]
        for text in ("K20TT", "k20 tt", "90919-01164", "9091901191"):
            with self.subTest(text=text):
                self.assertEqual(Template.search([("merx_part_code", "=", text)]), self.plug)
        self.assertFalse(Template.search([("merx_part_code", "=", "12345")]))

    def test_name_search_finds_alternative_numbers(self):
        for model in ("product.template", "product.product"):
            with self.subTest(model=model):
                found = self.env[model].name_search("90919 01164")
                self.assertIn(self.plug.name, [name for _id, name in found][0])

    def test_search_codes_hold_every_normalized_code_once(self):
        self.assertEqual(self.plug.merx_search_codes, "K20TT 9091901164 9091901191")
        self.plug.merx_part_number_ids[0].value = "90919-01164-A"
        self.assertEqual(self.plug.merx_search_codes, "K20TT 9091901164A 9091901191")

    def test_brand_product_count(self):
        self.assertEqual(self.denso.product_count, 1)
