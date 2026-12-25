"""Read-only field reconciliation for GROBID, DOI metadata and local evidence."""
import html
import re
import unicodedata
from difflib import SequenceMatcher

from ..formatting.check import JOURNAL_ABBREVIATIONS, JOURNAL_TERM_ABBREVIATIONS, YEAR
from .crossref_verify import work_year
from ..parsing.doi import find_doi


def key(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', value or '').casefold()
                   if c.isalnum())


def ordered_names(names, text):
    remaining = key(text)
    for name in names:
        if not key(name) or key(name) not in remaining:
            return False
        remaining = remaining.split(key(name), 1)[1]
    return bool(names)


def venue_matches(printed, published):
    if not printed or not published:
        return False
    if key(printed) == key(published):
        return True
    if printed.lower().startswith('proc. ') and key(printed[6:]) == key(published):
        return True
    left, right = printed.split(), published.split()
    return len(left) == len(right) and all(
        key(a) == key(b) or ((a.endswith('.') or index == len(left) - 1)
                             and len(key(a)) >= 2 and key(b).startswith(key(a)))
        for index, (a, b) in enumerate(zip(left, right)))


def author_prefix(body, names):
    """Confirm complete surname spans after initials, in order, before the year or title."""
    prefix = re.sub(r'^\s*\[?\d+\]?\s*', '', body)
    for index, name in enumerate(names):
        if index:
            prefix = re.sub(r'^(?:,\s*(?:and\s+)?|\s+and\s+)', '', prefix)
        match = re.match(r'(?:[^\W\d_]\.\s*)+' + re.escape(name) + r'(?=[\s,.;]|$)',
                         prefix, re.I)
        if not match:
            return False
        prefix = prefix[match.end():]
    return bool(names) and bool(re.match(r'^[\s.,;(]*' + YEAR.pattern, prefix))


TAIL = re.compile(r'(?P<volume>\d+)(?:\((?P<issue>[^()]+)\))?[,; /]+'
                  r'(?P<pages>\d+\s*[-\u2013]\s*\d+)(?:\s*/\s*\d{4})?\.?$')


def surname_evidence(prefix, authors):
    """Require one delimited, initialled printed name per provider surname."""
    parts = re.split(r',\s*(?:a\s*n\s*d\s+)?|\s+a\s*n\s*d\s+', prefix.strip(' .,'))
    if not authors or len(parts) != len(authors):
        return False
    for part, name in zip(parts, authors):
        match = re.fullmatch(r'(?:[^\W\d_]\.\s*[-‐‑]?\s*)+([^.,]+)', part)
        if not match or not key(name) or key(match[1]) != key(name):
            return False
    return True


def folded(value):
    return ''.join(c for c in unicodedata.normalize('NFD', key(value))
                   if not unicodedata.combining(c))


SPELLINGS = {
    'modelling': 'modeling', 'optimisation': 'optimization',
    'characterisation': 'characterization', 'aluminium': 'aluminum',
    'behaviour': 'behavior', 'hybridisation': 'hybridization',
    'normalisation': 'normalization', 'fibre': 'fiber', 'tyre': 'tire',
    'centre': 'center', 'optimised': 'optimized', 'analysing': 'analyzing',
}


def title_words(value):
    words = re.findall(r'\w+|[+-]', value.casefold())
    return [SPELLINGS.get(word, word) for word in words]


def printed_families(prefix, names, families):
    """Allow expanded family prefixes only when their initials are printed."""
    if not names or len(names) != len(families) or not surname_evidence(prefix, names):
        return False
    parts = re.split(r',\s*(?:and\s+)?|\s+and\s+', prefix.strip(' .,'))
    if len(parts) != len(names):
        return False
    for part, name, family in zip(parts, names, families):
        if folded(name) == folded(family):
            continue
        words = re.split(r'[\s-]+', family.strip())
        initials = re.findall(r'([^\W\d_])\.', part)
        if (len(words) < 2 or not all(words) or len(initials) < len(words)
                or folded(words[-1]) != folded(name)
                or folded(''.join(initials[1:]))[-len(words) + 1:] != folded(
                    ''.join(word[0] for word in words[:-1]))):
            return False
    return True


