{
    "name": "Merx Product Parts",
    "summary": "Brand, manufacturer part number and alternative part numbers on products, "
    "with the SKU rule shared with the Merx website",
    "description": """
Extra product fields agreed in the Odoo 19 fit-gap (backlog story S1704, decision D11):

* Brand (a managed list) and manufacturer part number (MPN).
* Alternative part numbers: OEM, aftermarket, interchange and superseded numbers.
* Every code is also stored in normalized form (upper case, without spaces, "-", "." and "/"),
  so 04465-02220, 04465 02220 and 0446502220 find the same product, exactly as on the website.
* Internal reference (SKU) follows the website rule ^[A-Z0-9][A-Z0-9-]{1,39}$ and is unique,
  because the SKU links each Odoo product to its website product.
* Product search in the back office finds products by MPN and alternative part numbers.
""",
    "version": "19.0.1.0.0",
    "category": "Inventory/Inventory",
    "license": "LGPL-3",
    "author": "Merx",
    "depends": ["product", "stock"],
    "data": [
        "security/ir.model.access.csv",
        "views/product_brand_views.xml",
        "views/product_template_views.xml",
    ],
    "installable": True,
    "application": False,
}
