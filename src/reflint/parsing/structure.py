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
PAPER_EVENT = re.compile(
    r'[,.;]\s*(?P<conference>AIAA\s+Paper),\s*(?P<paper_id>AIAA-\d{2,4}-\d+),\s*'
    r'(?P<place>[^,]+,\s*[^,]+,\s*[^,]+)$', re.I,
)
INSTITUTIONAL_REPORT = re.compile(
    r'[,.;]\s*(?P<institution>[^,]+\bInst(?:itute)?\.?\s+of\s+[^,]+),\s*'
    r'(?P<pages>' + RANGE + r')$', re.I,
)
ISBN = re.compile(r',\s*ISBN(?:-1[03])?\s*:?\s*[\dX][\dX -]{8,22}[\dX]$', re.I)
BOOK_PAGES = re.compile(r',\s*(?:pp?\.\s*)?(?P<pages>' + RANGE + r')$', re.I)
CHAPTER = re.compile(r'[,.;]\s+in\s+(?P<container>[^,]+),\s*(?=\S)', re.I)
REPORT = re.compile(
    r'[,.;]\s*(?P<report_id>(?:technical\s+report|tech\.?\s+rep\.?|[A-Z]{2,}\s+TM)'
    r'\s*(?:no\.?\s*)?[- ]?[A-Z0-9-]*\d[A-Z0-9-]*)(?=\s*(?:,|$))', re.I,
)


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
    end = len(text[: token.start if token else len(text)].rstrip(' .,\u00a0\u202f\t\r\n'))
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
    named, separator, last = prefix.rpartition(' and ')
    mononym = separator and last.isalpha() and parse_authors(named)
    if not prefix or not (parse_authors(prefix) or mononym or re.search(r'\bet\.?\s+al$', prefix, re.I)):
        return result
    first = year.end() + len(re.match(r'[.,;:)]*\s*', text[year.end() : end])[0])
    if first >= end:
        return result

    def title(boundary):
        add('title', first, len(text[:boundary].rstrip(' .,;\u00a0\u202f\t\r\n')))

    def numbers(match):
        for name in ('numbers', 'volume', 'issue', 'label'):
            if match[name]:
                add('issue' if name == 'label' else name, *match.span(name))

    thesis = THESIS.search(text, first, end)
    chapter = CHAPTER.search(text, first, end)
    report = REPORT.search(text, first, end)
    leading_report = re.match(r'(?P<report_id>[A-Z]{2,}\s+TM-\d+),\s+(?=\S)', text[first:end])
    handbook = re.search(r'[,.;]\s+(?P<container>Handbook of [^,]+),', text[first:end], re.I)
    event = EVENT.search(text, first, end)
    paper = PAPER_EVENT.search(text, first, end)
    institution = INSTITUTIONAL_REPORT.search(text, first, end)
    isbn = ISBN.search(text, first, end)
    if thesis:
        title(thesis.start())
        for name in ('degree', 'institution', 'place'):
            if thesis[name]:
                add(name, *thesis.span(name))
        result['kind'] = 'thesis'
    elif leading_report and ',' not in text[first + leading_report.end():end]:
        add('report_id', first, first + leading_report.end('report_id'))
        add('title', first + leading_report.end(), end)
        result['kind'] = 'report'
    elif handbook and BOOK_PAGES.search(text, first + handbook.end() - 1, end):
        title(first + handbook.start())
        add('container', first + handbook.start('container'), first + handbook.end('container'))
        result['kind'] = 'book-chapter'
    elif chapter and BOOK_PAGES.search(text, chapter.end('container'), end):
        title(chapter.start())
        # A comma inside the book title is not a series or volume delimiter.
        container_end = chapter.end('container')
        if tail := re.match(r'(?:,\s+[^,\d]+)+(?=,\s*\d+\s*,\s*' + RANGE + r'$)',
                            text[container_end:end]):
            container_end += tail.end()
        add('container', chapter.start('container'), container_end)
        result['kind'] = 'book-chapter'
    elif (repeat := re.match(
        r'(?P<name>[^:]+):\s*[^,]+,\s*(?P<container>(?P=name)),\s*\d+,\s*' + RANGE + r'$',
        text[first:end], re.I
    )):
        title(first + repeat.start('container'))
        add('container', first + repeat.start('container'), first + repeat.end('container'))
        result['kind'] = 'book-chapter'
    elif report:
        title(report.start())
        add('report_id', *report.span('report_id'))
        result['kind'] = 'report'
    elif paper:
        title(paper.start())
        for field in ('conference', 'paper_id', 'place'):
            add(field, *paper.span(field))
        result['kind'] = 'conference'
    elif institution:
        title(institution.start())
        for field in ('institution', 'pages'):
            add(field, *institution.span(field))
        result['kind'] = 'report'
    elif event and re.search(
        r'\b(?:conf|conference|symposium|congress|meeting|workshop|convention|computer sci)\b',
        event['conference'], re.I
    ):
        title(event.start())
        venue_end = event.end('conference')
        place = event['place'].split(',')
        if len(place) == 3 and re.search(r'\b(?:electronics|microelectronics)\b', place[0], re.I):
            venue_end = event.start('place') + len(place[0])
        add('conference', event.start('conference'), venue_end)
        add('place', text.index(',', venue_end) + 1, end)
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
        if not tail and token:
            volume_only = BOOK_NUMBERS.search(text, first, end)
            if volume_only:
                prefix = text[first:volume_only.start()].rstrip()
                matches = [name for name in JOURNALS if prefix.endswith(name)
                           and re.search(r'[,.]\s+$', prefix[:-len(name)])]
                if matches:
                    matches.sort(key=len, reverse=True)
                    start = first + len(prefix) - len(matches[0])
                    title(start)
                    if 'title' in fields:
                        add('journal', start, start + len(matches[0]))
                        numbers(volume_only)
                        result['kind'] = 'journal'
            return result
        if not tail:
            return result
        venue = journal_span(text)
        if not venue and not reverse and token:
            # Word may introduce extra spaces before the volume or article number.
            prefix = text[first:tail.start()].rstrip()
            names = [name for name in JOURNALS if prefix.endswith(name)
                     and re.search(r'[,.]\s+$', prefix[:-len(name)])]
            if names:
                name = max(names, key=len)
                venue = (first + len(prefix) - len(name), first + len(prefix))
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
        if not venue or text[venue[1]:tail.start()].strip() or venue[0] <= first:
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