JOURNAL_NAMES = {
    'International Journal of Vehicle Structures and Systems': (
        'Int J Vehicle Structures & Systems', 'Int J Veh Struct Syst'),
    'Journal of Sol-Gel Science and Technology': ('J Solgel Sci & Tech',),
    'IEEE Transactions on Vehicular Technology': ('IEEE Trans Veh Tech', 'IEEE Trans Vehicular Tech'),
    'IEEE Transactions on Industrial Electronics': ('IEEE Trans Ind Electron',),
    'Journal of Global Optimization': ('J Global Optim',),
    'Journal of Manufacturing Processes': ('J Manuf Processes', 'J Manuf Process'),
    'Materials & Design': ('Mat Design',),
    'International Journal of Crashworthiness': ('Int J Crashworthiness',),
    'Applied Thermal Engineering': ('Applied Thermal Engg',),
    'Energy Conversion and Management': ('Energy Convers Manag',),
    'Mechanical Systems and Signal Processing': ('Mech Syst Signal Process',),
}


def expanded_venue(printed, published, *, corroborated=False):
    """Match every content word in order, including part and series labels."""
    forms = {
        'journal': 'j', 'international': 'int', 'engineering': 'engg', 'science': 'sci',
        'sciences': 'sci', 'technology': 'tech', 'materials': 'mat', 'transactions': 'trans',
        'research': 'res', 'composites': 'compos', 'chemistry': 'chem',
        'mechanical': 'mech', 'dynamics': 'dyn', 'university': 'univ',
        'proceedings': 'proc', 'conference': 'conf', 'systems': 'syst',
        'vehicle': 'veh', 'polymer': 'polym', 'polymers': 'polym',
        'environment': 'environ', 'natural': 'nat', 'applications': 'appl',
        'society': 'soc', 'manufacturing': 'mfg', 'electronics': 'elect',
        'mathematics': 'math', 'structures': 'struct', 'advances': 'adv',
    }
    words = re.findall(r'\w+', html.unescape(published).casefold())
    remaining = {key(printed)}
    if not key(printed) or len(words) < 2 or len(words) > 60:
        return False
    for word in words:
        alternatives = {word}
        if word in forms:
            alternatives.add(forms[word])
        if word in JOURNAL_TERM_ABBREVIATIONS:
            alternatives.add(key(JOURNAL_TERM_ABBREVIATIONS[word]))
        if corroborated:
            alternatives.update(CORROBORATED_FORMS.get(word, ()))
        if word in ('of', 'the', 'and'):
            alternatives.add('')
        remaining = {s[len(a):] for s in remaining for a in alternatives if s.startswith(a)}
        if not remaining:
            return False
    return '' in remaining


def journal_alias(printed, published):
    """Compare whole tokens, retaining series letters and subject qualifiers."""
    aliases = {'j': 'journal', 'engg': 'engineering', 'int': 'international',
               'sci': 'science', 'tech': 'technology', 'mat': 'materials',
               'trans': 'transactions', 'res': 'research', 'adv': 'advanced',
               'mfg': 'manufacturing', 'veh': 'vehicle', 'manuf': 'manufacturing',
               'appl': 'applied', 'mech': 'mechanical', 'struct': 'structures',
               'mater': 'materials', 'syst': 'systems', 'math': 'mathematics'}

    def tokens(value):
        return re.findall(r'\w+', html.unescape(value or '').lower().replace('&', ' and '))

    if any(key(published) == key(name) and key(printed) == key(short)
           for name, short in JOURNAL_ABBREVIATIONS.items()):
        return True
    for name, forms in JOURNAL_NAMES.items():
        if key(published) == key(name) and key(printed) in {key(form) for form in forms}:
            return True
    left, right = tokens(printed), tokens(published)
    if right[:1] == ['the'] and left[:1] != ['the']:
        right = right[1:]
    for i, token in enumerate(left):
        if token == 'j' and right[i:i + 2] == ['journal', 'of'] and left[i + 1:i + 2] != ['of']:
            left.insert(i + 1, 'of')
    if expanded_venue(printed, published):
        return True
    return len(left) == len(right) >= 2 and all(
        a == b or aliases.get(a) == b for a, b in zip(left, right))


def volume_equivalent(left, right):
    return (bool(re.fullmatch(r'[0-9]+', left)) and bool(re.fullmatch(r'[0-9]+', right))
            and left.lstrip('0') == right.lstrip('0'))


def title_check(body, fields, work):
    published = html.unescape((work.get('title') or [''])[0])
    plain = re.sub(r'</?(?:i|b|em|strong|italic|bold|sub|sup|scp)>', '', published, flags=re.I)
    plain = re.sub(r'\s+', ' ', plain).strip()
    subtitle = html.unescape((work.get('subtitle') or [''])[0])
    if subtitle and not key(plain).endswith(key(subtitle)):
        plain += ': ' + subtitle
    printed = fields.get('title') or ''
    if (len(key(printed)) >= 15 and title_words(printed) == title_words(plain)
            and key(body).count(key(printed)) == 1):
        return printed, 'equivalent' if printed != plain else 'matched'
    if (':' in printed and key(plain) and key(printed).startswith(key(plain)) and key(printed) != key(plain)
            and fields.get('venue') and key(printed) + key(fields['venue']) in key(body)):
        return plain, 'unresolved'
    if len(key(plain)) >= 8 and key(body).count(key(plain)) == 1:
        return plain, 'matched'
    return plain, 'unresolved'


