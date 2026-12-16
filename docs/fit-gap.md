# Odoo 19 Community fit-gap (story S1701)

**Status:** first run 16 December 2026. Odoo `19.0-20261215` Community, Docker image `odoo:19.0`,
configured with `config/piston-plus.toml`. Latest run `FG261216151449` of `tools/fitgap.py`: 17 checks,
16 pass or are recorded as facts, 1 gap (D6).

This tests the ten behaviours decision D11 relies on (*Piston Plus – Stock ownership and website
database design (D11)*, section "Checks for the Odoo 19 Community fit-gap"), then the inventory and
purchasing requirements of the scope document (section 4.1). No Enterprise module is installed or
assumed.

## D11 checks

| # | Check | Result | How it was tested | Decision |
| --- | --- | --- | --- | --- |
| 1 | The adapter uses the JSON-2 API (`/json/2/<model>/<method>`, bearer API key) | Pass | Every call of `configure.py` and `fitgap.py` uses JSON-2 | Use JSON-2 (`tools/odoo_client.py` is a working reference) |
| 2 | JSON-2 cannot group several calls into one transaction | Confirmed | Odoo source (`rpc/controllers/json2.py`): one call, one transaction | Already handled in D11: every write idempotent |
| 3 | External API on self-hosted Community | Pass | API key of a local user; no Enterprise module present | None needed |
| 4 | `stock.quant.write_date` changes on every stock change | Pass | Receipt, reservation, delivery and a count to 0 each changed it. A quant counted to 0 is **kept** (removed later by Odoo's clean-up job) | Poll changed quants every 2 minutes; keep the nightly full comparison for quants that disappear |
| 5 | `sale.order.client_order_ref` can be searched | Pass | Created an order with a website reference and found it by that reference | No custom field needed |
| 6 | A confirmed online sale order reserves stock the POS then cannot sell | **Gap** | One unit, reserved by a confirmed sale order. The till sold it anyway: on hand 0, the online delivery went back to *Waiting* | See [gap 1](#gaps-and-decisions) |
| 7 | POS sells below zero, or sales orders cover counter pre-orders | Fact | The till sold 2 units with no stock; on hand became −2 | Both options work; the client picks (see [gap 2](#gaps-and-decisions)) |
| 8 | POS and stock handle litres, metres and kilograms with decimals | Pass | 4 L less a 0.5 L counter sale leaves 3.5 L; unit rounding 0.01 | No packs needed |
| 9 | POS product search finds alternative part numbers | **Gap, closed** | Odoo source: the till searches name, internal reference and barcode only | Built `merx_pos_parts`. Checked on the till screen (16 Dec, after a fix: the first version worked when called directly but not from the screen): `04465 02220` finds the products with that OEM number |
| 10 | Prices including VAT give the same totals in POS and on the website | Pass | Sale orders at 1180, 999, 33 and 1250.50 keep the shelf price as total: 1000.00 + 180.00, 846.61 + 152.39, 27.97 + 5.03, 1059.75 + 190.75. Rounding: `round_globally` | Website rule: VAT = price − round(price ÷ 1.18, 2), per order. Record in the website spec before checkout is built |

## Scope requirements: inventory and purchasing

| Requirement (scope 4.1) | Result | Evidence |
| --- | --- | --- |
| Receipts against a purchase order, supplier price and lead time | Pass (I1) | PO confirmed at the supplier's price 700, expected date today + 3 days from the supplier lead time, received into a lot |
| Lots (needed to age stock by receipt date, Phase 5) | Pass (I1) | Received quantity sits in the named lot |
| Returns to supplier | Pass (I2) | Returned 2 of 10; on hand and the PO's received quantity both drop to 8 |
| Bins and transfers | Pass (I3) | Moved stock into *Shelf A*; it still counts in *WH/Stock* |
| Damaged stock | Pass (I3) | The *Damaged* location sits outside *WH/Stock*, so damaged units are not sellable at the till or online |
| Stock counts and adjustments | Pass (I4) | Count 10 → 9 applied |
| Scrap | Pass (I4) | Scrap of 2 validated. Odoo 19 has no separate Scrap location: scrap orders post to *Inventory adjustment* and are listed under Inventory > Operations > Scrap |
| Reordering rules | Pass (I5) | Rule min 3 / max 10 with 1 on hand creates an RFQ for 9 from the product's supplier |
| Customer returns | Pass (I6) | Online order delivered and returned; stock back, delivered quantity 0 |
| Purchase orders, supplier price lists | Pass (I1, I5) | Supplier prices on the product are used by both the PO and the reorder RFQ |
| POS sale and session close | Pass (P1) | Paid order, session closed with its journal entry, stock reduced |
| Prices including 18% VAT | Pass (D10) | Default sale tax *18%* from the Sri Lanka localization, marked *Tax Included* |

## Not tested yet

These are in E19 (POS rollout) and need the till in front of a cashier, or the shop's hardware.
Each still has to pass before Release 1.

| Requirement | Where it is tested | Note |
| --- | --- | --- |
| Barcode scanning, receipt printer and cash drawer with the shop's hardware | S1903 | Needs the hardware (readiness item due week 9); set-up in [till.md](till.md#s1903-scanners-receipt-printer-cash-drawer-labels) |

Tested since (see [till.md](till.md)): employee PIN logins and rights (S1902), receipts and taxes
(S1901), discounts above a limit with manager approval and a log (S1904, add-on
`merx_pos_controls`: Community has no threshold approval), refunds (S1905, check P2), selling
while the server is unreachable (S1906), and closing with a cash count, recorded differences and
the daily sales report (S1907, check P3).

## Gaps and decisions

1. **The till can sell a unit reserved for an online order (check 6).** Odoo 19 Community has no
   setting that makes the till respect reservations. The paid online order is then short in Odoo.
   D11 already plans for this: the safety buffer (default 1 unit) keeps the last unit off the
   website, and an order Odoo cannot fill becomes an `ORDER_REJECTED` sync issue handled under
   D10 (refund or wait). **Proposed decision:** keep the buffer and D10 handling for Release 2; if
   the first month shows rejected orders, add a till warning when a scanned unit is reserved for an
   online order (a small `merx_pos_parts`-style add-on). Confirm with the client at Gate 2.
2. **Counter pre-orders (check 7).** The till already sells below zero, so a pre-order can be a sale
   with negative stock that the next receipt covers. The alternative is a quotation (sale order) the
   till settles later. **Client decision**, with the store contact, before S1909.
3. **Part number search at the till (check 9).** Closed by `merx_pos_parts`. Products loaded in the
   till (Odoo loads up to 5,000) are matched in the browser; others are found by the till's server
   search, which the add-on extends with an exact part number match.
4. **Stock sync reads (check 4).** Zero quants are kept until Odoo's clean-up job removes them, so
   the 2-minute poll sees most changes to zero, but the nightly full comparison stays necessary.
5. **VAT rounding (check 10).** The website must split VAT the same way as Odoo:
   VAT = price − round(price ÷ 1.18, 2), totals rounded per order (`round_globally`).

## Re-running

```bash
cd ../merx-infra && make odoo-up
cd ../merx-odoo
export ODOO_API_KEY=$(tools/create_api_key.sh)
python tools/configure.py config/piston-plus.toml
python tools/fitgap.py
```

Each run adds its own products, partners and orders (prefixed with the run id) to the database it
runs on. Use a development database only.
