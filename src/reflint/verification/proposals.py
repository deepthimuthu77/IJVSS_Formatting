"""Evidence-backed DOI corrections for the Word add-in."""
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing

from .crossref_verify import verify
from ..parsing.doi import find_doi
from ..parsing.reference_parser import parse_reference

DOI_PATTERN = re.compile(r'^https://doi\.org/10\.\d{4,9}/\S+$', re.I)


def doi_proposal(row, cache_path):
    if not isinstance(row, dict) or not isinstance(row.get('text'), str) or not isinstance(row.get('paragraph_index'), int):
        raise ValueError('A scanned reference is missing its text or Word location.')
    text = row['text']
    extraction = row.get('extraction') or {}
    if extraction.get('doi_status') in ('conflict', 'uncertain') or (
            'Multiple DOI candidates' in extraction.get('review', [])):
        return {'reference_number': row['reference_number'], 'status': 'unresolved',
                'reason': 'Resolve the DOI conflict or missing evidence before changing this DOI.'}
    found = find_doi(text)
    parsed = parse_reference(text, [False] * len(text))
    with closing(sqlite3.connect(cache_path, timeout=30)) as connection:
        result = verify(parsed, connection)
    verified = result['status'] == 'verified' and result.get('doi')
    if not verified:
        return {'reference_number': row['reference_number'], 'status': 'unresolved',
                'reason': '; '.join(result['reasons']) or 'No verified DOI found'}
    doi = result['doi']
    if not DOI_PATTERN.fullmatch(doi):
        return {'reference_number': row['reference_number'], 'status': 'unresolved',
                'reason': 'The retrieved DOI did not pass URL validation'}
    if found:
        current = text[found.start:found.end]
        start, end = found.start, found.end
        if current == doi:
            return {'reference_number': row['reference_number'], 'status': 'already_correct'}
    else:
        current = ''
        start = end = len(text.rstrip())
    prefix = '' if current or not text[:start] else (' ' if text[:start].endswith((' ', '.', ',')) else '. ')
    inserted = doi if current else prefix + doi
    return {'reference_number': row['reference_number'], 'paragraph_index': row['paragraph_index'],
            'reference_text': text, 'status': 'proposed', 'field': 'doi',
            'start': start, 'end': end, 'before': current, 'after': inserted,
            'source': 'Crossref', 'confidence': 'high',
            'reason': 'DOI verified against the reference title and publication year',
            'proposed_reference': text[:start] + inserted + text[end:]}


def propose(rows, cache_path, workers=4):
    if not isinstance(rows, list) or len(rows) > 500:
        raise ValueError('Expected at most 500 scanned references.')
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(doi_proposal, row, cache_path): row for row in rows}
        output = []
        for future in as_completed(futures):
            row = futures[future]
            try:
                output.append(future.result())
            except (sqlite3.Error, ValueError, KeyError, TypeError) as exc:
                output.append({'reference_number': row.get('reference_number'),
                               'status': 'unresolved', 'reason': str(exc)})
    return sorted(output, key=lambda item: item['reference_number'])