def author_check(body, fields, authors, year):
    names = fields.get('authors') or []
    if not authors or not all(authors):
        return 'unresolved'
    if year:
        prefix = body[:year.start()].strip(' .,')
        if len(names) == len(authors) and author_prefix(body, names):
            parts = re.split(r',\s*(?:and\s+)?|\s+and\s+', prefix)
            if len(parts) == len(names) and all(
                    key(family) == key(name) or (
                        re.fullmatch(re.escape(name) + r'(?:\s+[^\W\d_]\.)+', family, re.I)
                        and key(family) == key(name + part[:-len(name)]))
                    for name, family, part in zip(names, authors, parts)):
                if any(key(name) != key(family) for name, family in zip(names, authors)):
                    return 'equivalent'
        shortened = re.fullmatch(r'(.+?)[,\s]+et\.?\s+al', prefix, re.I)
        if shortened:
            printed = re.sub(r'(?<=\w)\.\.(?=\s)', '.', shortened[1])
            if (0 < len(names) < len(authors)
                    and printed_families(printed, names, authors[:len(names)])):
                return 'equivalent'
    if year and printed_families(body[:year.start()], names, authors):
        return 'matched' if list(map(key, names)) == list(map(key, authors)) else 'equivalent'
    if year and surname_evidence(body[:year.start()], authors):
        return 'recoverable'
    if ordered_names(authors, body):
        return 'partial'
    return 'unresolved'


def supported_identity(body, fields, work):
    """Require independent venue and locator evidence for a single equivalent field."""
    tail = literal_tail(body, fields)
    if work.get('type') != 'journal-article' or not tail or not tail['anchored']:
        return False
    venue = fields.get('venue')
    title = fields.get('title')
    if not title or not venue or key(title) + key(venue) not in key(body):
        return False
    registered = html.unescape((work.get('container-title') or [''])[0])
    if not (venue_matches(venue, registered) or journal_alias(venue, registered)):
        return False
    pages = re.fullmatch(r'(\d+)[-\u2013](\d+)', tail['pages'])
    if not pages or int(pages[1]) >= int(pages[2]):
        return False
    for k in ('volume', 'issue', 'pages'):
        expected = str(work.get('page' if k == 'pages' else k) or '')
        if (tail[k] or '') != (fields.get(k) or '') or (tail[k] or '') != expected:
            return False
    return True


def spelling_key(title):
    """Keep numbers and symbols while joining words fragmented in PDF text."""
    text = unicodedata.normalize('NFKC', title).casefold().replace('\u2013', '-')
    text = re.sub(r'\w+', lambda m: SPELLINGS.get(m[0], m[0]), text)
    return re.sub(r'\s+', '', text)


def check_identity(body, fields, work, doi, decisions):
    title, decisions['title'] = title_check(body, fields, work)
    year = YEAR.search(body)
    families = [a.get('family') for a in work.get('author') or []]
    decisions['authors'] = author_check(body, fields, families, year)
    dates = {str(work_year({k: work.get(k) or {}}))
             for k in ('published', 'published-print', 'published-online', 'issued')}
    dates.discard('None')
    if not dates:
        approved = (work.get('approved') or {}).get('date-parts', [[]])
        if approved and approved[0]:
            dates.add(str(approved[0][0]))
    year_ok = bool(year and year.group() in dates and fields.get('year') == year.group())
    decisions['year'] = 'matched' if year_ok else 'unresolved'
    present = decisions['title'] != 'unresolved'
    author_ok = decisions['authors'] != 'unresolved'
    if (work.get('DOI') or '').casefold() != doi.casefold():
        return 'conflict', 'Provider returned another DOI'
    if (year_ok and present != author_ok and supported_identity(body, fields, work)):
        printed = fields['title']
        if (not present and decisions['authors'] in ('matched', 'equivalent')
                and len(key(printed)) >= 15 and spelling_key(printed) == spelling_key(title)
                and re.findall(r'\d+', printed) == re.findall(r'\d+', title)
                and key(body).count(key(printed)) == 1):
            decisions['title'] = 'equivalent'
            title = printed
            present = True
        elif (not author_ok and families and all(families)
              and list(map(folded, fields.get('authors') or [])) == list(map(folded, families))
              and author_prefix(body, fields['authors'])):
            decisions['authors'] = 'equivalent'
            author_ok = True
    if not present and title and fields.get('title'):
        similarity = SequenceMatcher(None, key(title), key(fields['title'])).ratio()
        if similarity < .7 and ((families and not author_ok) or (dates and year and not year_ok)):
            return 'conflict', 'DOI title and author or year conflict'
    if not (present and author_ok and year_ok):
        if present and key(fields.get('title')) != key(title):
            decisions['title'] = 'unresolved'
        return 'uncertain', 'Insufficient matching title, author and year evidence'
    if key(fields.get('title')) != key(title):
        fields['title'] = title
    if decisions['authors'] == 'recoverable':
        fields['authors'] = families
        decisions['authors'] = 'matched'
    if decisions['authors'] == 'partial':
        return 'matched', 'Check author list'
    return 'matched', None


