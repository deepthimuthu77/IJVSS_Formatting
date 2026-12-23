"""Recognise complete printed IJVSS layouts independently of metadata.

Coordinates always refer to the input string. A partial parse never consumes
unrecognised text to make a complete template.
"""

import re

from ..formatting.check import JOURNALS, YEAR, journal_span
from .doi import find_doi
from .general_parser import PUBLISHER, parse_authors

RANGE = r'\d{1,7}[-\u2013]\d{1,7}'
VOLUME = (
    r',\s*(?P<numbers>(?:vol(?:ume)?\.?\s*)?(?P<volume>\d{1,7})'
    r'(?:\s*\(\s*(?P<issue>\d{1,6})\s*\)|\s*,?\s*(?:no\.?|issue)\s*(?P<label>\d{1,6}))?)'
)
BOOK_NUMBERS = re.compile(VOLUME + '$', re.I)
REVERSED = re.compile(
    r',\s*(?P<locator>(?:pp?\.\s*)?(?P<pages>'
    + RANGE
    + r'))(?=,\s*vol(?:ume)?\.?\s*\d)'
    + VOLUME
    + '$',
    re.I,
)
NUMBERS = re.compile(
    VOLUME + r'(?:\s*[,;:]\s*|(?<=\))\s+(?=' + RANGE + r'$))'
    r'(?P<locator>(?P<article>art(?:icle)?\.?\s*no\.?\s*)?'
    r'(?:pp?\.\s*)?(?P<pages>' + RANGE + r'|\d{1,12}))$',
    re.I,
)
THESIS = re.compile(
    r'[,.;]\s*(?P<degree>(?:(?:Ph\.?\s*D\.?|M\.?\s*Sc\.?|Masters?)\s+)?'
    r'(?:thesis|dissertation))\s*,\s*(?P<institution>[^,]+)(?:,\s*(?P<place>.+))?$',
    re.I,
)
EVENT = re.compile(
    r'[,.;]\s*(?P<conference>(?:Proc\.|Proceedings(?: of(?: the)?)?|'
    r'(?:\d+(?:th|st|nd|rd)\s+)?Int\.\s+Conf\.)\s+[^,]+),\s*'
    r'(?P<place>[^,]+(?:,\s*[^,]+){1,2})$',
    re.I,
)
ISBN = re.compile(r',\s*ISBN(?:-1[03])?\s*:?\s*[\dX][\dX -]{8,22}[\dX]$', re.I)
BOOK_PAGES = re.compile(r',\s*(?:pp?\.\s*)?(?P<pages>' + RANGE + r')$', re.I)


def structure(text, reader):
    result = {'kind': 'unknown', 'spans': {}, 'fields': {}}
    spans, fields = result['spans'], result['fields']

    def add(name, lo, hi):
        while lo < hi and text[lo].isspace():
            lo += 1
        while hi > lo and text[hi - 1].isspace():
            hi -= 1
        if hi > lo:
            spans[name] = [lo, hi]
            fields[name] = text[lo:hi]

    token = find_doi(text)
    end = len(text[: token.start if token else len(text)].rstrip(' .,'))
    if token:
        add('doi', token.start, token.end)
    year = YEAR.search(text, 0, end)
    if not year:
        return result
    label = re.match(r'^\s*(?:\[\d+\]|\d+[.)])\s+', text)
    start = label.end() if label else 0
    add('authors', start, len(text[: year.start()].rstrip(' .,;(')))
    add('year', *year.span())
    prefix = fields.get('authors', '')
    if not prefix or not (parse_authors(prefix) or re.search(r'\bet al$', prefix, re.I)):
        return result
    first = year.end() + len(re.match(r'[.,;:)]*\s*', text[year.end() : end])[0])
    if first >= end:
        return result

    def title(boundary):
        add('title', first, len(text[:boundary].rstrip(' .,;')))

    def numbers(match):
        for name in ('numbers', 'volume', 'issue', 'label'):
            if match[name]:
                add('issue' if name == 'label' else name, *match.span(name))

    thesis = THESIS.search(text, first, end)
    event = EVENT.search(text, first, end)
    isbn = ISBN.search(text, first, end)
    if thesis:
        title(thesis.start())
        for name in ('degree', 'institution', 'place'):
            if thesis[name]:
                add(name, *thesis.span(name))
        result['kind'] = 'thesis'
    elif event and re.search(
        r'\b(?:conf|conference|symposium|congress|meeting|workshop)\b', event['conference'], re.I
    ):
        title(event.start())
        for name in ('conference', 'place'):
            add(name, *event.span(name))
        result['kind'] = 'conference'
    elif isbn or reader['kind'] == 'book':
        boundary = isbn.start() if isbn else end
        if isbn:
            add('isbn', isbn.start(), isbn.end())
        pages = BOOK_PAGES.search(text, first, boundary)
        if pages:
            add('pages', *pages.span('pages'))
            boundary = pages.start()
        for part in re.finditer(r',\s*([^,]+)', text[first:boundary]):
            if PUBLISHER.search(part[1]):
                add('publisher', first + part.start(1), boundary)
                boundary = first + part.start()
                break
        if not (isbn or 'publisher' in fields) or re.search(
            r'\b(?:Eds?\.|chapter|in handbook|in the book)\s*', text[first:boundary], re.I
        ):
            return result
        numeric = BOOK_NUMBERS.search(text, first, boundary)
        if numeric:
            numbers(numeric)
            boundary = numeric.start()
        title(boundary)
        result['kind'] = 'book'
    else:
        reverse = REVERSED.search(text, first, end)
        tail = reverse or NUMBERS.search(text, first, end)
        if not tail:
            return result
        venue = journal_span(text)
        if reverse:
            candidates = [
                (tail.start() - len(name), tail.start())
                for name in JOURNALS
                if text[first : tail.start()].endswith(', ' + name)
            ]
            if len(candidates) != 1:
                return result
            (venue,) = candidates
            result['reversed'] = True
        if (
            not venue
            and reader['kind'] == 'journal'
            and not any(n in reader['notes'] for n in ('competing boundaries', 'low boundary support'))
        ):
            venue = reader['spans'].get('venue')
        if not venue or venue[1] != tail.start() or venue[0] <= first:
            return result
        title(venue[0])
        add('journal', *venue)
        numbers(tail)
        for name in ('locator', 'pages'):
            if tail[name]:
                add(name, *tail.span(name))
        result['kind'] = 'article' if not reverse and tail['article'] else 'journal'
    if 'title' not in fields:
        result['kind'] = 'unknown'
    return result
