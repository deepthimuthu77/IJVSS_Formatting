"""Adapt the shared planner's verified DOI operations to the Word lookup action."""
from concurrent.futures import ThreadPoolExecutor

from ..pipeline import review
from ..parsing.doi import find_doi


def doi_proposal(row, cache_path):
    if not isinstance(row, dict) or not isinstance(row.get('text'), str) or not all(
            type(row.get(field)) is int for field in ('paragraph_index', 'reference_number')):
        raise ValueError('A scanned reference is missing its text or Word location.')
    text = row['text']
    number = row['reference_number']

    def unresolved(reason):
        return dict(reference_number=number, status='unresolved', reason=reason)

    extraction = row.get('extraction') or {}
    if extraction.get('doi_status') in ('conflict', 'uncertain') or (
            'Multiple DOI candidates' in extraction.get('review', [])):
        return unresolved('Resolve the DOI conflict or missing evidence before changing this DOI.')

    result, = review([text], 'local', cache_path, online=True, search_titles=True,
                     links=[row.get('links')])
    box = result['glassbox']
    op = next((op for op in box['operations'] if op.get('change', {}).get('url')), None)
    if not op:
        token = find_doi(text)
        if (token and result['doi_status'] == 'matched' and not box['verification']
                and text[token.start:token.end] == 'https://doi.org/' + token.identifier):
            return dict(reference_number=number, status='already_correct')
        reasons = box['verification'] or ['Check the current link and bibliographic evidence.']
        if result.get('search_status') == 'unavailable':
            return unresolved('Crossref title search unavailable. Try again later.')
        return unresolved(' '.join(reasons))

    change = op['change']
    start, end = change['start'], change['end']
    inserted = change['replacement']
    # This action applies only the DOI, independently of any pending punctuation edit.
    if start == end and not text.endswith('.') and inserted.startswith(' '):
        inserted = '.' + inserted
    return dict(reference_number=number, paragraph_index=row['paragraph_index'],
                reference_text=text, status='proposed', field='doi', start=start, end=end,
                before=text[start:end], after=inserted, url=change['url'],
                previous_url=change.get('previous_url'), source=op['source'],
                confidence=op['confidence'], reason=op['reason'],
                proposed_reference=text[:start]+inserted+text[end:])


def propose(rows, cache_path, workers=4):
    if not isinstance(rows, list) or len(rows) > 500:
        raise ValueError('Expected at most 500 scanned references.')
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = pool.map(lambda row: doi_proposal(row, cache_path), rows)
        return sorted(results, key=lambda item: item['reference_number'])