def check_venue(body, fields, work):
    published = html.unescape((work.get('container-title') or [''])[0])
    printed = fields.get('venue')
    if work.get('type') == 'book-chapter' and printed and any(
            key(printed) == key(name) for name in work.get('container-title') or []):
        return 'matched'
    if not published:
        return 'unavailable'
    if venue_matches(printed, published):
        return 'matched'
    title = key(fields.get('title'))
    if not title or title not in key(body):
        return 'unresolved'
    after = key(body).split(title, 1)[1]
    if key(published) and after.startswith(key(published)):
        fields['venue'] = published
        return 'matched'
    if printed and after.startswith(key(printed)) and journal_alias(printed, published):
        return 'equivalent'
    return 'unresolved'


LITERAL_TAIL = re.compile(
    r'[,;]\s*(?:vol(?:ume)?\.?\s*)?(?P<volume>\d(?: *\d){0,6})\s*'
    r'(?:\((?P<issue>[^()]+)\)|,\s*(?:no\.?|issue)\s*(?P<issue_label>\d+))?\s*[,;:.]\s*'
    r'(?:art(?:icle)?\.?\s*no\.?\s*|pp?\.\s*)?'
    r'(?P<pages>\d(?: *\d){0,11}(?:\s*[-\u2013]\s*\d(?: *\d){0,11})?)\.?$', re.I)


def literal_tail(body, fields):
    match = LITERAL_TAIL.search(body)
    if not match:
        return None
    values = match.groupdict()
    label = values.pop('issue_label')
    values['issue'] = values['issue'] or label
    for name in ('volume', 'pages'):
        values[name] = values[name].replace(' ', '')
    venue = key(fields.get('venue'))
    values['anchored'] = bool(venue and key(body[:match.start()]).endswith(venue))
    return values


CORROBORATED_FORMS = {
    'systems': ('sys',), 'system': ('syst', 'sys'), 'material': ('mater', 'mat'),
    'materials': ('mater',), 'engineering': ('eng',), 'measurement': ('meas',),
    'dynamic': ('dyn',), 'dynamics': ('dynam',), 'vibration': ('vib',),
    'technologies': ('technol',), 'technology': ('technol',),
    'intelligent': ('intell',), 'characterization': ('charact',),
    'minerals': ('miner',), 'industrial': ('ind',), 'industry': ('ind',),
    'mechanics': ('mech',), 'mechanical': ('mech',), 'design': ('des',),
    'electrical': ('electr',), 'electronics': ('electron',), 'transportation': ('transp',),
}


def registered_short_title(venue, published, work):
    """Require an actual provider alias and retain any series designator."""
    forms = work.get('short-container-title')
    if not isinstance(forms, list) or len(key(venue)) < 6:
        return False
    if not any(isinstance(s, str) and key(html.unescape(s)) == key(venue) for s in forms):
        return False
    tags = re.findall(r'\b(?:part|series|section)\s+(\w+)', published, re.I)
    tokens = re.findall(r'\w+', venue.casefold())
    return all(tag.casefold() in tokens for tag in tags)


def event_name_matches(fields, work):
    """Compare the full event name, retaining edition numbers and subject words."""
    printed = fields.get('venue') or ''
    event = html.unescape((work.get('container-title') or [''])[0])
    year = fields.get('year')
    if not year or not event.startswith(year + ' '):
        return False
    for field, name in (('volume', 'volume'), ('issue', 'issue'), ('pages', 'page')):
        if fields.get(field) and work.get(name) and fields[field] != str(work[name]):
            return False
    event = event[len(year):].strip()
    if not re.search(r'\b(conference|congress|workshop|symposium)\b', event, re.I):
        return False
    acronym = re.search(r'\s+\(([A-Z]{3,12})\)$', event)
    if acronym:
        event = event[:acronym.start()]
        initials = ''.join(w[0] for w in re.findall(r'\b[A-Z][A-Za-z]+\b', event))
        if initials != acronym[1]:
            return False
    printed = re.sub(r'^Proc(?:eedings)?\.?\s+', '', printed, flags=re.I)
    event = re.sub(r'\s+on\s+', ' ', event, flags=re.I)
    printed = re.sub(r'\s+on\s+', ' ', printed, flags=re.I)
    return expanded_venue(printed, event, corroborated=True)


