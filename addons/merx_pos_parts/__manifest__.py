{
    "name": "Merx POS Part Number Search",
    "summary": "Find products at the till by manufacturer and alternative part numbers",
    "description": """
The Odoo 19 till searches products by name, internal reference and barcode only (fit-gap check 9).
This add-on also finds them by MPN and alternative part numbers (OEM, aftermarket, interchange,
superseded) from Merx Product Parts, typed with or without spaces and hyphens:

* products loaded in the till are matched in the browser;
* products beyond the till's loading limit are found by the server search the till falls back to.
""",
    "version": "19.0.1.0.0",
    "category": "Sales/Point of Sale",
    "license": "LGPL-3",
    "author": "Merx",
    "depends": ["point_of_sale", "merx_product_parts"],
    "assets": {
        "point_of_sale._assets_pos": [
            "merx_pos_parts/static/src/**/*",
        ],
    },
    "installable": True,
    "auto_install": True,
}
