"""Read printed fields, optionally compare GROBID, and verify printed DOIs."""
import re
import sqlite3
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import quote

from .verification.crossref_verify import API, cached_request
from .parsing.doi import find_doi
from .parsing.general_parser import parse, parse_authors
from .parsing.grobid import PORTS, extract
from .parsing.structure import structure
from .formatting.templates import plan_reference
from .formatting.check import journal_span
from .formatting.operations import glassbox, inspect_text
from .verification.publication import attach_publication, comparison, publication
from .verification.reconcile import key, reconcile
from .verification.review_fields import review_fields
from .verification.routing import route_review
from .verification.title_search import assess, identity, query_title, search, search_warning, supported_source


LOOKUP_MESSAGES = {
    'not_found': 'Crossref has no record for this DOI. Check the identifier or publisher.',
    'rate_limited': 'Crossref request limit reached. Retry verification later.',
    'timeout': 'Crossref timed out. Retry verification later.',
    'invalid_response': 'Crossref returned unreadable DOI metadata. Retry verification later.',
}


def lookup(doi, cache, *, explain=False):
    try:
        with closing(sqlite3.connect(cache, timeout=15)) as db:
            key = 'doi:' + doi.casefold()
            url = API + '/' + quote(doi, safe='/')
            try:
                return cached_request(db, key, url)
            except HTTPError as exc:
                if exc.code not in (502, 503, 504) or (exc.headers or {}).get('Retry-After'):
                    raise
            except URLError as exc:
                if not isinstance(exc.reason, (TimeoutError, ConnectionResetError)):
                    raise
            except (TimeoutError, ConnectionResetError):
                pass
            time.sleep(0.5)
            return cached_request(db, key, url)
    except HTTPError as exc:
        failure = {404: 'not_found', 429: 'rate_limited'}.get(exc.code, 'unavailable')
    except (TimeoutError, URLError) as exc:
        failure = 'timeout' if isinstance(getattr(exc, 'reason', exc), TimeoutError) else 'unavailable'
    except (TypeError, ValueError, KeyError):
        failure = 'invalid_response'
    except (sqlite3.Error, OSError, HTTPException):
        failure = 'unavailable'
    return failure if explain else None


def combine(text, reader, model, work):
    """Fill gaps from print. Keep both readings visible when they disagree."""
    printed = reader['fields']
    fields = dict(model or {})
    weak = any(note in reader['notes'] for note in ('competing boundaries', 'low boundary support'))
    filled = []
    for name in ('authors', 'year', 'title', 'venue', 'volume', 'issue', 'pages'):
        if not fields.get(name) and printed.get(name):
            if model is not None and weak and name in ('title', 'venue'):
                continue
            fields[name] = printed[name]
            filled.append(name)
    fields.setdefault('authors', [])
    layout = structure(text, reader)
    literal = layout['fields']
    shortened = re.fullmatch(r'(.+?)[,\s]+et\.?\s+al', literal.get('authors', ''), re.I)
    if shortened and not fields['authors']:
        fields['authors'] = parse_authors(shortened[1]) or []
    # A labelled issue can be mistaken for the whole venue and volume.
    if layout['kind'] in ('journal', 'article') and (
            'locator' not in literal or shortened or re.search(
                r'\b(?:vol(?:ume)?|issue|no)\b', literal['numbers'], re.I)):
        fields.update(title=literal['title'], venue=literal['journal'],
                      volume=literal['volume'], issue=literal.get('issue'), pages=literal.get('pages'))
        if shortened:
            fields['authors'] = parse_authors(shortened[1]) or fields['authors']
    if layout['kind'] == 'book' and literal.get('isbn'):
        fields.update(title=literal['title'], venue=None, pages=literal.get('pages'))
    if layout['kind'] == 'book-chapter':
        fields.update(title=literal['title'], venue=literal['container'])
        if parsed := parse_authors(literal['authors']):
            fields['authors'] = parsed
    if layout['kind'] == 'conference' and literal.get('paper_id'):
        fields.update(title=literal['title'], venue=literal['conference'])
    row = reconcile(text, fields, work, layout=layout)
    row['layout'] = layout
    states = row['decisions']
    row['reader'] = reader
    row['grobid'] = model
    row['from_print'] = filled
    row['agreement'] = {}
    for name, value in (model or {}).items():
        if not value or not printed.get(name):
            continue
        if name == 'authors':
            same = list(map(key, value)) == list(map(key, printed[name]))
        elif name in ('year', 'volume', 'issue', 'pages', 'doi'):
            same = value.casefold().replace('\u2013', '-') == printed[name].casefold()
        else:
            same = key(value) == key(printed[name])
        row['agreement'][name] = same

    def hold(message, *names):
        if message not in row['review']:
            row['review'].append(message)
        for name in names:
            states[name] = 'unresolved'
            if row['applicability'].get(name) == 'optional':
                row['applicability'][name] = 'unresolved'

    anchored_journal = (layout['kind'] in ('journal', 'article')
                        and key(literal['title']) == key(fields.get('title'))
                        and key(literal['journal']) == key(fields.get('venue'))
                        and (journal_span(text) == tuple(layout['spans']['journal'])
                             or 'locator' not in literal))
    if row['doi_status'] != 'matched' and not anchored_journal:
        agrees = row['agreement']
        if (weak and not (agrees.get('title') and agrees.get('venue'))
                or not weak and (agrees.get('title') is False or agrees.get('venue') is False)):
            hold('Unconfirmed title and venue boundary', 'title', 'venue')
    if ('fragmented DOI' in reader['notes'] or 'multiple DOI tokens' in reader['notes']
            or (printed.get('doi') and not find_doi(text))):
        hold('Check printed DOI boundaries', 'doi')
    return row