def proceedings_series(venue, published):
    """Require both the printed part letter and the complete journal subtitle."""
    long = re.fullmatch(r'Proceedings of the Institution of Mechanical Engineers,\s*'
                        r'Part\s+([A-Z]):\s*(Journal of .+)', published, re.I)
    short = re.fullmatch(r'Proc\.\s*IMechE[,:]\s*(?:Part\s+)?([A-Z])[,:]\s*(.+)', venue, re.I)
    return bool(long and short and long[1].lower() == short[1].lower()
                and expanded_venue(short[2], long[2], corroborated=True))


def supported_abbreviation(body, fields, work):
    """Require a matched journal, printed boundaries and an exact locator tuple."""
    tail = literal_tail(body, fields)
    if not tail or not tail['anchored'] or not tail['volume'] or not fields.get('title'):
        return False
    if key(fields['title']) + key(fields['venue']) not in key(body):
        return False
    for name, expected in [('volume', work.get('volume')), ('issue', work.get('issue')),
                           ('pages', work.get('page') or work.get('article-number'))]:
        if name == 'issue' and not tail[name] and not fields.get(name):
            continue
        if (tail[name] or '') != (fields.get(name) or '') or (tail[name] or '') != str(expected or ''):
            return False

    def words(value):
        return [s for s in re.findall(r'[^\W_]+', html.unescape(value).casefold())
                if s not in ('of', 'the', 'and', 'for', 'in', 'on')]

    published = (work.get('container-title') or [''])[0] or ''
    if (registered_short_title(fields['venue'], published, work)
            or proceedings_series(fields['venue'], published)):
        return True
    if expanded_venue(fields['venue'], published, corroborated=True):
        return True
    left = words(fields['venue'])
    right = words(published)
    return len(left) == len(right) >= 2 and all(
        a == b or (a == 'j' and b == 'journal') or
        (len(a) >= 3 and a.isalpha() and b.isalpha() and b.startswith(a))
        for a, b in zip(left, right))


def issue_omitted(body, fields):
    """A provider-only issue can also be absent from a pages-only citation."""
    if fields.get('issue') or not fields.get('venue'):
        return False
    suffix = re.search(r',\s*\d+(?:[-\u2013]\d+)?\.?$', body)
    return bool(suffix and key(body[:suffix.start()]).endswith(key(fields['venue'])))


def abbreviated_range(printed, published):
    """Only expand the provider's abbreviated endpoint within the same range."""
    full = re.fullmatch(r'([1-9]\d{0,8})-([1-9]\d{0,8})', printed)
    short = re.fullmatch(r'([1-9]\d{0,8})-(\d{1,8})', published)
    if not full or not short or full[1] != short[1] or len(short[2]) >= len(full[1]):
        return False
    return (int(full[1]) < int(full[2])
            and full[1][:-len(short[2])] + short[2] == full[2])


def compare_number(name, fields, tail, work):
    """Use only the corresponding printed span to resolve provider differences."""
    expected = str(work.get('page' if name == 'pages' else name) or '').strip().replace('\u2013', '-')
    observed = (fields.get(name) or '').replace('\u2013', '-')
    literal = (tail[name] or '').replace('\u2013', '-') if tail else ''
    if name == 'issue' and tail and tail['anchored'] and not literal:
        return 'unresolved' if observed else 'omitted'
    if literal and literal != observed:
        if literal == expected or (tail['anchored'] and not expected and not observed
                                    and name == 'issue'):
            fields[name] = literal
            observed = literal
        else:
            return 'unresolved'
    if not expected:
        return 'printed' if literal else 'unavailable'
    if observed == expected:
        return 'matched'
    if (name == 'pages' and observed == literal and tail and tail['anchored']
            and abbreviated_range(observed, expected)):
        return 'equivalent'
    if name == 'volume' and observed == literal and volume_equivalent(expected, observed):
        return 'equivalent'
    return 'unresolved'


