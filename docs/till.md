# The shop's till (stories S1901 to S1904)

Odoo 19 Community Point of Sale, configured from `config/piston-plus.toml` (`[pos]` and
`[pos.rights]`) by `tools/configure.py`, plus the add-ons `merx_pos_parts` (part number search) and
`merx_pos_controls` (discount approval). Status on 16 December 2026: everything below except the
hardware was checked on the local Odoo with a test cashier and a test manager.

## S1901: till, payment methods, receipts, taxes

| Setting | Value | Where |
| --- | --- | --- |
| Till | *Shop Counter*, warehouse PP | `[pos] name` |
| Payment methods | Cash, Card | `[pos] payment_methods` |
| Card | The bank's standalone card terminal: the cashier takes the card on the terminal, then records *Card* in Odoo. Odoo 19 Community has no driver for Sri Lankan bank terminals, so the two are not connected | |
| Customer Account (pay later) | Removed: trade accounts on credit are out of scope | |
| Prices | Including 18% VAT, on screen and receipt | `[pos] tax_display = "total"` |
| Receipt header and footer | Shop name, VAT registration number, returns text | `[pos] receipt_header`, `receipt_footer` |

Checked: a sale of 8,500.00 shows VAT 1,296.61 included; after a 15% discount 7,225.00 with VAT
1,102.12; the receipt prints the header, *Served by* the cashier, the discount and the footer.

**To confirm with the client:** address, phone and VAT registration number for the header, and the
footer text once the returns policy is decided (scope decision 9). The receipt also shows Odoo's
"Need an invoice?" QR code; keep it or turn it off in Point of Sale settings.

## S1902: cashier logins and rights

Employees log in at the till with a PIN (Odoo's *Log in with Employees*, module `pos_hr`).

| Role | Odoo setting | Can |
| --- | --- | --- |
| Manager | *Advanced rights* (`[pos.rights] managers`), plus every Odoo user with the PoS Manager role | Everything: any discount, price changes, refunds, close the session, open the back office |
| Cashier | *Basic rights* (`[pos.rights] cashiers`) | Sell, refund, discounts up to the limit, open the session, cash in/out |

- Price changes are managers only (`price_changes_by_managers_only`), so a cashier cannot bypass the
  discount limit by lowering the price.
- Only a manager (or the Odoo user the session belongs to) sees *Close Register*. Checked: the test
  cashier's menu has no *Close Register* and no *Backend*.
- Any listed employee can open the register with the opening cash count. Cashiers can record *Cash
  In/Out*; **decide** whether that should be managers only (it would need a small change).

**Setting up staff:** create each person in the Employees app with a 4-6 digit PIN (Employee >
HR Settings > PIN Code), then list their names under `[pos.rights]` and run `configure.py`. While a
list is empty, Odoo's default applies: every employee may log in as a cashier. Managers must have a
PIN, otherwise they cannot approve discounts at the till.

## S1903: scanners, receipt printer, cash drawer, labels

Not tested yet: needs the shop's hardware (scope readiness item, due week 9). Recommended set-up,
none of which needs Odoo Enterprise or an IoT box:

| Device | Set-up |
| --- | --- |
| USB barcode scanner | Works as a keyboard: scanning in the till adds the product. Set the scanner to send Enter after each code |
| Receipt printer | An Epson printer with ePOS on the shop network (for example TM-m30). Give it a fixed IP address, set `[pos] epson_printer_ip`, and `auto_print_receipt = true` |
| Cash drawer | Plugged into the receipt printer; it opens when a cash payment is printed |
| Barcode labels | Inventory > Products > select > *Print Labels*: Dymo or A4 sheets (2x7, 4x7, 4x12, with or without price) |

**Products without a manufacturer barcode** (readiness item "Barcodes", client decision): a
suggestion is to use the SKU without hyphens as an internal barcode (Code 128). It is unique,
because SKUs are unique ignoring hyphens, and it passes the website's barcode rule. Not done until the
client decides.

## S1904: discounts above a limit need a manager

Add-on `merx_pos_controls`. Limit: `[pos.rights] discount_limit` (10% for now, **to confirm**:
scope decision 8), also editable in Point of Sale > Settings > Line Discounts.

1. A cashier presses % and types the whole discount in a popup (not digit by digit).
2. Up to the limit it applies at once. Above it, a list of managers appears; the manager picks their
   name and types their PIN. A wrong PIN, or closing the popup, leaves the line without the discount.
3. A manager logged in as cashier gives larger discounts directly; they are logged as their own
   approval.
4. Point of Sale > Reporting > **Discount Approvals** lists every line above the limit with date,
   order, cashier, product, discount and the approving manager. A line that reached Odoo without an
   approver (for example from an old till version) is shown in red.

Checked on the local till: 15% as the test cashier asked for a manager; a wrong PIN left the price at
8,500.00; the right PIN applied it (7,225.00); after payment Odoo listed the line with cashier *Test
Cashier* and approver *Test Manager*.

Limits: the check runs in the till, as all of Odoo's till rights do. It covers line discounts, not
Odoo's separate *Global Discount* button (`pos_discount`), which stays off.

## Still to do in E19

S1905 refunds, S1906 offline working, S1907 closing and daily reports, S1908 in-store sales for
best-sellers, S1909 switch-over. S1903 needs the hardware above.
