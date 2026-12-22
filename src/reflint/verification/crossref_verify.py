"""Verify parsed references with Crossref and cache responses locally."""
import argparse
import json
import re
import sqlite3
import time
import uuid
from difflib import SequenceMatcher
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from ..formatting.check import entries
from ..parsing.doi import INVISIBLE
from ..parsing.reference_parser import parse_reference

API = 'https://api.crossref.org/works'


def normal(text):
    return ' '.join(re.sub(r'[^\w]+', ' ', text.casefold()).split())


def clean_doi(text):
    return text.strip().strip('.,').translate({ord(c): None for c in INVISIBLE})


def normalize_reference_text(text):
    """Remove invisible Word characters that split DOI URLs."""
    return text.translate({ord(c): None for c in INVISIBLE})


def cached_request(connection, key, url, fetch=urlopen, stats=None, refresh=False):
    connection.execute('CREATE TABLE IF NOT EXISTS crossref_cache '
                       '(key TEXT PRIMARY KEY, response TEXT NOT NULL, fetched_at INTEGER NOT NULL)')
    cached = connection.execute('SELECT response FROM crossref_cache WHERE key=?', (key,)).fetchone()
    if cached and not refresh:
        if stats is not None:
            stats['cache_hits'] = stats.get('cache_hits', 0) + 1
        return json.loads(cached[0])
    if stats is not None:
        stats['new_queries'] = stats.get('new_queries', 0) + 1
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
    authors = normal(fields.get('authors', {}).get('text', ''))
    metadata_authors = ' '.join(normal(a.get('family','')) for a in work.get('author', []))
    if authors and metadata_authors:
        supplied_names = set(re.findall(r'\b[a-z]{2,}\b', authors))
        crossref_names = set(re.findall(r'\b[a-z]{2,}\b', metadata_authors))
        overlap = len(supplied_names & crossref_names) / max(1, len(supplied_names))
        if overlap < .4:
            reasons.append('Author list differs from Crossref metadata')
        similarity = similarity * .8 + overlap * .2
    volume = fields.get('volume', {}).get('text')
    metadata_volume = str(work.get('volume', ''))
    if volume and metadata_volume and volume != metadata_volume:
        reasons.append('Volume differs from Crossref metadata')
    return similarity, reasons


