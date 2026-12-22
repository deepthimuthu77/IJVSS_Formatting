"""Source-independent metadata consensus for DOI verification.

Network adapters can feed normalized records into :func:`consensus`.  Keeping
the consensus logic separate makes Crossref, OpenAlex, Semantic Scholar,
DataCite and publisher responses comparable without trusting one aggregator.
"""
from collections import Counter
import re


def normalize(value):
    return ' '.join(re.sub(r'[^\w]+', ' ', str(value or '').casefold()).split())


def _value(record, field):
    value = record.get(field)
    if isinstance(value, list):
        value = value[0] if value else ''
    return normalize(value)


def _year(record):
    value = record.get('year') or record.get('published_year')
    if isinstance(value, list):
        value = value[0] if value else None
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


def consensus(records):
    """Return consensus evidence from normalized source records.

    Each record should contain ``source``, ``doi``, ``title``, ``container``,
    ``year``, and optionally ``volume``, ``issue``, ``page`` and
    ``article_number``.  Publisher records naturally win ties for locator
    fields, while no single source can override a DOI conflict silently.
    """
    usable = [r for r in records if r and (r.get('doi') or r.get('title'))]
    if not usable:
        return {'status': 'unresolved', 'confidence': 0.0, 'sources': [],
                'fields': {}, 'conflicts': ['No metadata source returned a record']}
    fields = {}
    conflicts = []
    for field in ('doi', 'title', 'container', 'volume', 'issue', 'page', 'article_number'):
        values = [(r.get('source', 'unknown'), _value(r, field)) for r in usable]
        values = [(source, value) for source, value in values if value]
        if values:
            counts = Counter(value for _, value in values)
            winner, count = counts.most_common(1)[0]
            # Publisher is authoritative for locators and official container.
            publisher = next((value for source, value in values
                              if 'publisher' in source.casefold()), None)
            if publisher and field in {'container', 'volume', 'issue', 'page', 'article_number'}:
                winner = publisher
            fields[field] = winner
            if len(counts) > 1:
                conflicts.append(f'{field}: ' + ', '.join(sorted(counts)))
    year_values = [(r.get('source', 'unknown'), _year(r)) for r in usable]
    years = [value for _, value in year_values if value]
    if years:
        fields['year'] = Counter(years).most_common(1)[0][0]
        if len(set(years)) > 1:
            conflicts.append('year: ' + ', '.join(str(y) for y in sorted(set(years))))
    agreement = sum(1 for field in ('doi', 'title', 'container', 'year') if fields.get(field))
    confidence = min(1.0, agreement / 4 + (0.15 if len(usable) > 1 else 0))
    if conflicts or not fields.get('doi'):
        status = 'needs_approval' if fields.get('doi') else 'unresolved'
        confidence = min(confidence, 0.89)
    else:
        status = 'verified' if confidence >= 0.9 else 'needs_approval'
    return {'status': status, 'confidence': round(confidence, 3),
            'sources': [r.get('source', 'unknown') for r in usable],
            'fields': fields, 'conflicts': conflicts}
