# One product spreadsheet for Odoo and the website (story S1705)

In Release 1 there is no sync between Odoo and the website yet (decision D11). One spreadsheet loads
both, and the SKU is the link the Release 2 sync will use. Template:
[`templates/products-template.xlsx`](../templates/products-template.xlsx) (its *Instructions* sheet
repeats the column table below for whoever fills it in).

## Filling it in

- One row per product. Keep the header row; the column order does not matter.
- Blue columns go to both systems, green only to Odoo, yellow only to the website.
- A blank cell on an existing product leaves it unchanged in both systems, so a file with only
  `sku` and `price` is a safe price update.
- Keep the SKU, barcode and part number columns formatted as **Text** (the template already is), so
  Excel does not drop leading zeros.
- Do not add `opening_stock` or `reorder_level`: stock is counted and reordered in Odoo.

| Column | Goes to | Required for new products | Format |
| --- | --- | --- | --- |
| `sku` | Both | yes | 2–40 capital letters, digits and hyphens, starting with a letter or digit. Unique, ignoring hyphens (`AB-12` and `AB12` are the same SKU) |
| `name` | Both | yes | 3–200 characters. Shown on receipts and the website |
| `price` | Both | yes (Odoo: the till sells at it) | Selling price including VAT, dot for decimals, no thousands separators |
| `taxable` | Both | | `yes` or `no`; default `yes` (18% VAT) |
| `barcode` | Both | | Letters and digits, unique |
| `unit` | Both | | `each`, `pair`, `set`, `litre`, `metre` or `kilogram`; default `each` |
| `brand` | Both | | Must already exist on the website (created in the admin). Odoo creates new brands and lists them |
| `mpn` | Both | | Manufacturer part number |
| `oem_numbers`, `aftermarket_numbers`, `interchange_numbers`, `superseded_numbers` | Both | | Numbers separated by `;`. A filled cell replaces that kind's list |
| `odoo_category` | Odoo | | Odoo report category: Engine, Brakes, Suspension, Electrical, Filters or Cooling |
| `cost` | Odoo | | Purchase cost excluding VAT |
| `supplier` | Odoo | | Supplier name exactly as in Odoo (load the supplier list first) |
| `category` | Website | yes | Website category path, for example `Brakes > Brake pads` |
| `description` | Website | | Plain text |
| `compare_at_price` | Website | | Optional "was" price including VAT, higher than `price` |
| `condition` | Website | | `new`, `remanufactured` or `used`; default `new` |
| `sale_step` | Website | | Online quantity step; default 1, for example 0.5 for litres |
| `weight_grams` | Website | | Whole number |
| `attributes` | Website | | `Name=Value` pairs separated by `;` |

## Loading a file

Needs Python 3.11+ with `pip install -r tools/requirements.txt`, and `ODOO_API_KEY` for the Odoo
steps (see the README).

1. **Check the file.** Rejects the whole file if any SKU is missing, repeated or badly formed, and
   lists format problems by row and column. These are the website import's own file rules.

   ```bash
   python tools/product_sheet.py validate products.xlsx
   ```

2. **Check against Odoo** (unknown categories or suppliers, barcodes already used, SKUs that clash
   with Odoo's ignoring hyphens). Saves nothing.

   ```bash
   python tools/product_sheet.py odoo products.xlsx
   ```

3. **Load into Odoo.** All rows or none.

   ```bash
   python tools/product_sheet.py odoo products.xlsx --apply
   ```

   New products are storable, sold at the till, VAT as the `taxable` column says, with the Buy route
   from their category.

4. **Load into the website**: the same file through the admin's product import
   (`POST /api/v1/admin/imports`, type `PRODUCTS`). The website ignores the Odoo columns with one
   warning. Create any brands step 3 listed as new in the website admin first.

5. **Compare.** Lists every SKU that exists in one system only, and every price, VAT or archive
   status that differs.

   ```bash
   tools/export_website_products.sh > website-products.csv
   python tools/compare.py website-products.csv --out differences.csv
   ```

   Go-live needs **zero differences** (exit code 0). Fix each difference at its source and load
   again; loading the same file twice changes nothing.

## Later price changes (January to May)

Prices change in Odoo. To repeat them on the website, export `sku` and `price` from Odoo (Inventory >
Products, export), import that two-column file on the website, and run step 5 again. Keep these
rare; Release 2's sync replaces this.