def verify(parsed, connection, fetch=urlopen, stats=None, refresh=False):
    fields = parsed['fields']
    supplied = fields.get('doi', {}).get('text')
    result = {'status': 'review', 'doi': None, 'source': 'Crossref', 'reasons': []}
    try:
        if supplied:
            doi = clean_doi(supplied)
            work = cached_request(connection, 'doi:'+doi.casefold(),
                                  API+'/'+quote(doi, safe='/'), fetch, stats, refresh)
            candidates = [work]
        else:
            title = fields.get('title', {}).get('text')
            # Prefer the parsed title, but fall back to Crossref's simple
            # bibliographic text query for incomplete or unusual references.
            query = title or parsed.get('text', '')
            query = re.sub(r'https?://\S+|\b10\.\d{4,9}/\S+', '', query).strip()
            if not query:
                result['reasons'].append('No searchable bibliographic text')
                return result
            query_kind = 'title' if title else 'bibliographic'
            params = urlencode({'query.bibliographic': query, 'rows': 5})
            response = cached_request(connection, query_kind+':'+normal(query),
                                      API+'?'+params, fetch, stats, refresh)
            candidates = response.get('items', [])
    except (HTTPError, URLError, TimeoutError, ValueError, KeyError) as error:
        result['reasons'].append('Crossref lookup unavailable: '+type(error).__name__)
        return result
    def score_candidate(work):
        if not fields.get('title') and parsed.get('text'):
            # Simple-text fallback: require a matching year and a usable DOI;
            # the full citation was already sent to Crossref for ranking.
            year = fields.get('year', {}).get('text')
            return (1.0, [] if not year or work_year(work) in (None, int(year))
                    else ['Publication year differs'])
        return evaluate(parsed, work)
    scored = sorted(((score_candidate(work), work) for work in candidates),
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
    parser.add_argument('--fill-doi', action='store_true', help='Write high-confidence missing DOI matches to JSONL')
    parser.add_argument('--output', type=Path, default=Path('data/doi_suggestions.jsonl'))
    parser.add_argument('--refresh', action='store_true', help='Ignore cached Crossref responses and query again')
    parser.add_argument('--report', type=Path, help='Write a JSON summary of the batch run')
    args = parser.parse_args()
    paths = sorted(args.source.glob('*.docx')) if args.source.is_dir() else [args.source]
    connection = sqlite3.connect(args.cache)
    connection.execute('CREATE TABLE IF NOT EXISTS crossref_reference_runs ('
                       'run_id TEXT NOT NULL, document TEXT NOT NULL, reference INTEGER NOT NULL, '
                       'status TEXT NOT NULL, doi TEXT, cache_status TEXT NOT NULL, reasons TEXT NOT NULL, '
                       'scanned_at INTEGER NOT NULL)')
    run_id = uuid.uuid4().hex
    suggestions = []
    scanned = 0
    missing_doi = 0
    stats = {'cache_hits': 0, 'new_queries': 0, 'verified': 0,
             'review': 0, 'unresolved': 0}
    records = []
    try:
        for path in paths:
            if path.name.startswith('~$') or '-review' in path.stem:
                continue
            for number, (text, italics) in enumerate(entries(path), 1):
                scanned += 1
                normalized = normalize_reference_text(text)
                parsed = parse_reference(normalized, italics[:len(normalized)])
                before_hits, before_queries = stats['cache_hits'], stats['new_queries']
                result = verify(parsed, connection, stats=stats, refresh=args.refresh)
                result['cache'] = ('hit' if stats['cache_hits'] > before_hits
                                   else 'queried' if stats['new_queries'] > before_queries
                                   else 'not_used')
                record = {'document': path.name, 'reference': number, **result}
                records.append(record)
                status = result.get('status', 'review')
                stats[status] = stats.get(status, 0) + 1
                if status != 'verified' and not result.get('doi'):
                    stats['unresolved'] += 1
                connection.execute(
                    'INSERT INTO crossref_reference_runs '
                    '(run_id, document, reference, status, doi, cache_status, reasons, scanned_at) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                    (run_id, path.name, number, status, result.get('doi'),
                     result.get('cache', 'not_used'), json.dumps(result.get('reasons', [])), int(time.time())))
                if args.fill_doi:
                    if not parsed['fields'].get('doi'):
                        missing_doi += 1
                        if result.get('status') == 'verified' and result.get('doi'):
                            suggestions.append(record)
                else:
                    print(json.dumps(record, ensure_ascii=False))
        connection.commit()
    finally:
        connection.close()
    if args.fill_doi:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('w', encoding='utf8') as output:
            for record in suggestions:
                output.write(json.dumps(record, ensure_ascii=False)+'\n')
        print(f'Scanned {scanned} references')
        print(f'Missing DOI: {missing_doi}')
        print(f'High-confidence DOI suggestions: {len(suggestions)}')
        print(f'Unresolved missing DOI: {missing_doi-len(suggestions)}')
        print(f'Wrote suggestions to {args.output}')
    print(f"Crossref cache hits: {stats['cache_hits']}")
    print(f"New Crossref queries: {stats['new_queries']}")
    print(f"Verified metadata: {stats['verified']}")
    print(f"Needs review: {stats['review']}")
    print(f"Unresolved: {stats['unresolved']}")
    print(f'Per-reference audit records stored: {scanned}')
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps({
            'scanned': scanned,
            'missing_doi': missing_doi,
            'high_confidence_suggestions': len(suggestions),
            'unresolved_missing_doi': missing_doi - len(suggestions),
            **stats,
            'refresh': args.refresh,
            'run_id': run_id,
            'records': records,
        }, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
        print(f'Wrote batch report to {args.report}')


if __name__ == '__main__':
    main()
