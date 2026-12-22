"""Read-only field reconciliation for GROBID, DOI metadata and local evidence."""
import html
import re
import unicodedata
from difflib import SequenceMatcher

from .check import YEAR
from .crossref_verify import work_year
from .doi import find_doi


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
        match = re.fullmatch(r'(?:[^\W\d_]\.\s*)+([^.,]+)', part)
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

    for name, forms in JOURNAL_NAMES.items():
        if key(published) == key(name) and key(printed) in {key(form) for form in forms}:
            return True
    left, right = tokens(printed), tokens(published)
    if right[:1] == ['the'] and left[:1] != ['the']:
        right = right[1:]
    for i, token in enumerate(left):
        if token == 'j' and right[i:i + 2] == ['journal', 'of'] and left[i + 1:i + 2] != ['of']:
            left.insert(i + 1, 'of')
    return len(left) == len(right) >= 2 and all(
        a == b or aliases.get(a) == b for a, b in zip(left, right))


def volume_equivalent(left, right):
    return (bool(re.fullmatch(r'[0-9]+', left)) and bool(re.fullmatch(r'[0-9]+', right))
            and left.lstrip('0') == right.lstrip('0'))


def journal_evidence(body, fields, work):
    tail = TAIL.search(body)
    if not tail and work.get('article-number'):
        tail = re.search(r'(?P<volume>\d+)(?:\((?P<issue>[^()]+)\))?[,;]\s*'
                         r'(?P<pages>\d+)\.?$', body)
    if not tail or work.get('type') != 'journal-article':
        return False
    if not author_prefix(body, fields.get('authors') or []):
        return False
    prefix = ''.join(key(fields.get(k)) for k in ('year', 'title', 'venue'))
    if not fields.get('venue') or not key(body[:tail.start()]).endswith(prefix):
        return False
    for k in ('volume', 'issue', 'pages'):
        expected = str(work.get('page' if k == 'pages' else k) or '')
        if k == 'pages' and tail[k].isdigit():
            expected = str(work.get('article-number') or '')
        if k == 'volume' and tail[k] == fields.get(k) and volume_equivalent(expected, tail[k]):
            continue
        if k == 'pages' and not expected and not work.get('article-number'):
            span = re.fullmatch(r'([0-9]{1,7})[-\u2013]([0-9]{1,7})', tail[k])
            if (span and int(span[1]) < int(span[2]) and fields.get(k) == tail[k]
                    and work.get('issue') and tail['issue'] and work.get('volume')):
                continue
        if k == 'issue' and not tail[k] and not fields.get(k):
            continue  # IJVSS omits an unprinted issue.
        if not (expected.replace('\u2013', '-') == (tail[k] or '').replace('\u2013', '-')
                == (fields.get(k) or '').replace('\u2013', '-')):
            return False
    return True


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


def source_check(body, fields):
    """Return a type-specific warning, or an empty string for a verified structure."""
    title = fields.get('title') or ''
    year = fields.get('year') or ''
    venue = fields.get('venue') or ''
    if proceedings_range(body, fields):
        return ''
    stem = re.escape(year) + r'\.\s+' + re.escape(title) + r',\s+'
    simple = (year and title and ',' not in title and len(YEAR.findall(body)) == 1
              and not any(fields.get(k) for k in ('pages', 'issue', 'volume')))
    if simple and re.search(r'\b(?:conf|conference|symp|symposium|congress|workshop)\b', venue, re.I):
        place = r'[^\W\d_][^\d,;:]*'
        if (re.match(r'Proc(?:eedings\b|\.)', venue, re.I)
                and re.search(stem + re.escape(venue) + r'\.?,\s+' + place + ',\\s+' + place + '$', body)):
            return ''
    if simple and not venue:
        publisher = r'(?:Springer|McGraw-Hill|Academic Press|Prentice[- ]Hall|CRC Press|Wiley)'
        if re.search(stem + publisher + r',\s+[^\W\d_][^\d,;:]*$', body, re.I):
            return ''
        if re.search(stem + r'(?:Ph\.?D\.?|Masters?)\s+Thesis,\s+[^,]*University[^,]*\.?$', body, re.I):
            return ''
    for pattern, label in ((r'\bpatent\b', 'patent identifier'), (r'\breport\b', 'report number'),
                           (r'\b(?:ISO|ASTM|standard)\b', 'standard identifier'),
                           (r'https?://|www\.', 'website address'), (r'\bmanual\b', 'manual edition'),
                           (r'\bthesis\b', 'thesis institution'), (r'\bchapter\b', 'chapter and publisher')):
        if re.search(pattern, body, re.I):
            return 'Check ' + label
    return 'Check publication type or locator'


