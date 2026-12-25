"""Compile field-based IJVSS plans into disjoint edits on original Unicode offsets."""

import html
import re

from .check import JOURNAL_ABBREVIATIONS, JOURNAL_TERM_ABBREVIATIONS, YEAR, journal_span
from ..parsing.doi import find_doi, INVISIBLE
from urllib.parse import unquote
from ..parsing.general_parser import parse_authors
from ..verification.reconcile import key, journal_alias
from ..rules import RULES

SAFE_ID = re.compile(r'10\.\d{4,9}/[^\s<>?#\\\x00-\x1f]{1,2048}')


def sentence_case_title(value):
    """Normalize unambiguous common words; preserve names and technical tokens."""
    common = set((
        'a an the of in on for to and or with using from by at as into through study review '
        'analysis design development evaluation performance application applications systems '
        'system properties effects investigation experimental numerical advanced manufacturing '
        'material materials structural structure structures composite composites mechanical '
        'engineering technology technologies processing fabrication sensing sensor sensors '
        'monitoring testing characterization characterisation optimization optimisation '
        'modeling modelling simulation methods methods thermal electrical electronic '
        'energy storage control dynamic dynamics vehicle vehicles safety pressure fatigue '
        'response measurement measurements prediction comparison data intelligent '
        'printed inkjet strain flexible smart carbon nanotube nanotubes polymer '
        'temperature compressive tensile bending investigations flight further landing '
        'autonomous precision parafoil navigation guidance low cost approaches based'
    ).split())
    first = True
    end = 0
    pieces = []
    for token in re.finditer(r'\b[^\W\d_]+\b', value):
        gap = value[end:token.start()]
        first = first or bool(re.search(r':\s*[^\w]*$', gap))
        word = token[0]
        pieces.append(gap)
        if first:
            word = word[0].upper() + word[1:]
        elif word.lower() in common and not word.isupper() and word[1:].islower():
            word = word.lower()
        pieces.append(word)
        first = False
        end = token.end()
    return ''.join(pieces) + value[end:]


