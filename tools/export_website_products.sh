#!/usr/bin/env bash
# Writes the website's products as CSV (sku, price, taxable, status) to stdout, for tools/compare.py.
#
#   tools/export_website_products.sh > website-products.csv
#
# By default it reads the local merx-infra database as the runtime role merx_app, in a read-only
# transaction. Against another server, set MERX_DB_URL to a read-only login, for example
#   MERX_DB_URL='postgresql://readonly@db.internal:5432/merx_storefront?sslmode=verify-full'
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

if [[ -n "${MERX_DB_URL:-}" ]]; then
  PGOPTIONS='-c default_transaction_read_only=on' psql "$MERX_DB_URL" -X -q -v ON_ERROR_STOP=1 -f "$HERE/website_products.sql"
  exit
fi

INFRA="${MERX_INFRA_DIR:-$HERE/../../merx-infra}"
cd "$INFRA"
docker compose exec -T postgres sh -c \
  'PGPASSWORD="$APP_DB_RUNTIME_PASSWORD" PGOPTIONS="-c default_transaction_read_only=on" psql -X -q -v ON_ERROR_STOP=1 -h 127.0.0.1 -U "$APP_DB_RUNTIME_USER" -d "$APP_DB_NAME" -f -' \
  < "$HERE/website_products.sql"
