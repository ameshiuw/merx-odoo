# Switching the shop to Odoo (story S1909)

**Target:** the shop opens on Odoo on **Wednesday 20 January 2027** (decision D11). The scope
document's Phase 2 plan says 3 January; the backlog and D11 say 20 January. This plan uses 20
January: **confirm the date with the client.** All dates below move with it.

| Acceptance criterion (S1909) | Where |
| --- | --- |
| All cashiers trained before 18 January | [T-10 to T-3](#t-10-to-t-3-training-and-dress-rehearsal) |
| Test sales, refunds and session closing on 19 January | [T-1](#t-1-tuesday-19-january-test-day-and-stock-count) |
| Opening stocktake loaded into Odoo and spot-checked before the shop opens | [T-1 evening and T-0 morning](#t-0-wednesday-20-january-opening) |

## People

| Role | Who | Decides |
| --- | --- | --- |
| Product owner | Mr. Dharmasiri | Go / no-go on 19 January, and falling back |
| Delivery lead | Ameshi | Odoo set-up, data loads, the go-live check |
| Store manager | TO CONFIRM | Training, the stock count, the first sessions |
| Cashiers | TO CONFIRM (staff list) | |

## What must exist first (blocking items)

Each of these is also a readiness item in the scope document. The go-live check
(`tools/golive_check.py`) fails while most of them are missing.

| Item | Needed by | Status 16 Dec 2026 |
| --- | --- | --- |
| Production Odoo server and backups (hosting decision) | 4 Jan | Not started |
| Client answers for every *TO CONFIRM* in `config/piston-plus.toml`: VAT registration and number, receipt text, bins, categories, discount limit, cash difference limit, staff list | 6 Jan | Open |
| Product spreadsheet (S1705) filled in by the client | 6 Jan | Not started |
| Supplier list | 6 Jan | Not started |
| Till hardware: scanner, Epson receipt printer, cash drawer, bank card terminal (S1903) | 11 Jan | Not started |
| Store internet and the backup 4G router | 11 Jan | Not started |
| Staff available for training | 11 Jan | Not started |

## Timeline

### T-14 to T-11 (6-9 January): production set-up

1. Install Odoo 19 Community on the production server, as in merx-infra, with its own database
   and daily backups. Turn off the database manager page.
2. Create the production API key for the set-up tools (an administrator, 90 days).
3. `python tools/configure.py config/piston-plus.toml`, twice: the second run must change
   nothing.
4. Load suppliers (Odoo's standard import: Contacts > Import).
5. Load products: `tools/product_sheet.py validate`, then `tools/product_sheet.py odoo --apply`
   (see [product-spreadsheet.md](product-spreadsheet.md)). Load the same file on the website.
6. Compare: `tools/export_website_products.sh` then `tools/compare.py`: zero differences.
7. Staff: create each employee with a PIN; give each manager an **Odoo user with Point of Sale
   manager rights** linked to their employee (only they can accept a cash difference above the
   limit); list names under `[pos.rights]` and run `configure.py` again.
8. Hardware: set `epson_printer_ip` and `auto_print_receipt = true`, run `configure.py`, then follow
   [till.md S1903](till.md#s1903-scanners-receipt-printer-cash-drawer-labels): scan, print, open the
   drawer, print shelf labels.

### T-10 to T-3 (10-17 January): training and dress rehearsal

Training on the production till with a few real products; every training sale is refunded, so
stock and cash net to zero. Sessions: cashiers (1.5 h), managers (1.5 h), inventory staff (1 h).

| Everyone | Cashiers | Managers | Inventory staff |
| --- | --- | --- | --- |
| PIN login, lock the till | Sale by scan, by SKU, by part number | Discount approval with PIN | Receipts against a PO |
| Connection lost: keep selling ([till.md S1906](till.md#s1906-when-the-internet-drops)) | Cash and card payment, receipt | Open and close the session, cash count | Moving stock to Damaged, scrap |
| | Refund against the receipt | Daily sales report, Cash Differences, Discount Approvals | Stock count file and spot check |

Record who attended: every cashier must be trained by **Monday 18 January**.

### T-1 (Tuesday 19 January): test day and stock count

**Morning: test sales on the production till** (shop still trading on the old system).

1. Open a session with the drawer's real float.
2. Each cashier: one cash sale, one card sale (card on the bank terminal), one sale with a
   discount above the limit approved by a manager, one refund of an earlier sale.
3. Close the session as a manager: count the cash, print the daily sales report, check it against
   the receipts. Refund the test sales first, so stock goes back and the cash equals the float.
4. Check Point of Sale > Reporting: the session, Discount Approvals and Cash Differences show what
   was done.

**Go / no-go at 14:00** (product owner): go only if the test day passed, the hardware works, and
`tools/golive_check.py` shows nothing failing except "Opening stock".

**Evening: the opening stock count** (after the old system's last sale).

1. Stop selling on the old system; keep its last report.
2. Count every sellable product per bin into the count spreadsheet
   (`tools/stock_count.py template count.xlsx`). Damaged goods go to the *Damaged* location
   separately, not into this count.
3. Check, then load:

   ```bash
   python tools/stock_count.py odoo count.xlsx
   python tools/stock_count.py odoo count.xlsx --apply --name "Opening stock 2027-01-19"
   ```

   All rows or none: fix any row it lists and load again. Loading the same file twice changes
   nothing.

### T-0 (Wednesday 20 January): opening

1. **Spot check before opening:** `python tools/stock_count.py spot-check 30 --out spot.csv`;
   recount those 30 on the shelf. Any difference: recount that product and reload its row.
2. Run the go-live check; it must end with **0 FAIL**:

   ```bash
   tools/export_website_products.sh > website-products.csv
   python tools/golive_check.py config/piston-plus.toml --website website-products.csv
   ```

3. Open the first session with the float. The shop is on Odoo.
4. The delivery lead stays in the shop until the first session is closed.

### T+1 to T+28: hypercare

Every day for the first two weeks, then weekly until the end of the 4-week hypercare (scope 6):

- The session was closed, its cash difference is in Cash Differences and explained.
- Discount Approvals: every line has a manager.
- Stock: spot check 10 products; no negative stock (`golive_check.py` "No negative stock").
- Problems go to one list with the delivery lead; anything that stops sales is fixed the same day.

## Falling back

| Problem | Before 20 Jan | On or after 20 Jan |
| --- | --- | --- |
| Odoo server down | Move the date | Keep selling offline ([till.md S1906](till.md#s1906-when-the-internet-drops)); if the till itself is lost, use the paper sales sheet and enter it later |
| Till hardware fails | Move the date or open with browser printing and a manual drawer | Browser printing; manual cash drawer key |
| Stock count wrong in many places | Recount those bins on the 20th before opening | Recount and reload the affected rows; a recount replaces the quantity |
| Odoo unusable for a whole day | Stay on the old system | Product owner decides: paper sheet for the day, or back to the old system until fixed. Every sale made outside Odoo is entered afterwards so stock stays right |

The old system stays installed and readable until the end of hypercare.

## Not covered here

The online shop's switch to Odoo stock (Release 2, stories S1801 to S1809). Until then the website
runs with `merx.erp.master: ODOO` and the sync off, showing "call or WhatsApp to confirm
availability" (D11).
