#!/usr/bin/env bash
# Prints a new API key for the admin user of the local Odoo container, valid for 90 days.
# Run from anywhere; expects merx-infra next to this repository and `make odoo-up` done.
#
#   export ODOO_API_KEY=$(tools/create_api_key.sh)
#
# For local development only. Real environments use a dedicated integration user (story S1801).
set -euo pipefail
INFRA="${MERX_INFRA_DIR:-$(cd "$(dirname "$0")/../../merx-infra" && pwd)}"
DB="${ODOO_DB:-odoo}"

cd "$INFRA"
# The image's entrypoint passes the database settings only to the server, so pass them here too.
docker compose --profile odoo exec -T -e DB="$DB" odoo sh -c \
  'odoo shell -d "$DB" --db_host="$HOST" --db_user="$USER" --db_password="$PASSWORD" --no-http --log-level=warn' \
  <<'PY' | tail -n 1
import datetime
admin = env.ref("base.user_admin")
expires = datetime.datetime.now() + datetime.timedelta(days=90)
key = env["res.users.apikeys"].with_user(admin).sudo()._generate(None, "merx-tools", expires)
env.cr.commit()
print(key)
PY
