"""Minimal client for Odoo 19's JSON-2 external API (standard library only).

Every call is ``POST /json/2/<model>/<method>`` with a bearer API key. Arguments are named:
``ids`` for the records a method runs on, then the method's own parameters. JSON-2 runs each
call in its own transaction, so callers keep every write idempotent (decision D11, check 2).

Connection settings come from the environment:

    ODOO_URL       default http://localhost:8069
    ODOO_DB        default odoo
    ODOO_API_KEY   required; create one with tools/create_api_key.sh
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


class OdooError(RuntimeError):
    """An error returned by Odoo, with its exception name and message."""

    def __init__(self, status: int, name: str, message: str):
        super().__init__(f"{name}: {message} (HTTP {status})")
        self.status = status
        self.name = name
        self.message = message


class Odoo:
    def __init__(self, url: str | None = None, db: str | None = None, api_key: str | None = None,
                 timeout: float = 30.0):
        self.url = (url or os.environ.get("ODOO_URL", "http://localhost:8069")).rstrip("/")
        self.db = db or os.environ.get("ODOO_DB", "odoo")
        self.api_key = api_key or os.environ.get("ODOO_API_KEY")
        if not self.api_key:
            raise SystemExit("ODOO_API_KEY is not set. Create one with tools/create_api_key.sh")
        self.timeout = timeout

    def call(self, model: str, method: str, **kwargs):
        body = json.dumps(kwargs).encode()
        request = urllib.request.Request(
            f"{self.url}/json/2/{model}/{method}",
            data=body,
            method="POST",
            headers={
                "Authorization": f"bearer {self.api_key}",
                "X-Odoo-Database": self.db,
                "Content-Type": "application/json; charset=utf-8",
                "User-Agent": "merx-odoo-tools",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            raw = error.read()
            try:
                detail = json.loads(raw)
                raise OdooError(error.code, detail.get("name", "error"), detail.get("message", "")) from None
            except ValueError:
                raise OdooError(error.code, "HTTPError", raw[:300].decode(errors="replace")) from None

    # Convenience wrappers -------------------------------------------------------------------

    def search_read(self, model: str, domain: list, fields: list[str], **kwargs) -> list[dict]:
        return self.call(model, "search_read", domain=domain, fields=fields, **kwargs)

    def search(self, model: str, domain: list, **kwargs) -> list[int]:
        return self.call(model, "search", domain=domain, **kwargs)

    def create(self, model: str, values: dict) -> int:
        return self.call(model, "create", vals_list=[values])[0]

    def write(self, model: str, ids: list[int], values: dict) -> bool:
        return self.call(model, "write", ids=ids, vals=values)

    def ref(self, xml_id: str) -> int | None:
        """Database id of an external identifier such as ``stock.warehouse0``, or None."""
        module, name = xml_id.split(".", 1)
        rows = self.search_read("ir.model.data", [("module", "=", module), ("name", "=", name)], ["res_id"])
        return rows[0]["res_id"] if rows else None

    def ensure(self, model: str, domain: list, values: dict) -> tuple[int, bool]:
        """The first record matching ``domain``, updated with ``values``, or a new one.

        Returns ``(id, created)``. Safe to run again: a second run finds the record and only
        rewrites fields whose value differs.
        """
        found = self.search_read(model, domain, list(values), limit=1, context={"active_test": False})
        if not found:
            return self.create(model, values), True
        record = found[0]
        changed = {k: v for k, v in values.items() if not _same(record.get(k), v)}
        if changed:
            self.write(model, [record["id"]], changed)
        return record["id"], False


def _same(current, wanted) -> bool:
    # Many2one fields read as [id, name]; x2many fields read as a list of ids.
    if isinstance(current, list) and current and not isinstance(wanted, list):
        return current[0] == wanted
    if isinstance(wanted, list) and wanted and isinstance(wanted[0], (list, tuple)):
        return False  # x2many commands: always apply
    if current is False and wanted in (None, "", 0):
        return True
    return current == wanted
