{
    "name": "Merx POS Controls",
    "summary": "Manager approval for large discounts, and a record of cash differences at closing",
    "description": """
Story S1904. Odoo 19 Community lets cashiers give any line discount, or none at all. With this add-on
a till can set a discount limit (per cent):

* cashiers enter a discount as one number; above the limit a manager chooses their name and enters
  their PIN at the till, otherwise the discount is not applied;
* managers may give larger discounts themselves; they are logged as their own approval;
* every order line above the limit records who approved it, and Point of Sale > Reporting >
  Discount Approvals lists them, with lines that reached Odoo without an approval flagged.

Story S1907: each closed session keeps its cash difference (counted minus expected). Point of
Sale > Reporting > Cash Differences lists them; those above the till's allowed difference, which a
manager had to close, are shown in red.

Works with Employees login (pos_hr): roles and PINs are Odoo's own.
""",
    "version": "19.0.1.1.1",
    "category": "Sales/Point of Sale",
    "license": "LGPL-3",
    "author": "Merx",
    "depends": ["pos_hr"],
    "data": [
        "views/res_config_settings_views.xml",
        "views/pos_order_line_views.xml",
        "views/pos_session_views.xml",
    ],
    "assets": {
        "point_of_sale._assets_pos": [
            "merx_pos_controls/static/src/**/*",
        ],
    },
    "installable": True,
}
