"""Optional local extraction with an independent lookup of the printed DOI."""
import sqlite3
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import quote

from .crossref_verify import API, cached_request
from .doi import find_doi
from .grobid import PORTS, extract
from .reconcile import reconcile
from .review_fields import review_fields
from .title_search import assess, query_title, search


def lookup(doi, cache):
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
    except (sqlite3.Error, OSError, HTTPException, ValueError, KeyError):
        return None


def review(texts, engine, cache, online=False, search_titles=False):
    if (not isinstance(engine, str) or engine not in PORTS
            or not isinstance(texts, list) or not 1 <= len(texts) <= 1000):
        raise ValueError('Select crf or deep and supply 1 to 1000 references.')
    if any(not isinstance(text, str) or not text.strip() for text in texts):
        raise ValueError('Each reference must contain text.')
    results = []
    pending = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        for text in texts:
            token = find_doi(text)
            doi = token.identifier if token else None
            if doi and find_doi(text[token.end:]):
                doi = None
            if online and doi and doi not in pending:
                pending[doi] = pool.submit(lookup, doi, cache)
            try:
                fields = extract(text, engine)
            except (OSError, HTTPException, ET.ParseError) as exc:
                raise ConnectionError(f'GROBID {engine} unavailable. Start its local service '
                                      'or select rules only.') from exc
            results.append((text, fields, doi))
        rows = [reconcile(text, fields, pending[doi].result() if doi in pending else None)
                for text, fields, doi in results]
    if online and search_titles:
        searches = {}
        for text, row in zip(texts, rows):
            title = query_title(row)
            if title and not find_doi(text):
                if title not in searches:
                    searches[title] = search(title, cache)
                assess(text, row, searches[title])
    for (text, _, doi), row in zip(results, rows):
        row['review_fields'] = review_fields(text, row, pending[doi].result() if doi in pending else None)
    return rows
