-- Website products for tools/compare.py: one row per SKU, archived products included.
-- Read-only; run as a login that may select from catalog.product (merx_app locally).
\copy (select sku, price, taxable, status from catalog.product order by sku) to stdout with (format csv, header)
