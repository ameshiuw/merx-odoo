"""Code normalization shared with the Merx website (merx-api ``CatalogCodes``).

Both systems must agree on these rules, otherwise a part number found at the counter would not be
found online, or a product would not link to its website copy by SKU.
"""

import re

SKU_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,39}$")
_SEPARATORS = re.compile(r"[\s\-./]+")


def normalize(code):
    """Upper case with spaces, ``-``, ``.`` and ``/`` removed; ``False`` for blank input."""
    if not code:
        return False
    normalized = _SEPARATORS.sub("", code).upper()
    return normalized or False


def upper_trim(value):
    """Trimmed and upper case; ``False`` for blank input."""
    if not value or not value.strip():
        return False
    return value.strip().upper()