def valid_work(work):
    """Reject malformed provider payloads before comparing any of their fields."""
    if not isinstance(work, dict) or not isinstance(work.get('DOI'), str):
        return False
    for field in ('title', 'subtitle', 'container-title'):
        values = work.get(field, [])
        if not isinstance(values, list) or not all(isinstance(s, str) for s in values):
            return False
    authors = work.get('author', [])
    if not isinstance(authors, list) or any(not isinstance(a, dict) or
            not isinstance(a.get('family', ''), str) for a in authors):
        return False
    for field in ('issued', 'published', 'published-print', 'published-online', 'approved'):
        date = work.get(field, {})
        if not isinstance(date, dict):
            return False
        parts = date.get('date-parts', [])
        if not isinstance(parts, list) or any(not isinstance(p, list) for p in parts):
            return False
    return all(work.get(k) is None or isinstance(work[k], (str, int))
               for k in ('volume', 'issue', 'article-number', 'page', 'type'))


def review(texts, engine, cache, online=False, search_titles=False, *, italics=None,
           doi_titles=None, links=None):
    if (not isinstance(engine, str) or engine not in (*PORTS, 'local')
            or not isinstance(texts, list) or not 1 <= len(texts) <= 1000):
        raise ValueError('Select local, crf or deep and supply 1 to 1000 references.')
    if any(not isinstance(text, str) or not text.strip() for text in texts):
        raise ValueError('Each reference must contain text.')
    if italics is None:
        italics = [None] * len(texts)
    if links is None:
        links = [None] * len(texts)
    if not isinstance(links, list) or len(links) != len(texts) or any(
            v is not None and (not isinstance(v, list) or not all(isinstance(x, str) for x in v))
            for v in links):
        raise ValueError('Hyperlinks must align with the supplied references.')
    if (not isinstance(italics, list) or len(italics) != len(texts)
            or any(flags is not None and (not isinstance(flags, list) or len(flags) != len(text)
                                           or any(f is not None and type(f) is not bool for f in flags))
                   for flags, text in zip(italics, texts))):
        raise ValueError('Italics must align with the supplied references.')
    results = []
    pending = {}
    failures = {}
    transport_errors = 0
    with ThreadPoolExecutor(max_workers=2) as pool, ThreadPoolExecutor(max_workers=2) as parsers:
        for index, text in enumerate(texts):
            reader = parse(text)
            if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', text):
                failures[index] = 'Remove invalid control characters and rescan this reference.'
                results.append((text, reader, None, None))
                continue
            token = find_doi(text)
            doi = token.identifier if token else None
            if doi and (find_doi(text[token.end:]) or 'fragmented DOI' in reader['notes']
                        or 'multiple DOI tokens' in reader['notes']):
                doi = None
            if online and doi and doi not in pending:
                pending[doi] = pool.submit(lookup, doi, cache, explain=True)
            task = None if engine == 'local' else parsers.submit(extract, text, engine)
            results.append((text, reader, task, doi))
        for index, (text, reader, task, doi) in enumerate(results):
            if task is None:
                continue
            try:
                fields = task.result()
            except (ET.ParseError, HTTPError, ValueError):
                fields = None
                failures[index] = 'GROBID could not parse this reference. Check the local reading.'
            except (OSError, HTTPException):
                fields = None
                transport_errors += 1
                failures[index] = 'GROBID unavailable for this reference. Retry the scan.'
            results[index] = (text, reader, fields, doi)
        if transport_errors == len(texts):
            raise ConnectionError(f'GROBID {engine} unavailable. Start its local service '
                                  'or select the local parser.')
        replies = {doi: future.result() for doi, future in pending.items()}
        metadata = {doi: work for doi, work in replies.items() if valid_work(work)}
        rows = [combine(text, reader, fields, metadata.get(doi))
                for text, reader, fields, doi in results]
    if online and search_titles:
        searches = {}
        matched_candidates = {}
        for index, (text, row) in enumerate(zip(texts, rows)):
            if index in failures:
                continue
            title = query_title(row)
            if row['doi_status'] == 'conflict' or (row['doi_status'] == 'unavailable'
                    and replies.get(results[index][3]) == 'not_found'):
                # Search the printed title independently, never the conflicting provider title.
                token = find_doi(text)
                layout = row['layout']
                if not token or not token.identifier or layout['kind'] != 'journal':
                    continue
                if 'Multiple DOI candidates' in row['review'] or 'Check printed DOI boundaries' in row['review']:
                    continue
                printed = layout['fields']
                fields = dict(row['fields'], title=printed['title'], venue=printed['journal'],
                              volume=printed['volume'], issue=printed.get('issue'), pages=printed.get('pages'))
                title = query_title({'fields': dict(fields, doi=None), 'doi_status': 'no_doi'})
                if not title or len(key(title)) < 20 or not fields['pages']:
                    continue
                if title not in searches:
                    searches[title] = search(title, cache)
                works = searches[title]
                if not isinstance(works, list) or not all(valid_work(w) for w in works[:5]):
                    continue
                body = text[:token.start].rstrip()
                candidates = [w for w in works[:5] if identity(fields, w)]
                if len(candidates) == 1:
                    candidate = candidates[0]
                    if (candidate['DOI'].casefold() != token.identifier.casefold()
                            and publication(candidate)['status'] == 'none_reported'
                            and supported_source(body, {'fields': fields, 'layout': layout}, candidate)):
                        row['replacement_doi'] = candidate['DOI']
                continue
            if find_doi(text) or row['decisions']['doi'] != 'no_doi':
                continue
            layout = row['layout']
            isbn_book = (layout['kind'] == 'book' and layout['fields'].get('isbn')
                         and title == layout['fields']['title'])
            if title and key(title) in key(text) and (row['decisions']['title'] != 'unresolved' or isbn_book):
                if title not in searches:
                    searches[title] = search(title, cache)
                works = searches[title]
                invalid = False
                if isinstance(works, list):
                    batch = works[:5]
                    works = [w for w in batch if valid_work(w)]
                    row['candidates'] = comparison(text, row, works)
                    invalid = len(row['candidates']) != len(batch)
                if invalid:
                    row['search_status'] = 'invalid_response'
                else:
                    assess(text, row, works)
                    if row.get('candidate_doi'):
                        matched_candidates[index] = next(
                            w for w in works if w['DOI'] == row['candidate_doi'])
            else:
                row['search_status'] = 'insufficient_fields'
            if warning := search_warning(row):
                row['review'].append(warning)
    for index, ((text, _, _, doi), row, observed) in enumerate(zip(results, rows, italics)):
        work = metadata.get(doi)
        if doi in replies and work is None:
            reply = replies[doi]
            status = reply if isinstance(reply, str) and reply in LOOKUP_MESSAGES else 'unavailable'
            if isinstance(reply, dict):
                status = 'invalid_response'
            row['lookup_error'] = status
            if status in LOOKUP_MESSAGES:
                row['lookup_message'] = LOOKUP_MESSAGES[status]
                row['review'] = [LOOKUP_MESSAGES[status] if r == 'DOI metadata unavailable' else r
                                 for r in row['review']]
        if index in failures:
            row['extraction_error'] = failures[index]
            row['review'].append(failures[index])
        attach_publication(row, work, online, doi)
        if row.get('candidate_doi') and online and search_titles:
            work = work or matched_candidates.get(index)
        row['lookup_enabled'] = online
        if work:
            row['provider_authors'] = [
                {'given': author.get('given') or '', 'family': author.get('family') or '',
                 'literal': author.get('name') or '', 'suffix': author.get('suffix') or ''}
                for author in work.get('author', [])
            ]
        row['review_fields'] = review_fields(text, row, work)
        _, findings, edits = inspect_text(text, observed, doi_titles, reader=row['reader'])
        row['glassbox'] = glassbox(text, row, findings, edits, work)
        # A provider failure leaves identity open, even when all printed fields parse.
        check = row['doi_status']
        if row.get('lookup_error'):
            check = 'not_found' if row['lookup_error'] == 'not_found' else 'retry'
        elif doi and not online:
            check = 'offline'
        row['glassbox']['doi_check'] = check
        if index in failures:
            for op in row['glassbox']['operations']:
                if op['action'] not in ('linked', 'skip'):
                    op.update(action='review', reason=failures[index], confidence='unrated')
                    for k in ('change', 'edit', 'replacement'):
                        op.pop(k, None)
                    row['glassbox']['formatting_review'] = True
        plan_reference(text, observed, links[index], row, work)
        route_review(row)
    return rows
