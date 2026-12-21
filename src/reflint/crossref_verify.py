"""Verify parsed references with Crossref and cache responses locally."""
import argparse
import json
import re
import sqlite3
import time
from difflib import SequenceMatcher
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from .check import entries
from .reference_parser import parse_reference

API = 'https://api.crossref.org/works'
INVISIBLE = '\u200b\u200c\u200d\ufeff'


def normal(text):
    return ' '.join(re.sub(r'[^\w]+', ' ', text.casefold()).split())


def clean_doi(text):
    return text.strip().strip('.,').translate({ord(c): None for c in INVISIBLE})


def cached_request(connection, key, url, fetch=urlopen):
    connection.execute('CREATE TABLE IF NOT EXISTS crossref_cache '
                       '(key TEXT PRIMARY KEY, response TEXT NOT NULL, fetched_at INTEGER NOT NULL)')
    cached = connection.execute('SELECT response FROM crossref_cache WHERE key=?', (key,)).fetchone()
    if cached:
        return json.loads(cached[0])
    request = Request(url, headers={'User-Agent': 'RefLint/0.1 (bibliographic verification)',
                                    'Accept': 'application/json'})
    with fetch(request, timeout=12) as response:
        payload = json.load(response)['message']
    connection.execute('INSERT INTO crossref_cache VALUES (?, ?, ?)',
                       (key, json.dumps(payload), int(time.time())))
    connection.commit()
    return payload


def work_year(work):
    for name in ('published', 'published-print', 'published-online', 'issued'):
        parts = work.get(name, {}).get('date-parts', [[]])
        if parts and parts[0]:
            return parts[0][0]
    return None


def evaluate(parsed, work):
    fields = parsed['fields']
    title = fields.get('title', {}).get('text')
    published_title = (work.get('title') or [''])[0]
    if not title or not published_title:
        return 0, ['Title unavailable for comparison']
    similarity = SequenceMatcher(None, normal(title), normal(published_title)).ratio()
    reasons = []
    if similarity < .9:
        reasons.append('Title differs from Crossref metadata')
    year = fields.get('year', {}).get('text')
    metadata_year = work_year(work)
    if year and metadata_year is None:
        reasons.append('Publication year missing from Crossref')
    elif year and int(year) != metadata_year:
        reasons.append('Publication year differs')
    journal = fields.get('journal', {}).get('text')
    containers = work.get('container-title') or []
    if journal and containers and normal(journal) != normal(containers[0]):
        reasons.append('Journal name differs or is abbreviated')
    return similarity, reasons


def verify(parsed, connection, fetch=urlopen):
    fields = parsed['fields']
    supplied = fields.get('doi', {}).get('text')
    result = {'status': 'review', 'doi': None, 'source': 'Crossref', 'reasons': []}
    try:
        if supplied:
            doi = clean_doi(supplied)
            work = cached_request(connection, 'doi:'+doi.casefold(),
                                  API+'/'+quote(doi, safe='/'), fetch)
            candidates = [work]
        else:
            title = fields.get('title', {}).get('text')
            if not title:
                result['reasons'].append('Title boundary needs review before DOI search')
                return result
            params = urlencode({'query.title': title, 'rows': 5})
            response = cached_request(connection, 'title:'+normal(title),
                                      API+'?'+params, fetch)
            candidates = response.get('items', [])
    except (HTTPError, URLError, TimeoutError, ValueError, KeyError) as error:
        result['reasons'].append('Crossref lookup unavailable: '+type(error).__name__)
        return result
    scored = sorted(((evaluate(parsed, work), work) for work in candidates),
                    key=lambda pair: pair[0][0], reverse=True)
    if not scored:
        result['reasons'].append('No Crossref candidate found')
        return result
    (score, reasons), work = scored[0]
    result['reasons'].extend(reasons)
    if score < .95 or any('year' in reason.lower() for reason in reasons):
        return result
    if not supplied and len(scored)>1 and score-scored[1][0][0]<.05:
        result['reasons'].append('Multiple close DOI candidates')
        return result
    doi = work.get('DOI')
    if not doi or (supplied and clean_doi(supplied).casefold()!=doi.casefold()):
        result['reasons'].append('DOI mismatch')
        return result
    result.update(status='verified', doi='https://doi.org/'+doi)
    locator = fields.get('locator') or fields.get('article_number')
    if locator:
        value = locator['text']
        page = work.get('page', '')
        article = str(work.get('article-number', ''))
        if value == article:
            result['locator_type'] = 'article_number'
        elif re.fullmatch(r'\d+\s*[-–]\s*\d+', page) and value == page:
            result['locator_type'] = 'page'
        else:
            result['locator_type'] = 'unresolved'
            result['reasons'].append('Single locator requires publisher confirmation')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--cache', type=Path, default=Path('crossref_cache.sqlite3'))
    args = parser.parse_args()
    paths = sorted(args.source.glob('*.docx')) if args.source.is_dir() else [args.source]
    connection = sqlite3.connect(args.cache)
    try:
        for path in paths:
            if path.name.startswith('~$') or '-review' in path.stem:
                continue
            for number, (text, italics) in enumerate(entries(path), 1):
                parsed = parse_reference(text, italics)
                print(json.dumps({'document': path.name, 'reference': number,
                                  **verify(parsed, connection)}, ensure_ascii=False))
    finally:
        connection.close()


if __name__ == '__main__':
    main()
