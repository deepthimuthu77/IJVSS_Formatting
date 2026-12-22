"""Bind an approved change to its scanned evidence without retaining the upload."""

import hmac
import json
import secrets

from ..rules import RULES

# Plans expire when the local workspace restarts.
_KEY = secrets.token_bytes(32)


def document_key(raw):
    return hmac.digest(_KEY, raw, 'sha256')


def paragraph_key(key, index):
    return hmac.digest(key, str(index).encode('ascii'), 'sha256').hex()


def receipt(text, flags, links, item, source=None):
    payload = [
        RULES['version'],
        source,
        text,
        flags,
        links or [],
        item['rule'],
        item['start'],
        item['end'],
        item['change'],
    ]
    data = json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
    return hmac.digest(_KEY, data, 'sha256').hex()


def approved(text, flags, links, item, source=None):
    token = item.get('receipt')
    if (not isinstance(token, str) or len(token) != 64 or not token.isascii()
            or not hmac.compare_digest(receipt(text, flags, links, item, source), token)):
        raise ValueError('The reference or edit changed. Scan again before exporting.')
    return item['change']
