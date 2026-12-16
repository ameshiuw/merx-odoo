# The shop's till (stories S1901 to S1904)

Odoo 19 Community Point of Sale, configured from `config/piston-plus.toml` (`[pos]` and
`[pos.rights]`) by `tools/configure.py`, plus the add-ons `merx_pos_parts` (part number search) and
`merx_pos_controls` (discount approval). Status on 16 December 2026: everything below except the
hardware was checked on the local Odoo with a test cashier and a test manager.

`merx_pos_controls` also records each session's cash difference at closing (S1907).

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

## S1905: refunds at the till

Standard Odoo, no add-on. A refund is always made against the original order, so the receipt
number, product and price are those of the sale.

1. **Orders** (top bar) > find the sale (receipt number, date or customer) > select it.
2. Tap the line, type the quantity coming back, press **Refund**. Only what was sold and not yet
   refunded can be refunded.
3. **Payment**: choose how the money goes back, normally the way the customer paid.
   - Cash: from the drawer.
   - Card: refund the card on the bank's terminal first, then record *Card* in Odoo.
4. **Validate**. The refund prints as a receipt with negative amounts.

The returned units go straight back into *WH/Stock* (stock is updated at each order, not at closing).
A damaged return is then moved to the *Damaged* location or scrapped from the back office, so it is
not sold again. Cashiers and managers may refund; employees with minimal rights may not. Odoo does
not check how old the sale is: the returns window (scope decision 9) is a store rule until decided
otherwise.

Checked (fit-gap check P2, through the till's own order sync): a sale of 2 refunded by 1 in cash and
another in card; each refund is paid back by the method chosen (Cash, Card), the original line shows
1 refunded, and stock went from 5 to 3 after selling 4 and taking 2 back.

## S1906: when the internet drops

The till keeps working without the internet. Odoo 19 keeps the products, prices and the open session
in the browser, and queues finished orders until the server is reachable again.

**Store procedure**

1. Keep selling. A *Connection Lost* notice appears once; choose *Continue with limited
   functionality*. Sales, cash payments, card payments (if the bank terminal has its own connection)
   and receipts carry on.
2. **Do not close or reload the till tab, and do not close the session** until the connection is
   back. Reloading the till needs the server unless the browser has kept its offline copy (Odoo's
   service worker, in Chrome or Edge); this was not tested. Refunds of orders not on the till and
   searches for products not loaded in the till need the server.
3. Switch to the backup 4G router if the outage lasts (scope readiness item "Store internet").
4. When the connection returns, the queued orders are sent automatically: when the browser notices
   the connection is back, and at the latest with the next sale. Make one sale (or wait a minute)
   before closing the session.
5. If the till computer itself fails, write each sale on the paper fallback sheet (time, items,
   amount, payment method) and enter them in Odoo when the till is back, before closing.

**After an outage (reconciliation):** the manager checks that the number of orders in the session
matches the receipts handed out, closes the session with the normal cash count (S1907), and checks
the Cash Differences list.

Checked on the local till by stopping the Odoo server with the till open: a cash sale of 8,500.00 was
paid, validated and its receipt (000002) printed while the server was down. After the server came
back, the order reached Odoo with the next sale, complete (amount, cashier, session), and the closing
count included it. Not tested: reloading the till while offline, and a real network cut (the browser
stayed "online" because only the server was stopped).

## S1907: closing the session and daily sales

1. **Close Register** (managers, or the Odoo user the session belongs to).
2. Count the cash in the drawer and type the amount. Odoo shows the expected cash (opening cash +
   cash sales - cash refunds +/- cash in/out) and the difference. Card totals are shown to compare
   with the bank terminal's settlement slip.
3. A difference up to the allowed amount (`[pos] max_cash_difference`, 500 LKR for now, **to
   confirm**) can be accepted with a note ("Proceed Anyway"). Above it the till answers "contact your
   manager": only a manager who also has an **Odoo user with Point of Sale manager rights** can
   accept it. An employee with manager rights at the till but no Odoo user cannot, so the shop's
   managers need Odoo user accounts linked to their employee.
4. **Daily Sale** on the closing screen prints the day's sales report: sales by product and
   category, taxes, discounts, payments by method, refunds. The same report for any day or session
   is under Point of Sale > Reporting > Session Report.

Every closed session keeps its cash difference (add-on `merx_pos_controls`); Point of Sale >
Reporting > **Cash Differences** lists the sessions that were not exact, those above the allowed
amount in red. Odoo also posts each difference to the cash difference account.

Checked on the local till: expected cash 10,760 (1,080 opening + both sales, including the one made
offline); counted 10,000 (760 short) as the test manager was refused; counted 10,500 (260 short)
closed with the note and was recorded as -260. A 760-short close by the admin user was recorded and
flagged as above the allowed difference. The daily sales report for a session (fit-gap check P3)
totals 2,360 with Cash 1,180 and Card 1,180.

## Still to do in E19

S1908 in-store sales for best-sellers (with Release 2), S1909 switch-over. S1903 needs the hardware.
