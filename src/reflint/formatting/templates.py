"""Compile field-based IJVSS plans into disjoint edits on original Unicode offsets."""

import re

from .check import JOURNAL_ABBREVIATIONS, YEAR
from ..parsing.doi import find_doi
from ..parsing.general_parser import parse_authors
from ..rules import RULES

SAFE_ID = re.compile(r'10\.\d{4,9}/[^\s<>?#\\\x00-\x1f]{1,2048}')


def render(text, changes, flags=None):
    """Render a selected subset without touching the original or guessing missing fields."""
    marks = list(flags) if flags is not None else [None] * len(text)
    limit = len(text)
    for change in sorted(changes, key=lambda c: (c['start'], c['end']), reverse=True):
        start, end = change['start'], change['end']
        if not 0 <= start <= end <= limit:
            raise ValueError('Selected edits overlap or the printed text has changed.')
        limit = start
        value = change.get('replacement', text[start:end])
        if 'url' in change:
            style = [False] * len(value)
        elif 'italic' in change:
            style = [change['italic']] * len(value)
        elif 'replacement' in change:
            style = [marks[start] if start < len(marks) else False] * len(value)
        else:
            style = marks[start:end]
        text = text[:start] + value + text[end:]
        marks[start:end] = style
    return text, marks


class Plan:
    def __init__(self, text, flags, links, row, work):
        self.text = text
        self.flags = flags
        self.links = links
        self.row = row
        self.work = work or {}
        self.kind = row['layout']['kind']
        self.fields = row['layout']['fields']
        self.spans = row['layout']['spans']
        self.box = row['glassbox']
        self.ops = self.box['operations']

    def remove(self, *rules):
        self.ops[:] = [op for op in self.ops if op['rule'] not in rules]

    def offer(
        self,
        rule,
        reason,
        span,
        fields,
        *,
        replacement=None,
        italic=None,
        url=None,
        action='approve',
        source='Printed fields + IJVSS',
    ):
        lo, hi = span
        change = dict(start=lo, end=hi)
        op = dict(
            rule=rule,
            reason=reason,
            start=lo,
            end=hi,
            original=self.text[lo:hi],
            action=action,
            fields=fields,
            source=source,
            confidence='high',
            change=change,
        )
        if replacement is not None:
            op['replacement'] = change['replacement'] = replacement
        if italic is not None:
            change['italic'] = italic
        if url:
            change['url'] = url
        self.ops.append(op)

    def hold(self, message):
        if message not in self.box['verification']:
            self.box['verification'].append(message)

    def authors(self):
        if 'authors' not in self.fields or self.row['decisions'].get('authors') in (
            'unresolved',
            'partial',
        ):
            return
        value = self.fields['authors']
        if re.search(r'\bet al\.?$', value, re.I):
            return
        names = parse_authors(value)
        if not names or len(names) < 2 or names != self.row['fields'].get('authors'):
            return
        last = list(re.finditer(r',\s*(?:and\s+)?|\s+and\s+|\s*&\s*', value, re.I))
        if len(last) != len(names) - 1:
            return
        separator = last[-1]
        if separator[0] == ' and ':
            return
        start = self.spans['authors'][0]
        if any(op['rule'] == 'AUTHOR_SERIAL_COMMA' and op['action'] == 'auto' for op in self.ops):
            return
        self.remove('AUTHOR_SERIAL_COMMA')
        self.offer(
            'AUTHOR_SERIAL_COMMA',
            'Use and before the final author',
            (start + separator.start(), start + separator.end()),
            ['authors'],
            replacement=' and ',
            action='preview',
        )

    def italics(self):
        if self.flags is None or self.kind not in RULES['types']:
            return
        target = RULES['types'][self.kind]['italic_field']
        # A partial parse can include the venue in the title on a second scan.
        start, end = self.spans['title']
        self.ops[:] = [
            op for op in self.ops if op['rule'] != 'TITLE_ITALICS'
            or (target != 'title' and start <= op['start'] < op['end'] <= end)
        ]
        value = self.fields[target]
        lo, hi = self.spans[target]
        rule = {
            'title': 'WORK_TITLE_ITALICS',
            'journal': 'JOURNAL_ITALICS',
            'conference': 'CONFERENCE_ITALICS',
        }[target]
        if self.row['doi_status'] in ('uncertain', 'conflict'):
            return
        if target == 'journal' and 'Check publication venue' in self.row['review']:
            return
        self.remove(rule)
        if any(v is None and c.isalnum() for c, v in zip(value, self.flags[lo:hi])):
            self.hold('Check unreadable italics in Word')
        elif any(v is False and c.isalnum() for c, v in zip(value, self.flags[lo:hi])):
            self.offer(rule, 'Italicise the ' + target, (lo, hi), [target], italic=True)

    def separators(self):
        if 'title' not in self.spans:
            return
        if self.row['doi_status'] in ('uncertain', 'conflict'):
            return
        lo, hi = self.spans['authors'][1], self.spans['title'][0]
        year = self.fields['year']
        if (
            len(YEAR.findall(self.text)) == 1
            and self.row['decisions']['year'] != 'unresolved'
            and re.fullmatch(r'\.?\s+\(' + year + r'\)[.,]?\s+', self.text[lo:hi])
        ):
            self.remove('YEAR_PUNCTUATION')
            self.offer(
                'YEAR_PUNCTUATION',
                'Place the year between full stops',
                (lo, hi),
                ['authors', 'year'],
                replacement='. ' + year + '. ',
            )
        if self.kind in ('journal', 'article', 'conference'):
            venue = 'conference' if self.kind == 'conference' else 'journal'
            start, end = self.spans['title'][1], self.spans[venue][0]
            gap = self.text[start:end]
            if (
                re.fullmatch(r'\s*[,.;]\s*', gap)
                and gap != RULES['title_separator'] + ' '
                and 'Check publication venue' not in self.row['review']
                and self.row['decisions']['title'] != 'unresolved'
            ):
                self.remove('TITLE_SEPARATOR')
                self.offer(
                    'TITLE_SEPARATOR',
                    'Separate title and publication with a comma',
                    (start, end),
                    ['title', 'venue'],
                    replacement=RULES['title_separator'] + ' ',
                    action='preview',
                )
        for left, right in [('authors', 'year'), ('year', 'title')]:
            if left not in self.spans:
                continue
            lo, hi = self.spans[left][1], self.spans[right][0]
            if re.fullmatch(r'\.\s+', self.text[lo:hi]) and self.text[lo:hi] != '. ':
                self.offer(
                    'FIELD_SPACING',
                    'Use one space after the full stop',
                    (lo, hi),
                    [left, right],
                    replacement='. ',
                    action='preview',
                )

    def volume(self):
        if 'volume' not in self.fields or self.row['doi_status'] in ('conflict', 'uncertain'):
            return
        states = self.row['decisions']
        literal = self.fields
        numbers = literal['volume'] + ('(' + literal['issue'] + ')' if literal.get('issue') else '')
        if self.row['layout'].get('reversed'):
            left, right = re.split(r'[-\u2013]', literal['pages'])
            if self.row['doi_status'] != 'no_doi' or int(left) >= int(right):
                self.hold('Check volume and page order')
                return
            self.remove('VOLUME_ISSUE_FORMAT')
            self.offer(
                'FIELD_ORDER',
                'Place the labelled volume before the page range',
                (self.spans['locator'][0], self.spans['numbers'][1]),
                ['volume', 'issue', 'pages'],
                replacement=numbers + ', ' + literal['pages'],
            )
        elif literal['numbers'] != numbers and not any(
            states[k] == 'unresolved' for k in ('volume', 'issue')
        ):
            self.remove('VOLUME_ISSUE_FORMAT')
            self.offer(
                'VOLUME_ISSUE_FORMAT',
                'Use numeric volume and issue',
                self.spans['numbers'],
                ['volume', 'issue'],
                replacement=numbers,
            )

    def journal(self):
        literal = self.fields
        journal = literal['journal']
        states = self.row['decisions']
        abbr = JOURNAL_ABBREVIATIONS.get(journal)
        if (
            abbr
            and abbr != journal
            and states['venue'] in ('matched', 'equivalent', 'printed')
            and self.row['doi_status'] in ('matched', 'no_doi')
        ):
            self.remove('JOURNAL_ITALICS')
            self.offer(
                'JOURNAL_ABBREVIATION',
                'Use the approved journal abbreviation and italics',
                self.spans['journal'],
                ['venue'],
                replacement=abbr,
                italic=True if self.flags is not None else None,
            )
        if self.row['doi_status'] in ('conflict', 'uncertain') or self.row['layout'].get('reversed'):
            return
        for left, right in [('journal', 'numbers'), ('numbers', 'locator')]:
            lo, hi = self.spans[left][1], self.spans[right][0]
            if self.text[lo:hi] != ', ' and re.fullmatch(r'\s*[,;:]\s*', self.text[lo:hi]):
                self.offer(
                    'FIELD_SPACING',
                    'Use a comma and one space',
                    (lo, hi),
                    [left, right],
                    replacement=', ',
                    action='preview',
                )
        if literal['pages'].isdigit():
            if (
                self.row['doi_status'] != 'matched'
                or states.get('locator') != 'article_number'
                or str(self.work.get('article-number')) != literal['pages']
                or states.get('pages') == 'unresolved'
            ):
                self.hold('Check page versus article number')
                return
            self.kind = 'article'
            if (
                RULES['types']['article']['include_article_number']
                and literal['locator'] != literal['pages']
            ):
                self.remove('ARTICLE_NUMBER_FORMAT')
                self.offer(
                    'ARTICLE_NUMBER_FORMAT',
                    'Use the verified article number',
                    (self.spans['locator'][0], self.spans['pages'][0]),
                    ['pages'],
                    replacement='',
                    source='Crossref article-number + IJVSS',
                )
        elif literal['locator'] != literal['pages'] and states['pages'] != 'unresolved':
            if re.fullmatch(r'pp?\.\s*.+', literal['locator'], re.I):
                self.offer(
                    'PAGE_RANGE',
                    'Use the printed page range without the label',
                    (self.spans['locator'][0], self.spans['pages'][0]),
                    ['pages'],
                    replacement='',
                )

    def book(self):
        if 'pages' not in self.fields or 'isbn' not in self.fields:
            return
        left, right = re.split(r'[-\u2013]', self.fields['pages'])
        label = re.split(r'ISBN(?:-1[03])?', self.fields['isbn'], flags=re.I)[-1]
        isbn = re.sub(r'[\s-]', '', label.lstrip(': ')).upper()
        if (
            int(left) < int(right)
            and re.fullmatch(r'\d{9}[\dX]|\d{13}', isbn)
            and RULES['page_priority'] == 'pages_over_isbn'
            and self.row['doi_status'] not in ('conflict', 'uncertain')
        ):
            self.offer(
                'BOOK_PAGES',
                'Keep the page range and omit the redundant ISBN',
                self.spans['isbn'],
                ['pages', 'isbn'],
                replacement='',
            )

    def conference(self):
        name = self.fields['conference']
        if name.startswith('Proc.') or self.row['doi_status'] in ('conflict', 'uncertain'):
            return
        short = re.sub(r'^Proceedings(?: of(?: the)?)?\s+', '', name, flags=re.I)
        self.remove('CONFERENCE_ITALICS')
        self.offer(
            'CONFERENCE_PREFIX',
            'Use Proc. and italicise the conference name',
            self.spans['conference'],
            ['conference'],
            replacement='Proc. ' + short,
            italic=True if self.flags is not None else None,
        )

    def identifier(self):
        token = find_doi(self.text)
        if token and token.start and self.text[token.start - 1] in '/=?&#:':
            self.remove('DOI_HTTPS')
            self.hold('Check printed DOI boundaries')
            return
        if token and token.identifier and self.links:
            # A printed URL and its Word destination are independent evidence.
            matches = [link for link in self.links if re.fullmatch(
                r'https?://(?:dx\.)?doi\.org/' + re.escape(token.identifier), link, re.I)]
            if len(matches) != 1 or len(self.links) != 1:
                self.hold('Check the existing Word link against the printed DOI')
                return
        if self.row['doi_status'] == 'no_doi' and not token:
            candidate = self.row.get('candidate_doi')
            if (
                self.row.get('search_status') == 'corroborated'
                and candidate
                and SAFE_ID.fullmatch(candidate)
                and not self.links
            ):
                url = RULES['doi_prefix'] + candidate
                stopped = self.text.endswith('.') or any(
                    op['rule'] == 'FINAL_STOP' and 'change' in op for op in self.ops
                )
                self.offer(
                    'DOI_ADD',
                    'Add the verified DOI and HTTPS link',
                    (len(self.text), len(self.text)),
                    ['doi'],
                    replacement=(' ' if stopped else '. ') + url,
                    url=url,
                    source='Crossref title, authors, year and publication details',
                )
            return
        if not token or not token.identifier or self.row['doi_status'] != 'matched':
            return
        if (
            not SAFE_ID.fullmatch(token.identifier)
            or self.row['decisions']['doi'] != 'matched'
            or find_doi(self.text[token.end :])
            or any('mismatch' in reason.lower() for reason in self.box['verification'])
        ):
            self.hold('Check printed DOI boundaries')
            return
        url = RULES['doi_prefix'] + token.identifier
        if self.links:
            if self.links[0] != url or self.text[token.start:token.end] != url:
                self.remove('DOI_HTTPS')
                self.offer('DOI_HTTPS', 'Update the verified DOI text and Word link to HTTPS',
                           (token.start, token.end), ['doi'], replacement=url, url=url,
                           source='Printed DOI, Word destination and Crossref')
                self.ops[-1]['change']['previous_url'] = self.links[0]
            return
        if self.text[token.start : token.end] != url or self.links == []:
            self.remove('DOI_HTTPS')
            self.offer(
                'DOI_HTTPS',
                'Format the verified DOI as an HTTPS link',
                (token.start, token.end),
                ['doi'],
                replacement=url,
                url=url,
                action='preview',
                source='Crossref identity + IJVSS',
            )

    def build(self):
        if not self.row.get('extraction_error'):
            self.authors()
            self.italics()
            if self.kind in RULES['types']:
                self.separators()
                self.volume()
                if self.kind in ('journal', 'article'):
                    self.journal()
                elif self.kind == 'conference':
                    self.conference()
                elif self.kind == 'book':
                    self.book()
            self.identifier()
        end = -1
        edits = []
        for op in sorted((o for o in self.ops if 'change' in o), key=lambda o: o['change']['start']):
            change = op['change']
            conflict = self.row['doi_status'] in ('conflict', 'uncertain') and set(
                op['fields']
            ).intersection(('title', 'venue', 'journal', 'conference', 'doi'))
            if conflict or change['start'] < end:
                reason = (
                    'Check the DOI identity before formatting this field'
                    if conflict
                    else 'Overlapping changes require a manual check'
                )
                op.update(action='review', reason=reason, confidence='unrated')
                del op['change']
                op.pop('edit', None)
                continue
            edits.append(change)
            end = change['end']
        target, flags = render(self.text, edits, self.flags)
        formatting = any(o['action'] in ('review', 'approve') for o in self.ops)
        review = formatting or bool(self.box['verification'])
        self.box.update(
            formatting_review=formatting,
            needs_review=review,
            needs_action=review or any(o['action'] == 'preview' for o in self.ops),
        )
        self.row['plan'] = dict(
            version=RULES['version'],
            template=self.kind,
            text=target,
            italic_spans=[
                [m.start(), m.end()]
                for m in re.finditer('1+', ''.join('1' if val else '0' for val in flags))
            ],
            changes=len(edits),
            requires_review=review,
        )


def plan_reference(text, flags, links, row, work):
    Plan(text, flags, links, row, work).build()
