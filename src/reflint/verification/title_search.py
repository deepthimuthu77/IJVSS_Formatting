"""Check title-search candidates without inserting a DOI or editing a reference."""
import html
import re
import sqlite3
from contextlib import closing
from http.client import HTTPException
from urllib.parse import urlencode

from .crossref_verify import API, cached_request, work_year
from .reconcile import folded, journal_alias, key, surname_evidence, venue_matches


def query_title(row):
    fields = row['fields']
    title = (fields.get('title') or '').strip()
    if (row['doi_status'] == 'no_doi' and not fields.get('doi')
            and fields.get('authors') and fields.get('year') and 8 <= len(title) <= 300
            and not re.search(r'@|https?://|www\.|10\.\d{4,9}/', title, re.I)):
        return title
    return None


def search(title, cache):
    # Use full records so updated-by is available on every comparison.
    params = urlencode({'query.bibliographic': title, 'rows': 5})
    try:
        with closing(sqlite3.connect(cache, timeout=15)) as db:
            response = cached_request(db, 'candidate-full:' + title, API + '?' + params)
            return response['items']
    except (sqlite3.Error, OSError, HTTPException, ValueError, KeyError, TypeError):
        return None


def identity(fields, work):
    title = html.unescape((work.get('title') or [''])[0])
    authors = [a.get('family') for a in work.get('author') or []]
    dates = {str(work_year({k: work.get(k) or {}}))
             for k in ('issued', 'published', 'published-print', 'published-online')}
    return (re.fullmatch(r'10\.\d{4,9}/[^\s<>?#\\]+', work.get('DOI') or '') and key(title)
            and key(title) == key(fields['title'])
            and authors and all(authors) and fields['year'] in dates
            and list(map(folded, authors)) == list(map(folded, fields['authors'])))


def supported(text, fields, work):
    year = fields['year']
    prefix, _, body = text.partition(year)
    if not surname_evidence(prefix, fields['authors']) or text.count(year) != 1:
        return False
    venue = fields.get('venue')
    container = html.unescape((work.get('container-title') or [''])[0])
    if not venue or not (venue_matches(venue, container) or journal_alias(venue, container)):
        return False
    if not key(body).startswith(key(fields['title']) + key(venue)):
        return False
    article = str(work.get('article-number') or '')
    single = (article and article.isdigit() and article == fields.get('pages')
              and work.get('type') == 'journal-article' and not work.get('page'))
    single_page = (work.get('type') == 'journal-article' and str(work.get('page') or '').isdigit()
                   and str(work['page']) == fields.get('pages'))
    for field, name in (('volume', 'volume'), ('issue', 'issue'),
                        ('pages', 'article-number' if single else 'page')):
        value = fields.get(field)
        if value and value.replace('\u2013', '-') != str(work.get(name) or '').replace('\u2013', '-'):
            return False
    if work.get('type') not in ('journal-article', 'proceedings-article'):
        return False
    span = re.fullmatch(r'([0-9]{1,7})[-\u2013]([0-9]{1,7})', fields.get('pages') or '')
    if not single and not single_page and (not span or int(span[1]) >= int(span[2])):
        return False
    volume = fields.get('volume') or ''
    issue = fields.get('issue') or ''
    if issue and not volume:
        return False
    tail = re.escape(volume) + (r'\s*\(' + re.escape(issue) + r'\)' if issue else '')
    if volume:
        tail += r'\s*[,;:.]\s*'
    if single:
        tail += r'(?:art(?:icle)?\.?\s*no\.?\s*)?' + re.escape(article)
    elif single_page:
        tail += re.escape(str(work['page']))
    else:
        tail += span[1] + r'\s*[-\u2013]\s*' + span[2]
    suffix = re.search(r'[,;]\s*' + tail + r'[.,]?\s*$', body, re.I)
    return bool(suffix and key(body[:suffix.start()]) == key(fields['title']) + key(venue))


def supported_source(text, row, work):
    layout = row.get('layout', {})
    kind = layout.get('kind')
    fields = row['fields']
    if kind not in ('book', 'conference', 'thesis'):
        return supported(text, fields, work)
    printed = layout['fields']
    if (key(printed['title']) != key(fields['title']) or printed['year'] != fields['year']
            or text.count(fields['year']) != 1 or not surname_evidence(printed['authors'], fields['authors'])):
        return False
    if kind == 'book':
        if work.get('type') not in ('book', 'monograph', 'edited-book') or not printed.get('isbn'):
            return False
        isbn = re.split(r'ISBN(?:-1[03])?', printed['isbn'], flags=re.I)[-1]
        supplied = re.sub(r'[\s:-]', '', isbn.upper())
        choices = work.get('ISBN', [])
        if (not isinstance(choices, list) or not re.fullmatch(r'\d{9}[\dX]|\d{13}', supplied)
                or not any(re.sub(r'[\s-]', '', v.upper()) == supplied for v in choices)):
            return False
        return all(printed[k] == str(work.get(k)) for k in ('volume', 'issue') if k in printed)
    if kind == 'thesis':
        return (work.get('type') == 'dissertation' and bool(key(printed['institution']))
                and key(printed['institution']) == key(work.get('publisher')))
    event = work.get('event') or {}
    name = re.sub(r'^(?:Proc\.|Proceedings(?: of(?: the)?)?)\s+', '',
                  printed['conference'], flags=re.I)
    return (work.get('type') == 'proceedings-article' and bool(key(name)) and bool(key(printed['place']))
            and key(event.get('name')) == key(name) and key(event.get('location')) == key(printed['place']))


def search_warning(row):
    """An optional search can add a concrete concern, never a mandatory missing DOI."""
    status = row['search_status']
    if status == 'invalid_response':
        return 'Check invalid DOI candidate data from Crossref'
    if status == 'ambiguous':
        return 'Multiple DOI candidates match the title, authors and year'
    if status == 'candidate':
        return 'Check publication details before using the suggested DOI'
    if status == 'unconfirmed':
        title = key(row['fields'].get('title'))
        for candidate in row.get('candidates', []):
            if title and key(candidate['title']) == title and (
                    candidate['publication']['notices'] or candidate['year']
                    or any(candidate['authors'])):
                return 'Check the author or year evidence for the same title'
    return None


def assess(text, row, candidates):
    if not isinstance(candidates, list):
        row['search_status'] = 'unavailable'
        return
    fields = row['fields']
    try:
        matches = [w for w in candidates if identity(fields, w)]
    except (AttributeError, IndexError, TypeError):
        row['search_status'] = 'unavailable'
        return
    if len(matches) != 1:
        row['search_status'] = 'ambiguous' if matches else 'unconfirmed'
        return
    row['search_status'] = 'candidate'
    try:
        verified = supported_source(text, row, matches[0])
    except (TypeError, AttributeError, IndexError):
        row['search_status'] = 'unavailable'
        return
    if verified:
        row['search_status'] = 'corroborated'
        row['candidate_doi'] = matches[0]['DOI']
        row['review'] = [r for r in row['review'] if r not in (
            'Unconfirmed author boundary', 'Check publication type or locator')]
    else:
        # Keep suggestions separate from corroborated candidates and printed fields.
        row['unverified_doi'] = matches[0]['DOI']