def approved_abbreviation(value):
    key = lambda text: ' '.join(text.casefold().replace('&', 'and').split())
    for short in JOURNAL_ABBREVIATIONS.values():
        if key(short) == key(value):
            return short
    approved = next((short for full, short in JOURNAL_ABBREVIATIONS.items()
                     if key(full) == key(value)), None)
    if approved is not None:
        return approved
    # The approved local rule removes only "of", retaining articles such as "the".
    # Anchor at the journal prefix so words elsewhere in the title are untouched.
    shortened = re.sub(r'^(?:Journal|J\.)\s+of\s+(?=\S)', 'J. ', value, flags=re.I)
    shortened = re.sub(
        r'\b[^\W\d_]+\b',
        lambda match: JOURNAL_TERM_ABBREVIATIONS.get(match[0].casefold(), match[0]),
        shortened,
    )
    return shortened if shortened != value else None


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

    def verified_fields(self):
        if self.row.get('publication', {}).get('notices'):
            return
        if not self.work or not (self.row['doi_status'] == 'matched'
                                 or self.row.get('candidate_doi')):
            return
        if self.kind not in ('article', 'journal', 'conference', 'book', 'thesis'):
            return
        token = find_doi(self.text)
        if self.links and (not token or len(self.links) != 1 or not re.fullmatch(
                r'https?://(?:dx\.)?doi\.org/' + re.escape(token.identifier),
                self.links[0], re.I)):
            return
        states = self.row['decisions']

        def replace(field, value, *, italic=None):
            span = self.spans.get(field)
            if not span or not value or self.fields[field] == value:
                return
            lo, hi = span
            # Keep a correction spanning multiple independently parsed fields for review.
            if any(op.get('change') and op['start'] < hi and op['end'] > lo
                   and not (lo <= op['start'] <= op['end'] <= hi) for op in self.ops):
                return
            self.ops[:] = [op for op in self.ops if not (
                op.get('change') and lo <= op['start'] < op['end'] <= hi)]
            self.offer('VERIFIED_' + field.upper(), 'Use verified publication ' + field,
                       span, [field], replacement=value, italic=italic,
                       source='Crossref matched record + IJVSS')

        authors = self.work.get('author') or []
        abbreviated = re.fullmatch(r'(.+?)[,\s]+et\.?\s+al', self.fields.get('authors', ''), re.I)
        if abbreviated and states.get('authors') == 'equivalent':
            printed = parse_authors(abbreviated[1]) or []
            parts = re.split(r',\s*|\s+and\s+', abbreviated[1])
            if (len(parts) == len(printed) and len(printed) < len(authors)
                    and not any('..' in part for part in parts)
                    and any(key(name) != key(author.get('family')) for name, author in zip(printed, authors))):
                for index, surname in enumerate(printed):
                    author = authors[index]
                    family = author.get('family', '')
                    if key(family) == key(surname):
                        continue
                    given = author.get('given', '')
                    if not given or key(given[0]) != key(parts[index][0]):
                        break
                    parts[index] = given[0].upper() + '. ' + family
                else:
                    replace('authors', ', '.join(parts) + ' et al')
        if (authors and states.get('authors') != 'partial'
                and not re.search(r'\bet\.?\s+al\b', self.fields.get('authors', ''), re.I)):
            names = []
            printed_names = parse_authors(self.fields.get('authors', ''))
            for author in authors:
                given, family = author.get('given'), author.get('family')
                if (not isinstance(given, str) or not given or not family
                        or author.get('suffix') or author.get('name')):
                    break
                if printed_names and len(printed_names) == len(authors):
                    printed_name = printed_names[len(names)]
                    # Crossref sometimes groups middle given names into the family field.
                    if key(family) != key(printed_name):
                        self.hold('Confirm the family name before changing the author list')
                        break
                    if family.isupper():
                        family = printed_name
                words = re.findall(r'[^\W\d_]+|[-‐‑]', given)
                if not words or words[0] in '-‐‑' or words[-1] in '-‐‑':
                    break
                initials = ''.join(word if word in '-‐‑' else word[0].upper() + '.'
                                   for word in words)
                names.append(initials + ' ' + family)
            else:
                replace('authors', ', '.join(names[:-1]) + ' and ' + names[-1]
                        if len(names) > 1 else names[0])

        title = html.unescape((self.work.get('title') or [''])[0]).strip()
        printed_title = self.fields.get('title', '')
        if (self.kind in ('article', 'journal', 'conference') and title and printed_title
                and states.get('title') == 'unresolved' and key(title) != key(printed_title)
                and not re.search(r'[<>\r\n]', title)):
            replace('title', sentence_case_title(title.replace(' & ', ' and ')))
        years = {
            str(date[0]) for source in ('published', 'published-online', 'published-print', 'issued')
            for date in (self.work.get(source) or {}).get('date-parts', [])
            if date and re.fullmatch(r'[12][0-9]{3}', str(date[0]))
        }
        if len(years) == 1 and states.get('year') == 'unresolved':
            replace('year', next(iter(years)))

        if self.kind not in ('article', 'journal') or self.work.get('type') != 'journal-article':
            return
        venue = html.unescape((self.work.get('container-title') or [''])[0])
        printed = self.fields.get('journal', '')
        if venue and states.get('venue') == 'unresolved' and not journal_alias(printed, venue):
            replace('journal', approved_abbreviation(venue) or venue,
                    italic=True if self.flags is not None else None)
        volume = self.work.get('volume')
        issue = self.fields.get('issue')
        if issue:
            issue = self.work.get('issue') or issue
        if (isinstance(volume, str) and re.fullmatch(r'[0-9]+', volume)
                and (not issue or re.fullmatch(r'[0-9]+', issue))):
            if volume.lstrip('0') == self.fields['volume'].lstrip('0'):
                volume = self.fields['volume']
            if issue and self.fields.get('issue') and issue.lstrip('0') == self.fields['issue'].lstrip('0'):
                issue = self.fields['issue']
            numbers = volume + ('(' + issue + ')' if issue else '')
            replace('numbers', numbers)
        pages = self.work.get('page')
        if 'locator' not in self.spans:
            if (self.work.get('type') != 'journal-article' or not isinstance(volume, str)
                    or not re.fullmatch(r'[0-9]+', volume)
                    or (issue and not re.fullmatch(r'[0-9]+', issue))
                    or states.get('venue') not in ('matched', 'equivalent')
                    or volume != self.fields.get('volume')):
                return
            article = self.work.get('article-number')
            locator = pages or article
            if not isinstance(locator, str) or not re.fullmatch(
                    r'[0-9]+(?:[-–][0-9]+)?' if pages else r'[0-9]+', locator):
                return
            self.ops[:] = [op for op in self.ops if op['rule'] not in (
                'VERIFIED_NUMBERS', 'VOLUME_ISSUE_FORMAT')]
            if not pages or (self.work.get('article-number') == pages and pages.isdigit()):
                self.kind = 'article'
            self.offer('VERIFIED_LOCATOR', 'Add the verified ' + ('article number' if self.kind == 'article' else 'pages'),
                       self.spans['numbers'], ['volume', 'issue', 'pages'],
                       replacement=numbers + ', ' + locator,
                       source='Crossref matched record + IJVSS')
            return
        if isinstance(pages, str) and re.fullmatch(r'[0-9]+(?:[-–][0-9]+)?', pages):
            printed_pages = self.fields.get('pages', '')
            if (printed_pages.replace('–', '-') != pages.replace('–', '-')
                    or re.match(r'art(?:icle)?\.', self.fields.get('locator', ''), re.I)):
                replace('locator', pages)
        elif not pages:
            article = self.work.get('article-number')
            printed_locator = self.fields.get('pages', '')
            if (isinstance(article, str) and re.fullmatch(r'[0-9]+', article)
                    and printed_locator.isdigit()
                    and (article == printed_locator or self.kind == 'article')):
                replace('locator', article)

    def authors(self):
        if 'authors' not in self.fields:
            return
        value = self.fields['authors']
        if re.search(r'\bet\.?\s+al\.?$', value, re.I):
            corrected = re.sub(r'(?<=\w)\.\.(?=\s)', '.', value)
            corrected = re.sub(r',?\s+et\.?\s+al\.?$', ' et al', corrected, flags=re.I)
            if corrected != value and parse_authors(corrected[:-6]):
                self.offer('AUTHOR_ET_AL', 'Use et al. after the listed authors',
                           self.spans['authors'], ['authors'], replacement=corrected)
            return
        if self.row['decisions'].get('authors') in ('unresolved', 'partial'):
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

    def title_case(self):
        title = self.fields.get('title', '')
        span = self.spans.get('title')
        if not title or not span or self.kind not in ('journal', 'article', 'conference', 'report', 'book-chapter'):
            return
        proposed = sentence_case_title(title.replace(' & ', ' and '))
        if proposed != title:
            self.offer('TITLE_SENTENCE_CASE',
                       'Use sentence case, including after a colon; confirm proper names and technical terms',
                       span, ['title'], replacement=proposed,
                       italic=True if self.kind in ('report', 'book-chapter') and self.flags is not None else None)

    def ampersands(self):
        # Operate on parsed text fields only; never on URLs or identifiers.
        for field in ('authors', 'title', 'conference', 'publisher', 'container', 'institution'):
            span = self.spans.get(field)
            if not span:
                continue
            lo, hi = span
            if '&' in self.fields[field]:
                combined = next((op for op in self.ops if op.get('change')
                                 and (op['start'], op['end']) == (lo, hi)
                                 and op['rule'] in ('CONFERENCE_PREFIX', 'CONFERENCE_ITALICS',
                                                    'WORK_TITLE_ITALICS')), None)
                if combined:
                    value = combined.get('replacement', self.fields[field])
                    value = re.sub(r'\s*&\s*', ' and ', value)
                    combined['change']['replacement'] = combined['replacement'] = value
                    combined['reason'] += ' and use “and” instead of “&”'
                    continue
            for match in re.finditer(r'\s*&\s*', self.text[lo:hi]):
                start, end = lo + match.start(), lo + match.end()
                if any(op.get('change') and op['change']['start'] < end
                       and op['change']['end'] > start for op in self.ops):
                    continue
                self.offer('AMPERSAND_OUTSIDE_JOURNAL',
                           'Use and outside journal names', (start, end), [field],
                           replacement=' and ')

    def italics(self):
        if self.flags is None or self.kind not in RULES['types']:
            return
        target = RULES['types'][self.kind]['italic_field']
        if target == 'title' and any(op['rule'] == 'TITLE_SENTENCE_CASE' for op in self.ops):
            self.remove('TITLE_ITALICS', 'WORK_TITLE_ITALICS')
            return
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
            if target == 'journal' and self.row['decisions'].get('venue') in ('matched', 'equivalent'):
                self.remove(rule)
                if self.flags is not None and any(v is not True and c.isalnum()
                                                  for c, v in zip(value, self.flags[lo:hi])):
                    self.hold('Check journal italics independently of the DOI match')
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
            known_boundary = venue == 'journal' and journal_span(self.text) == tuple(self.spans[venue])
            if (
                re.fullmatch(r'\s*[,.;]\s*', gap)
                and gap.replace('\u00a0', ' ') != RULES['title_separator'] + ' '
                and 'Check publication venue' not in self.row['review']
                and (self.row['decisions']['title'] != 'unresolved' or known_boundary)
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
        elif self.kind in ('book-chapter', 'report'):
            field = 'container' if self.kind == 'book-chapter' else (
                'report_id' if 'report_id' in self.spans else 'institution')
            lo, hi = self.spans['title'][1], self.spans[field][0]
            if hi < lo:
                return
            separator = ', in ' if field == 'container' else ', '
            if self.text[lo:hi].replace('\u00a0', ' ') != separator:
                self.remove('TITLE_SEPARATOR')
                self.offer('WORK_TITLE_SEPARATOR', 'Separate the title from publication details',
                           (lo, hi), ['title', field], replacement=separator)
        after_year = 'report_id' if 'report_id' in self.spans and self.spans['report_id'][0] < self.spans['title'][0] else 'title'
        for left, right in [('authors', 'year'), ('year', after_year)]:
            if left not in self.spans:
                continue
            lo, hi = self.spans[left][1], self.spans[right][0]
            if re.fullmatch(r'\.\s{2,}', self.text[lo:hi]):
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
        abbr = approved_abbreviation(journal)
        if self.row['doi_status'] == 'matched' and states['venue'] in ('matched', 'equivalent'):
            published = html.unescape((self.work.get('container-title') or [''])[0])
            preferred = approved_abbreviation(published)
            if preferred and (preferred in JOURNAL_ABBREVIATIONS.values()
                              or key(preferred) == key(journal)):
                abbr = preferred
        if re.search(r'\b(?:Eng|Engg|Mech|Sci|Apps|Technol|Mater|Compos|Manuf|Struct|Infrastruct|Res|Trans|Dyn)\b(?!\.)', journal, re.I):
            self.hold('Check missing abbreviation periods in the journal name')
        if (
            abbr
            and abbr != journal
            and states['venue'] in ('matched', 'equivalent', 'printed')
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
            if right not in self.spans:
                self.hold('Check missing pages or article number')
                return
            lo, hi = self.spans[left][1], self.spans[right][0]
            if self.text[lo:hi].replace('\u00a0', ' ') != ', ' and re.fullmatch(r'\s*[,;:]\s*', self.text[lo:hi]):
                self.offer(
                    'FIELD_SPACING',
                    'Use a comma and one space',
                    (lo, hi),
                    [left, right],
                    replacement=', ',
                    action='preview',
                )
        if literal['pages'].isdigit() and states.get('locator') != 'page':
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

    def checked_records(self):
        """Use independently checked records only for the same work and printed error."""
        fields = self.fields
        title = key(fields.get('title', '').replace('&', ' and '))
        names = parse_authors(fields.get('authors', ''))
        if self.kind == 'report' and fields.get('report_id') == 'NASA TM-4599':
            if (fields['year'] == '1944'
                    and names == ['Murray', 'Sim', 'Neufeld', 'Rennich', 'Norris', 'Hughes']
                    and title == key('Further development and flight test of an autonomous precision landing system using a parafoil')):
                self.offer('VERIFIED_YEAR', 'Correct the report year', self.spans['year'],
                           ['year'], replacement='1994',
                           source='NASA NTRS · https://ntrs.nasa.gov/citations/19940029489')
        if (self.kind == 'book' and self.row['doi_status'] == 'unavailable'
                and fields.get('doi') == 'https://doi.org/10.1007/10s991459_29'
                and fields['year'] == '2006' and names == ['Kim', 'Sukkarieh', 'Wishart']
                and title == key('Real-time navigation, guidance and control of a UAV using low-cost sensors, Field and Service Robotics')):
            self.row['replacement_doi'] = '10.1007/10991459_29'
            self.row['replacement_source'] = 'Australian National University · https://doi.org/10.1007/10991459_29'

    def conference(self):
        name = self.fields['conference']
        if 'paper_id' in self.fields:
            self.remove('CONFERENCE_ITALICS')
            number = re.fullmatch(r'AIAA-(\d{2})-(\d+)', self.fields['paper_id'])
            dates = self.work.get('issued', {}).get('date-parts') or []
            venue = self.work.get('container-title') or []
            if (number and dates and dates[0] and venue and venue[0]
                    and self.work.get('type') == 'proceedings-article'
                    and self.row['decisions'].get('authors') == 'matched'
                    and key(self.fields['title']) == key((self.work.get('title') or [''])[0])
                    and self.fields.get('conference') == 'AIAA Paper'
                    and self.fields.get('place')
                    and not self.row.get('publication', {}).get('notices')):
                year = str(dates[0][0])
                doi = f'10.2514/6.{year}-{number[2]}'
                if (year[-2:] == number[1] and self.work.get('DOI') == doi
                        and self.fields.get('doi') == RULES['doi_prefix'] + doi
                        and (not self.links or self.links == [self.fields['doi']])):
                    if year != self.fields['year']:
                        self.offer('VERIFIED_YEAR', 'Use the conference year', self.spans['year'],
                                   ['year'], replacement=year, source='Crossref + AIAA paper number')
                    self.offer('VERIFIED_CONFERENCE', 'Use the verified conference name',
                               (self.spans['conference'][0], self.spans['paper_id'][1]),
                               ['conference'], replacement='Proc. ' + venue[0], italic=True,
                               source='Crossref + AIAA paper number')
                    return
            self.hold('Confirm the conference name for ' + self.fields['paper_id'])
            return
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
                r'https?://(?:dx\.)?doi\.org/' + re.escape(token.identifier),
                unquote(link).translate({ord(c): None for c in INVISIBLE}), re.I)]
            if len(matches) != 1 or len(self.links) != 1:
                self.hold('Check the existing Word link against the printed DOI')
                return
        replacement = self.row.get('replacement_doi')
        if token and replacement and SAFE_ID.fullmatch(replacement):
            url = RULES['doi_prefix'] + replacement
            self.offer('DOI_REPLACE', 'Replace the conflicting DOI with the verified match',
                       (token.start, token.end), ['doi'], replacement=url, url=url,
                       source=self.row.get('replacement_source', 'Crossref title, authors, year, journal and locator'))
            if self.links:
                self.ops[-1]['change']['previous_url'] = self.links[0]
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
            self.title_case()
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
            self.checked_records()
            self.identifier()
            self.ampersands()
            self.verified_fields()
        end = -1
        edits = []
        for op in sorted((o for o in self.ops if 'change' in o), key=lambda o: o['change']['start']):
            change = op['change']
            conflict = self.row['doi_status'] in ('conflict', 'uncertain') and set(
                op['fields']
            ).intersection(('title', 'venue', 'journal', 'conference', 'doi'))
            if op['rule'] in ('JOURNAL_ABBREVIATION', 'DOI_REPLACE', 'VERIFIED_YEAR', 'VERIFIED_CONFERENCE'):
                # Local spelling and independently corroborated corrections have their own evidence.
                conflict = False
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
        if 'locator' not in self.spans and any(
                op['rule'] == 'VERIFIED_LOCATOR' and 'change' in op for op in self.ops):
            covered = {'Check pages', 'Check missing pages or article number',
                       'Check page versus article number'}
            self.box['verification'] = [task for task in self.box['verification'] if task not in covered]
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
