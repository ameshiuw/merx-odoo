from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install", "merx")
class TestProductImport(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Import = cls.env["merx.product.import"]
        cls.tax = cls.env["account.tax"].create({"name": "VAT 18% test", "amount": 18, "type_tax_use": "sale"})
        cls.env.company.account_sale_tax_id = cls.tax
        cls.brakes = cls.env["product.category"].create({"name": "Brakes test"})
        cls.supplier = cls.env["res.partner"].create({"name": "Lanka Auto Supplies", "is_company": True})
        cls.existing = cls.env["product.template"].create(
            {
                "name": "Oil filter",
                "default_code": "OF-100",
                "list_price": 1500,
                "is_storable": True,
                "taxes_id": [(6, 0, cls.tax.ids)],
                "merx_part_number_ids": [(0, 0, {"kind": "OEM", "value": "90915-YZZE1"})],
            }
        )

    def row(self, number=2, **values):
        return {"row": number, **values}

    def product(self, sku):
        return self.env["product.product"].with_context(active_test=False).search([("default_code", "=", sku)])

    # Dry run and apply ---------------------------------------------------------------------------

    def test_dry_run_reports_and_saves_nothing(self):
        result = self.Import.import_rows([self.row(sku="BP-1", name="Brake pads", price=8500)])
        self.assertEqual(result["created"], ["BP-1"])
        self.assertFalse(result["applied"])
        self.assertFalse(self.product("BP-1"))

    def test_apply_creates_a_complete_product(self):
        result = self.Import.import_rows(
            [
                self.row(
                    sku="bp-1", name="Front brake pads", price=8500, barcode="4006633001", taxable=True,
                    unit="set", brand="Bosch", mpn="0 986 494 123", odoo_category="Brakes test",
                    cost=6000, supplier="lanka auto supplies",
                    part_numbers={"OEM": ["04465-02220", "04465 02220"], "SUPERSEDED": ["04465-0D030"]},
                )
            ],
            apply=True,
        )
        self.assertEqual(result["issues"], [])
        self.assertTrue(result["applied"])
        self.assertEqual(result["new_brands"], ["Bosch"])
        product = self.product("BP-1").product_tmpl_id
        self.assertEqual(product.list_price, 8500)
        self.assertEqual(product.barcode, "4006633001")
        self.assertEqual(product.taxes_id, self.tax)
        self.assertEqual(product.uom_id, self.env.ref("merx_product_import.uom_set"))
        self.assertEqual(product.categ_id, self.brakes)
        self.assertEqual(product.standard_price, 6000)
        self.assertEqual(product.seller_ids.partner_id, self.supplier)
        self.assertTrue(product.is_storable)
        if "available_in_pos" in product._fields:  # Point of Sale installed
            self.assertTrue(product.available_in_pos)
        # The same number written twice is kept once.
        self.assertEqual(sorted(product.merx_part_number_ids.mapped("value")), ["04465-02220", "04465-0D030"])

    def test_blank_cells_leave_values_unchanged(self):
        result = self.Import.import_rows([self.row(sku="OF-100", price=1650)], apply=True)
        self.assertEqual(result["updated"], ["OF-100"])
        self.assertEqual(self.existing.list_price, 1650)
        self.assertEqual(self.existing.name, "Oil filter")
        self.assertEqual(self.existing.taxes_id, self.tax)
        self.assertEqual(self.existing.merx_part_number_ids.value, "90915-YZZE1")

    def test_same_values_are_unchanged(self):
        result = self.Import.import_rows(
            [self.row(sku="OF-100", name="Oil filter", price=1500, part_numbers={"OEM": ["90915 YZZE1"]})], apply=True
        )
        self.assertEqual(result["unchanged"], ["OF-100"])

    def test_part_number_column_replaces_only_its_kind(self):
        self.existing.write({"merx_part_number_ids": [(0, 0, {"kind": "AFTERMARKET", "value": "W 712/75"})]})
        self.Import.import_rows([self.row(sku="OF-100", part_numbers={"OEM": ["90915-10001"]})], apply=True)
        numbers = {(n.kind, n.value) for n in self.existing.merx_part_number_ids}
        self.assertEqual(numbers, {("OEM", "90915-10001"), ("AFTERMARKET", "W 712/75")})

    def test_not_taxable_removes_the_tax(self):
        self.Import.import_rows([self.row(sku="OF-100", taxable=False)], apply=True)
        self.assertFalse(self.existing.taxes_id)

    # Errors ---------------------------------------------------------------------------------------

    def test_one_bad_row_saves_nothing(self):
        result = self.Import.import_rows(
            [
                self.row(2, sku="BP-2", name="Brake pads", price=8500),
                self.row(3, sku="BP-3", name="Discs", price=9000, odoo_category="Nope"),
            ],
            apply=True,
        )
        self.assertFalse(result["applied"])
        self.assertEqual([(i["row"], i["column"], i["code"]) for i in result["issues"]],
                         [(3, "odoo_category", "unknown-category")])
        self.assertFalse(self.product("BP-2"))

    def test_new_product_needs_name_and_price(self):
        result = self.Import.import_rows([self.row(sku="BP-4")])
        self.assertEqual({i["column"] for i in result["issues"]}, {"name", "price"})

    def test_unknown_supplier_and_unit_are_errors(self):
        result = self.Import.import_rows([self.row(sku="OF-100", supplier="Nobody Ltd", unit="gallon")])
        self.assertEqual({i["code"] for i in result["issues"]}, {"unknown-supplier", "invalid-value"})

    def test_sku_differing_only_by_hyphens_is_a_conflict(self):
        result = self.Import.import_rows([self.row(sku="OF100", name="Oil filter copy", price=10)])
        self.assertEqual(result["issues"][0]["code"], "sku-conflict")

    def test_barcode_used_by_another_product_is_rejected(self):
        self.existing.barcode = "111222333"
        result = self.Import.import_rows([self.row(sku="BP-5", name="Pads", price=1, barcode="111222333")])
        self.assertEqual(result["issues"][0]["code"], "rejected")

    def test_brand_created_by_a_failed_row_is_not_reused_dead(self):
        result = self.Import.import_rows(
            [
                self.row(2, sku="BP-6", name="Pads", price=1, brand="Akebono", odoo_category="Nope"),
                self.row(3, sku="BP-7", name="Pads", price=1, brand="Akebono"),
            ]
        )
        self.assertEqual([i["row"] for i in result["issues"]], [2])
        self.assertEqual(result["created"], ["BP-7"])