def check_metadata(body, fields, work, reasons, decisions, matched, layout=None):
    # Compare even on uncertain identity, but do not import tentative provider text.
    candidate = fields if matched else fields.copy()
    decisions['venue'] = check_venue(body, candidate, work)
    if (matched and decisions['venue'] == 'unresolved' and layout
            and layout['kind'] in ('journal', 'article')):
        literal = layout['fields']
        # The parser may absorb the volume into a venue or drop its first word.
        venue = literal['journal']
        published = (work.get('container-title') or [''])[0]
        if (key(literal['title']) == key(fields.get('title'))
                and key(literal['title']) + key(venue) in key(body)
                and journal_alias(venue, published)):
            fields['venue'] = venue
            decisions['venue'] = 'equivalent'
    if candidate.get('venue') != fields.get('venue'):
        decisions['venue'] = 'unresolved'
    if (decisions['venue'] == 'unresolved'
            and work.get('type') in ('journal-article', 'proceedings-article')):
        if (matched and work['type'] == 'journal-article' and not reasons
                and supported_abbreviation(body, fields, work)):
            decisions['venue'] = 'equivalent'
        elif (matched and work['type'] == 'proceedings-article' and not reasons
              and key(fields.get('title')) + key(fields.get('venue')) in key(body)
              and event_name_matches(fields, work)):
            decisions['venue'] = 'equivalent'
        else:
            reasons.append('Check publication venue')
    if work.get('type') == 'journal-article':
        tail = literal_tail(body, fields)
        # For uncertain identity, retain only complete, independently printed tuples.
        corroborated = (tail and tail['anchored'] and decisions['title'] == 'matched'
                        and tail['volume'] == work.get('volume')
                        and (tail['issue'] or '') == (work.get('issue') or '')
                        and tail['pages'] == work.get('page'))
        numbers = fields if matched or corroborated else fields.copy()
        if tail and tail['anchored'] and not tail['issue'] and fields.get('issue'):
            if (not work.get('issue') and tail['volume'] == work.get('volume')
                    and tail['pages'] == work.get('page')):
                numbers['issue'] = None
        for name in ('volume', 'issue', 'pages'):
            if name == 'issue' and not tail and issue_omitted(body, fields):
                decisions[name] = 'omitted'
                continue
            decisions[name] = compare_number(name, numbers, tail, work)
            if numbers.get(name) != fields.get(name):
                decisions[name] = 'unresolved'
            if decisions[name] == 'unresolved':
                reasons.append('Check ' + name)


def local_checks(body, fields, year, reasons, decisions):
    venue = fields.get('venue')
    kind = printed_source(body, fields)
    warning = '' if kind else source_warning(body)
    if kind:
        decisions['source_type'] = kind
    adjacent = bool(venue and key(fields.get('title')) + key(venue) in key(body))
    if warning and not adjacent:
        reasons.append('Unconfirmed title and venue boundary')
        decisions['title'] = decisions['venue'] = 'unresolved'
    elif adjacent:
        decisions['title'] = decisions['venue'] = 'printed'
    names = fields.get('authors') or []
    if year and surname_evidence(body[:year.start()], names):
        decisions['authors'] = 'printed'
    else:
        decisions['authors'] = 'unresolved'
        reasons.append('Unconfirmed author boundary')

    tail = literal_tail(body, fields)
    if not tail and venue:
        legacy = TAIL.search(body)
        if legacy and key(body[:legacy.start()]).endswith(key(venue)):
            tail = dict(legacy.groupdict(), anchored=True)
    if tail and tail['anchored'] and re.fullmatch(r'[0-9]{1,7}[-\u2013][0-9]{1,7}', tail['pages']):
        start, end = re.split(r'[-\u2013]', tail['pages'])
        if int(start) >= int(end):
            reasons.append('Check pages')
            decisions['pages'] = 'unresolved'
            return
        for name in ('volume', 'issue', 'pages'):
            value = tail[name]
            if value and not fields.get(name):
                fields[name] = value
            if (value or '').replace('\u2013', '-') != (fields.get(name) or '').replace('\u2013', '-'):
                reasons.append('Check ' + name)
                decisions[name] = 'unresolved'
            else:
                decisions[name] = 'printed' if value else 'omitted'
    elif warning:
        decisions['source'] = 'needs review'
        reasons.append(warning)
    else:
        decisions['source'] = 'printed'


def proceedings_range(body, fields):
    venue = fields.get('venue') or ''
    title = fields.get('title') or ''
    pages = fields.get('pages') or ''
    if (fields.get('volume') or fields.get('issue') or ',' in title
            or not re.match(r'Proc(?:eedings\b|\.)', venue, re.I)
            or not re.search(r'\b(?:conf|conference|symp|symposium|congress|meeting|workshop)\b', venue, re.I)):
        return False
    span = re.fullmatch(r'(\d+)[-\u2013](\d+)', pages)
    if not span or int(span[1]) >= int(span[2]):
        return False
    pattern = (re.escape(fields.get('year') or '') + r'\.\s+' + re.escape(title)
               + r',\s+' + re.escape(venue) + r'\.?(?:,\s+[^\W\d_][^\d,;]*){0,2},\s+'
               + span[1] + r'[-\u2013]' + span[2] + r'\.?$')
    return len(YEAR.findall(body)) == 1 and bool(re.search(pattern, body))


