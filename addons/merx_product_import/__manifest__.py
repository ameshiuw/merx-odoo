{
    "name": "Merx Product Import",
    "summary": "Load the shared product spreadsheet and stock counts into Odoo, all rows or none",
    "description": """
Release 1 loads one product spreadsheet into both Odoo and the Merx website (story S1705, decision
D11). tools/product_sheet.py in the merx-odoo repository reads and checks the file, then calls
merx.product.import.import_rows over the JSON-2 API. That call runs in one transaction: a dry run
or a file with any error saves nothing.

merx.stock.count.import_counts loads a stock count the same way (tools/stock_count.py, story S1909):
each counted quantity becomes an inventory adjustment for that product, bin and lot.

Also adds the units the website sells in that Odoo does not have: Pair and Set.
""",
    "version": "19.0.1.1.0",
    "category": "Inventory/Inventory",
    "license": "LGPL-3",
    "author": "Merx",
    "depends": ["merx_product_parts", "purchase_stock", "account"],
    "data": ["data/uom_data.xml"],
    "installable": True,
    "application": False,
}
