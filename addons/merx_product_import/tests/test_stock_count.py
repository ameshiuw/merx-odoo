from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install", "merx")
class TestStockCount(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Count = cls.env["merx.stock.count"]
        cls.warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.env.company.id)], limit=1)
        cls.stock = cls.warehouse.lot_stock_id
        cls.shelf = cls.env["stock.location"].create({"name": "Shelf T", "location_id": cls.stock.id, "usage": "internal"})
        cls.pads = cls.env["product.product"].create({"name": "Pads", "default_code": "PAD-1", "is_storable": True})
        cls.oil = cls.env["product.product"].create({
            "name": "Oil", "default_code": "OIL-1", "is_storable": True, "uom_id": cls.env.ref("uom.product_uom_litre").id,
        })
        cls.lotted = cls.env["product.product"].create({
            "name": "Battery", "default_code": "BAT-1", "is_storable": True, "tracking": "lot",
        })
        cls.service = cls.env["product.product"].create({"name": "Fitting", "default_code": "FIT-1", "type": "service"})

    def qty(self, product, location=None):
        return sum(self.env["stock.quant"].search([
            ("product_id", "=", product.id), ("location_id", "child_of", (location or self.stock).id)
        ]).mapped("quantity"))

    def test_dry_run_saves_nothing(self):
        result = self.Count.import_counts([{"row": 2, "sku": "pad-1", "quantity": 5}])
        self.assertEqual((result["counted"], result["changed"], result["applied"]), (1, 1, False))
        self.assertEqual(self.qty(self.pads), 0)

    def test_apply_sets_counted_quantities_in_bins_and_lots(self):
        result = self.Count.import_counts([
            {"row": 2, "sku": "PAD-1", "quantity": 4},
            {"row": 3, "sku": "PAD-1", "quantity": 2, "bin": "shelf t"},
            {"row": 4, "sku": "OIL-1", "quantity": 7.5},
            {"row": 5, "sku": "BAT-1", "quantity": 3, "lot": "L2027-01"},
        ], apply=True, name="Opening stock")
        self.assertEqual(result["issues"], [])
        self.assertTrue(result["applied"])
        self.assertEqual(result["units"], 16.5)
        self.assertEqual(self.qty(self.pads), 6)
        self.assertEqual(self.qty(self.pads, self.shelf), 2)
        self.assertEqual(self.qty(self.oil), 7.5)
        quant = self.env["stock.quant"].search([("product_id", "=", self.lotted.id), ("location_id", "=", self.stock.id)])
        self.assertEqual((quant.lot_id.name, quant.quantity), ("L2027-01", 3))
        move = self.env["stock.move"].search([("product_id", "=", self.pads.id)], limit=1)
        self.assertIn("Opening stock", move.reference or move.name or "")

    def test_a_recount_replaces_the_quantity(self):
        self.Count.import_counts([{"row": 2, "sku": "PAD-1", "quantity": 10}], apply=True)
        result = self.Count.import_counts([{"row": 2, "sku": "PAD-1", "quantity": 0}], apply=True)
        self.assertEqual(result["changed"], 1)
        self.assertEqual(self.qty(self.pads), 0)

    def test_one_bad_row_saves_nothing(self):
        result = self.Count.import_counts([
            {"row": 2, "sku": "PAD-1", "quantity": 4},
            {"row": 3, "sku": "NOPE-1", "quantity": 1},
            {"row": 4, "sku": "FIT-1", "quantity": 1},
            {"row": 5, "sku": "BAT-1", "quantity": 1},
            {"row": 6, "sku": "OIL-1", "quantity": -1},
            {"row": 7, "sku": "PAD-1", "quantity": 1, "bin": "Nowhere"},
            {"row": 8, "sku": "OIL-1", "quantity": 7.555},
            {"row": 9, "sku": "PAD-1", "quantity": 4},
        ], apply=True)
        self.assertFalse(result["applied"])
        self.assertEqual(
            [(i["row"], i["code"]) for i in result["issues"]],
            [(3, "unknown-sku"), (4, "not-stocked"), (5, "required"), (6, "invalid-value"),
             (7, "unknown-bin"), (8, "invalid-value"), (9, "duplicate-count")],
        )
        self.assertEqual(self.qty(self.pads), 0)

    def test_products_not_in_the_file_are_reported(self):
        result = self.Count.import_counts([{"row": 2, "sku": "PAD-1", "quantity": 1}])
        self.assertGreaterEqual(result["not_counted"], 2)  # OIL-1 and BAT-1 at least
