"""Bind an approved change to its scanned evidence without retaining the upload."""

import hmac
import json
import secrets

from ..rules import RULES

# Plans expire when the local workspace restarts.
_KEY = secrets.token_bytes(32)


def receipt(text, flags, links, item):
    payload = [
        RULES['version'],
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


def approved(text, flags, links, item):
    if not hmac.compare_digest(receipt(text, flags, links, item), item['receipt']):
        raise ValueError('The reference or edit changed. Scan again before exporting.')
    return item['change']
