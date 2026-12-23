"""Find DOI text while preserving positions in the original citation."""
from dataclasses import dataclass
import re

INVISIBLE = '\u200b\u200c\u200d\ufeff'
HTTPS_PREFIX = 'https://doi.org/'
PREFIX = r'(?:https?://){0,2}(?:dx\.)?doi\.org/|(?:https?://)?\bdoi:\s*'
TOKEN = re.compile(
    rf'(?P<prefix>{PREFIX})?(?P<doi>\b10\.\d{{4,9}}/[^\s<>]+)', re.I)
RESOLVER = re.compile(rf'(?:{PREFIX})[^\s<>]*', re.I)


@dataclass(frozen=True)
class DoiText:
    identifier: str | None
    start: int
    end: int
    identifier_start: int
    prefix: str
    malformed: bool


def find_doi(text):
    positions = [i for i, char in enumerate(text) if char not in INVISIBLE]
    normalized = ''.join(text[i] for i in positions)
    match = TOKEN.search(normalized)
    if match and match['doi'].rstrip('.,').split('/', 1)[1]:
        identifier = match['doi'].rstrip('.,')
        start = positions[match.start()]
        end = positions[match.start('doi') + len(identifier) - 1] + 1
        while end < len(text) and text[end] in INVISIBLE:
            end += 1
        # Zero-width characters are copy/paste artefacts, not a malformed DOI.
        # Matching on the cleaned view gives us the canonical identifier while
        # retaining the original offsets for Word markup.
        return DoiText(identifier, start, end, positions[match.start('doi')],
                       match['prefix'] or '', False)
    resolver = RESOLVER.search(normalized)
    if resolver:
        start, end = positions[resolver.start()], positions[resolver.end() - 1] + 1
        return DoiText(None, start, end, start, '', True)
    return None