def reconcile(text, extracted, work=None):
    """Resolve printed fields only. An absent DOI never initiates a title search."""
    fields = dict(extracted)
    fields.pop('article_number', None)
    reasons = []
    token = find_doi(text)
    doi = token.identifier if token else None
    body = text[:token.start].rstrip() if token else text
    status = 'unavailable' if token else 'no_doi'
    if token and not doi:
        reasons.append('Malformed DOI')
    if doi:
        fields['doi'] = doi
        if find_doi(text[token.end:]):
            reasons.append('Multiple DOI candidates')
    elif fields.get('doi'):
        reasons.append('Unconfirmed DOI')
    numeric = re.search(r',\s*(\d[\d ]*)(?:\((\d+)\))?[,;:]\s*'
                        r'(\d[\d ]*)[-\u2013](\d[\d ]*)\.?$', body)
    if (numeric and fields.get('venue')
            and key(body[:numeric.start()]).endswith(key(fields['venue']))
            and any(' ' in (v or '').strip() for v in numeric.groups())):
        volume, issue, first, last = [(v or '').replace(' ', '') for v in numeric.groups()]
        pages = first + '-' + last
        if (len(first) <= 7 and len(last) <= 7 and int(first) <= int(last)
                and len(volume) <= 4 and work and doi
                and (work.get('DOI') or '').casefold() == doi.casefold()
                and str(work.get('volume')) == volume and str(work.get('issue') or '') == issue
                and str(work.get('page')).replace('\u2013', '-') == pages
                and key((work.get('title') or [''])[0]) == key(fields.get('title'))
                and fields.get('title')):
            fields.update(volume=volume, issue=issue or None, pages=pages)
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
        published = html.unescape((work.get('title') or [''])[0] or '')
        plain = re.sub(r'</?(?:i|b|em|strong|italic|bold|sub|sup)>', '', published, flags=re.I)
        if (plain != published and key(plain) == key(fields.get('title'))
                and journal_evidence(body, fields, work)):
            published = plain
        authors = [a.get('family') for a in work.get('author', []) if a.get('family')]
        pub_year = work_year(work)
        if not pub_year:
            pub_year = (work.get('approved') or {}).get('date-parts', [[None]])[0][0]
        title = key(published)
        present = len(title) >= 8 and key(body).count(title) == 1
        similarity = SequenceMatcher(None, title, key(fields.get('title'))).ratio()
        author_match = ordered_names(authors, body)
        printed_names = fields.get('authors') or []
        equivalent_names = (bool(authors) and list(map(folded, authors)) == list(map(folded, printed_names))
                            and author_prefix(body, printed_names) and journal_evidence(body, fields, work))
        author_match = author_match or equivalent_names
        if (year and len(YEAR.findall(body)) == 1 and fields.get('title')
                and journal_evidence(body, fields, work)
                and len(authors) == len(work.get('author') or [])):
            printed = fields['title']
            subtitle = (work.get('subtitle') or [''])[0]
            full = plain + (': ' + html.unescape(subtitle) if subtitle else '')
            # Preserve the printed spelling. Never replace it with the provider variant.
            if (len(key(printed)) >= 15 and key(body).count(key(printed)) == 1
                    and title_words(printed) == title_words(full)
                    and printed_families(body[:year.start()], printed_names, authors)):
                present = author_match = equivalent_names = True
                title = key(printed)
        if (present and author_match and year and len(YEAR.findall(body)) == 1
                and str(pub_year) != year.group() and journal_evidence(body, fields, work)):
            for source in ('published-print', 'published-online'):
                if str(work_year({source: work.get(source) or {}})) == year.group():
                    pub_year = year.group()
                    break
        year_match = pub_year and str(pub_year) in YEAR.findall(body)
        if (work.get('DOI') or '').casefold() != doi.casefold():
            status = 'conflict'
            reasons.append('Provider returned another DOI')
        elif not present and title and fields.get('title') and similarity < .7 and (
                (authors and not author_match) or (pub_year and year and not year_match)):
            status = 'conflict'
            reasons.append('DOI title and author or year conflict')
        elif not (present and author_match and year_match):
            status = 'uncertain'
            reasons.append('Insufficient matching title, author and year evidence')
        else:
            status = 'matched'
            if key(fields.get('title')) != title:
                fields['title'] = published
            if not equivalent_names and list(map(key, printed_names)) != list(map(key, authors)):
                if (author_prefix(body, authors)
                        or (year and surname_evidence(body[:year.start()], authors))):
                    fields['authors'] = authors
                else:
                    reasons.append('Check author list')
            if fields.get('year') != str(pub_year):
                reasons.append('Check publication year')
            venue = html.unescape((work.get('container-title') or [''])[0] or '')
            after = key(body).split(title, 1)[1]
            if venue and not venue_matches(fields.get('venue'), venue):
                if key(venue) and after.startswith(key(venue)):
                    fields['venue'] = venue
                elif (journal_alias(fields.get('venue'), venue)
                      and journal_evidence(body, fields, work)):
                    pass
                elif work.get('type') in ('journal-article', 'proceedings-article'):
                    reasons.append('Check publication venue')
            numeric = {'volume': 'volume', 'issue': 'issue', 'pages': 'page'}
            for field, source in (numeric.items() if work.get('type') == 'journal-article' else []):
                expected = str(work.get(source) or '').strip().replace('\u2013', '-')
                observed = (fields.get(field) or '').replace('\u2013', '-')
                if expected and observed != expected:
                    tail = TAIL.search(body)
                    if (field == 'volume' and volume_equivalent(expected, observed)
                            and journal_evidence(body, fields, work)):
                        continue
                    if field == 'issue' and not observed and journal_evidence(body, fields, work):
                        if tail and not tail['issue']:
                            continue
                    if tail and (tail[field] or '').replace('\u2013', '-') == expected:
                        fields[field] = expected
                    else:
                        reasons.append('Check ' + field)

    if not fields.get('title') or key(fields['title']) not in key(body):
        reasons.append('Check title')
    if not ordered_names(fields.get('authors') or [], body):
        reasons.append('Check author names')
    if not doi:
        venue = fields.get('venue')
        warning = source_check(body, fields)
        if warning and (not venue or key(fields.get('title')) + key(venue) not in key(body)):
            reasons.append('Unconfirmed title and venue boundary')
        if (not year or not author_prefix(body, fields.get('authors') or [])
                or re.search(r'\b[^\W\d_]\.\s+[^\W\d_]\.\s+', body[:year.start()])):
            reasons.append('Unconfirmed author boundary')
        tail = TAIL.search(body)
        if tail and venue and key(body[:tail.start()]).endswith(key(venue)):
            for field, value in tail.groupdict().items():
                if value and not fields.get(field):
                    fields[field] = value
                elif key(value) != key(fields.get(field)):
                    reasons.append('Check ' + field)
        elif warning:
            reasons.append(warning)
    if fields.get('pages') and fields['pages'].strip().isdigit():
        if (status == 'matched' and str(work.get('article-number')) == fields['pages']
                and journal_evidence(body, fields, work) and not reasons):
            fields['article_number'] = fields['pages']
        else:
            reasons.append('Check page versus article number')
    if not reasons:
        venue = fields.get('venue') or ''
        title = fields['title']
        if venue and (venue.startswith('/') or key(title) + key(venue) not in key(body)
                      or re.search(r',\s*(?:i\s*nt|j|proc)\.?$', title, re.I)):
            reasons.append('Check title and venue boundary')
        tail = TAIL.search(body)
        if (tail and tail['issue'] and venue and key(body[:tail.start()]).endswith(key(venue))
                and tail['volume'] == fields.get('volume') and tail['issue'] != fields.get('issue')):
            if not fields.get('issue') and not (work or {}).get('issue'):
                fields['issue'] = tail['issue']
            else:
                reasons.append('Check printed issue')
    return {'fields': fields, 'doi_status': status, 'review': reasons,
            'recovered_fields': [k for k, v in fields.items() if extracted.get(k) != v]}