def printed_source(body, fields):
    """Recognize a complete non-journal suffix without inventing a location."""
    title = fields.get('title') or ''
    year = fields.get('year') or ''
    venue = fields.get('venue') or ''
    if proceedings_range(body, fields):
        return 'conference'
    stem = re.escape(year) + r'\.\s+' + re.escape(title) + r',\s+'
    simple = (year and title and ',' not in title and len(YEAR.findall(body)) == 1
              and not any(fields.get(k) for k in ('pages', 'issue', 'volume')))
    place = r'[^\W\d_][^\d,;:]*'
    if simple and re.search(r'\b(?:conf|conference|symp|symposium|congress|workshop)\b', venue, re.I):
        # A comma in the extracted event can hide the first of two locations.
        places = r'{2}' if ',' in venue else r'{1,2}'
        if (re.match(r'Proc(?:eedings\b|\.)', venue, re.I)
                and re.search(stem + re.escape(venue) + r'\.?(?:,\s+' + place + ')' + places + '$', body)):
            return 'conference'
    if simple and not venue:
        publisher = (r'(?:Springer|McGraw[- ]Hill|Academic Press|Prentice[- ]Hall|CRC Press|'
                     r'(?:John )?Wiley(?: & Sons)?|Elsevier|Butterworth[- ]Heinemann|'
                     r'Cambridge University Press|Oxford University Press)')
        if re.search(stem + publisher + r'(?:,\s+' + place + r'){0,2}\.?$', body, re.I):
            return 'book'
        if re.search(stem + r'(?:Ph\.?D\.?|Masters?|M\.?Sc\.?)\s+(?:Thesis|Dissertation),\s+'
                     r'[^,\d]*University[^,\d]*(?:,\s+' + place + r')?$', body, re.I):
            return 'thesis'
        if re.search(stem + r'(?:US|UK|EP|IN)\s+Patent\s+(?:No\.\s*)?\d{6,10}(?:[AB]\d)?\.?$',
                     body, re.I):
            return 'patent'
        if re.search(stem + r'(?:Technical\s+)?Report\s+(?:No\.\s*)?[A-Z]+-\d+(?:-\d+)*, '
                     r'[^,\d]*(?:Institute|University|Department|Agency)\b[^,\d]*$', body):
            return 'report'
    return None


def source_warning(body):
    for pattern, label in ((r'\bpatent\b', 'patent identifier'), (r'\breport\b', 'report number'),
                           (r'\b(?:ISO|ASTM|standard)\b', 'standard identifier'),
                           (r'https?://|www\.', 'website address'), (r'\bmanual\b', 'manual edition'),
                           (r'\bthesis\b', 'thesis institution'), (r'\bchapter\b', 'chapter and publisher')):
        if re.search(pattern, body, re.I):
            return 'Check ' + label
    return 'Check publication type or locator'


def source_check(body, fields):
    return '' if printed_source(body, fields) else source_warning(body)


def applicability(body, fields, decisions, work):
    """Only treat an empty field as optional with positive structural evidence."""
    kind = decisions.get('source_type')
    if decisions['doi'] == 'matched' and work:
        kind = work.get('type')
    numbered = re.search(r'\b(?:vol(?:ume)?|issue|no)\.?\s*\d|\d\s*[(\[]', body, re.I)
    status = {}
    for name in ('authors', 'year', 'title', 'venue', 'volume', 'issue', 'pages', 'doi'):
        if fields.get(name):
            status[name] = 'present'
        elif name == 'doi' and decisions['doi'] == 'no_doi':
            status[name] = 'optional'
        elif name == 'issue' and decisions[name] == 'omitted':
            status[name] = 'optional'
        elif decisions.get('source_type') in ('patent', 'report', 'thesis', 'book') and name in (
                'volume', 'issue', 'pages'):
            status[name] = 'not_applicable'
        elif (kind in ('conference', 'book-chapter', 'proceedings-article')
              and name in ('volume', 'issue') and not numbered and not (work or {}).get(name)):
            status[name] = 'not_applicable'
        elif name in ('authors', 'year', 'title'):
            status[name] = 'missing_required'
        elif decisions.get(name) == 'unresolved':
            status[name] = 'unresolved'
        else:
            status[name] = 'unknown'
    return status


