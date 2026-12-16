# merx-odoo

Odoo 19 Community set-up for **Merx** businesses that run Odoo as their stock master (decision D11):
custom add-ons, the configuration of each business, and the fit-gap checks. The Merx website reaches
Odoo only through its external API; nothing here is used by merx-api at run time.

| Path | What it is | Story |
| --- | --- | --- |
| `addons/merx_product_parts` | Brand, manufacturer part number (MPN) and alternative part numbers on products; the website's SKU rule on the internal reference; back-office search by part number | S1704 |
| `addons/merx_pos_parts` | The till finds products by MPN and alternative part numbers (fit-gap check 9) | S1704 |
| `addons/merx_pos_controls` | Line discounts above a limit need a manager's PIN at the till; approvals are logged | S1904 |
| `docs/till.md` | The till: payment methods, receipts, staff rights, hardware, discount approval | S1901-S1904 |
| `addons/merx_product_import` | Loads the shared product spreadsheet into Odoo in one transaction; adds the Pair and Set units | S1705 |
| `tools/product_sheet.py`, `templates/products-template.xlsx` | Checks the shared spreadsheet with the website's rules, loads it into Odoo, writes the template | S1705 |
| `tools/compare.py`, `tools/export_website_products.sh` | Lists every SKU, price, VAT or archive status that differs between Odoo and the website | S1705 |
| `docs/product-spreadsheet.md` | How to fill in and load the shared spreadsheet | S1705 |
| `tools/stock_count.py` | Loads a stock count spreadsheet (the opening stocktake, later recounts) into Odoo, all rows or none; random spot checks | S1909 |
| `tools/golive_check.py` | Is this Odoo ready to open the shop? PASS, WARN or FAIL per item | S1909 |
| `docs/cutover.md` | Switching the shop to Odoo: timeline, training, test day, stock count, fallback | S1909 |
| `config/piston-plus.toml` | Piston Plus: company, VAT, warehouse, bins, damaged-goods location, categories, purchasing and the till | S1702, S1703 |
| `tools/configure.py` | Applies a configuration file through the JSON-2 API. Safe to run again | S1702, S1703 |
| `tools/fitgap.py` | Checks the Odoo behaviours D11 and the scope rely on | S1701 |
| `docs/fit-gap.md` | Fit-gap results, gaps and decisions | S1701 |
| `tools/odoo_client.py` | Minimal JSON-2 client (standard library only) | |

## Run locally

Needs Docker, Python 3.11+ (`pip install -r tools/requirements.txt`) and
[merx-infra](../merx-infra) cloned next to this repository. Its Odoo
container mounts `addons/` from here.

```bash
cd ../merx-infra && make env && make odoo-up    # Odoo 19 on http://localhost:8069
cd ../merx-odoo
export ODOO_API_KEY=$(tools/create_api_key.sh)  # admin key for the local database, valid 90 days
python tools/configure.py config/piston-plus.toml
python tools/fitgap.py                           # optional: writes fit-gap-results.json
```

Odoo loads Python code when it starts. After changing an add-on, restart the container
(`docker compose --profile odoo restart odoo` in merx-infra), then run `configure.py` again: it
upgrades every `merx_*` add-on.

## Tests

The add-ons' tests run in a throwaway database inside the Odoo image:

```bash
cd ../merx-infra
docker compose --profile odoo run --rm --no-deps odoo odoo -d merx_test --db-filter='^merx_test$' \
  -i merx_product_parts,merx_pos_parts,merx_product_import,merx_pos_controls \
  --test-tags /merx_product_parts,/merx_pos_parts,/merx_product_import,/merx_pos_controls \
  --stop-after-init --http-port=8071
```

The tools' own tests need no Odoo: `python -m unittest discover -s tools/tests`.

The till's browser code (`merx_pos_parts`, `merx_pos_controls`) was checked by hand on the till
screen (see `docs/fit-gap.md` check 9 and `docs/till.md`); POS tour tests need a browser in the test
image and are not automated yet.

## Rules for add-ons

- Never change Odoo's own code: every change is an add-on that inherits (scope section 3).
- Odoo 19 Community only. No Enterprise module may be a dependency.
- Codes are compared in normalized form (upper case, without spaces, `-`, `.` and `/`), exactly as
  merx-api's `CatalogCodes`, so the till and the website find the same products.
- The SKU (`default_code`) follows `^[A-Z0-9][A-Z0-9-]{1,39}$` and is unique: it links each Odoo
  product to its website product.
- Business data (names, rates, bins) belongs in `config/<business>.toml`, not in add-ons.