def reconcile(text, extracted, work=None, *, layout=None):
    """Resolve printed fields only. An absent DOI never initiates a title search."""
    fields = dict(extracted)
    fields.pop('article_number', None)
    reasons = []
    decisions = {}
    token = find_doi(text)
    doi = token.identifier if token else None
    body = text[:token.start].rstrip().removesuffix(',').rstrip() if token else text
    status = 'unavailable' if token else 'no_doi'
    if token and not doi:
        reasons.append('Malformed DOI')
    if doi:
        fields['doi'] = doi
        if find_doi(text[token.end:]):
            reasons.append('Multiple DOI candidates')
    elif fields.get('doi'):
        reasons.append('Unconfirmed DOI')
    locator = re.search(r',\s*(0\d+)\.?$', body)
    if locator and fields.get('pages') and fields['pages'].isdigit():
        if locator[1].lstrip('0') == fields['pages'].lstrip('0'):
            fields['pages'] = locator[1]
    split = re.search(r'(?<=\.)\s+([12](?:\s*\d){3})\.\s+', body)
    if split and not YEAR.search(body):
        candidate = re.sub(r'\s+', '', split[1])
        repaired = body[:split.start(1)] + candidate + body[split.end(1):]
        if (YEAR.fullmatch(candidate) and fields.get('year') in (None, '', candidate)
                and author_prefix(repaired, fields.get('authors') or [])
                and fields.get('title') and key(body[split.end():]).startswith(key(fields['title']))):
            body = repaired
    year = YEAR.search(body)
    if not year:
        reasons.append('Missing year')
    elif len(YEAR.findall(body)) == 1:
        fields['year'] = year.group()
    elif fields.get('year') != year.group():
        reasons.append('Ambiguous year')

    if doi and not work and not find_doi(text[token.end:]):
        reasons.append('DOI metadata unavailable')
    if doi and work:
        status, warning = check_identity(body, fields, work, doi, decisions)
        if warning:
            reasons.append(warning)
        if status != 'conflict':
            check_metadata(body, fields, work, reasons, decisions, status == 'matched', layout)

    if not fields.get('title') or key(fields['title']) not in key(body):
        reasons.append('Check title')
    if decisions.get('authors') != 'equivalent' and not ordered_names(fields.get('authors') or [], body):
        reasons.append('Check author names')
    if not doi:
        local_checks(body, fields, year, reasons, decisions)
    if fields.get('pages') and fields['pages'].strip().isdigit():
        tail = literal_tail(body, fields)
        if (status == 'matched' and str(work.get('article-number')) == fields['pages']
                and tail and tail['pages'] == fields['pages'] and work.get('type') == 'journal-article'):
            fields['article_number'] = fields['pages']
            decisions['locator'] = 'article_number'
        elif (status == 'matched' and tail and tail['pages'] == fields['pages']
              and str(work.get('page')) == fields['pages'] and not work.get('article-number')):
            decisions['locator'] = 'page'
        else:
            decisions['locator'] = 'unresolved'
            reasons.append('Check page versus article number')
    if not reasons:
        venue = fields.get('venue') or ''
        title = fields['title']
        chapter = layout and layout['kind'] == 'book-chapter'
        if venue and not chapter and (venue.startswith('/') or key(title) + key(venue) not in key(body)
                      or re.search(r',\s*(?:i\s*nt|j|proc)\.?$', title, re.I)):
            reasons.append('Check title and venue boundary')
        tail = TAIL.search(body)
        if (tail and tail['issue'] and venue and key(body[:tail.start()]).endswith(key(venue))
                and tail['volume'] == fields.get('volume') and tail['issue'] != fields.get('issue')):
            if not fields.get('issue') and not (work or {}).get('issue'):
                fields['issue'] = tail['issue']
            else:
                reasons.append('Check printed issue')
    decisions['doi'] = status
    for name in ('authors', 'year', 'title', 'venue', 'volume', 'issue', 'pages'):
        decisions.setdefault(name, 'extracted' if fields.get(name) else 'absent')
    for reason, names in (
            ('Check title and venue boundary', ('title', 'venue')),
            ('Check title', ('title',)), ('Check author names', ('authors',)),
            ('Missing year', ('year',)), ('Ambiguous year', ('year',)),
            ('Check printed issue', ('issue',))):
        if reason in reasons:
            for name in names:
                decisions[name] = 'unresolved'
    return {'fields': fields, 'doi_status': status, 'review': reasons, 'decisions': decisions,
            'applicability': applicability(body, fields, decisions, work),
            'recovered_fields': [k for k, v in fields.items() if extracted.get(k) != v]}
