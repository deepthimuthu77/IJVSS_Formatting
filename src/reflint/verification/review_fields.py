"""Prioritize fields for inspection without changing the review decision."""
import html
import re

from ..formatting.check import YEAR
from ..parsing.doi import find_doi
from .reconcile import key, venue_matches


TARGETS = {
    'Check the author or year evidence for the same title': ('authors', 'year', 'title'),
    'Check author names': ('authors',),
    'Check author list': ('authors',),
    'Unconfirmed author boundary': ('authors',),
    'Check title': ('title',),
    'Check title and venue boundary': ('title', 'venue'),
    'Unconfirmed title and venue boundary': ('title', 'venue'),
    'Check publication venue': ('venue',),
    'Missing year': ('year',),
    'Ambiguous year': ('year',),
    'Check publication year': ('year',),
    'Check volume': ('volume',),
    'Check printed issue': ('issue',),
    'Check issue': ('issue',),
    'Check pages': ('pages',),
    'Check page versus article number': ('pages',),
    'Check publication type or locator': ('title', 'venue', 'volume', 'issue', 'pages'),
    'DOI title and author or year conflict': ('doi', 'authors', 'title', 'year'),
    'Provider returned another DOI': ('doi',),
    'Insufficient matching title, author and year evidence': ('doi',),
}


def review_fields(text, row, work):
    if not row['review']:
        return []
    fields = row['fields']
    targets = set()
    for reason in row['review']:
        targets.update(TARGETS.get(reason, ('doi',) if 'DOI' in reason else ('source',)))
    if row.get('lookup_error'):
        targets.add('doi')
    token = find_doi(text)
    body = text[:token.start] if token else text
    if len(YEAR.findall(body)) > 1:
        targets.add('year')
    locator = re.search(r',\s*(\d+)\s*\(([^()]+)\)\s*[,;:]\s*\d+(?:[-\u2013]\d+)?\.?\s*$', body)
    if locator:
        for name, value in zip(('volume', 'issue'), locator.groups()):
            if fields.get(name) != value:
                targets.add(name)

    provider = {}
    if work and row['doi_status'] in ('matched', 'uncertain'):
        provider = {
            'authors': [a['family'] for a in work.get('author', []) if a.get('family')],
            'title': html.unescape((work.get('title') or [''])[0]),
            'venue': html.unescape((work.get('container-title') or [''])[0]),
            'volume': work.get('volume'), 'issue': work.get('issue'),
            'pages': work.get('page') or work.get('article-number'),
        }
        years = []
        for name in ('published', 'published-online', 'published-print', 'issued'):
            for date in (work.get(name) or {}).get('date-parts', []):
                if date and str(date[0]) not in years:
                    years.append(str(date[0]))
        provider['year'] = years
        if row['doi_status'] == 'uncertain':
            if key(provider['title']) != key(fields.get('title')) or not provider['title']:
                targets.add('title')
            if not provider['authors'] or list(map(key, provider['authors'])) != list(
                    map(key, fields.get('authors') or [])):
                targets.add('authors')
            if fields.get('year') not in years:
                targets.add('year')
            if not venue_matches(fields.get('venue'), provider['venue']):
                targets.add('venue')
            if targets == {'doi'}:
                targets.update(('title', 'authors', 'year'))
        for field in ('volume', 'issue', 'pages'):
            if provider[field] and str(provider[field]) != fields.get(field):
                targets.add(field)
    decisions = row.get('decisions', {})
    for name, state in decisions.items():
        if state in ('unresolved', 'partial', 'recoverable') and name != 'locator':
            targets.add(name)
        elif state in ('equivalent', 'matched', 'omitted') and name != 'doi':
            targets.discard(name)
    if decisions.get('locator') == 'unresolved':
        targets.add('pages')
    # A generic source warning can include optional fields with no printed span.
    if (decisions.get('issue') == 'absent' and not provider.get('issue')
            and not re.search(r'\d\s*[(\[]|\b(?:issue|no)\.?\s*\d', body, re.I)):
        targets.discard('issue')
    return [{'field': name, 'value': fields.get(name), 'crossref': provider.get(name)}
            for name in ('doi', 'authors', 'year', 'title', 'venue', 'volume', 'issue', 'pages', 'source')
            if name in targets and row.get('applicability', {}).get(name) not in (
                'optional', 'not_applicable')]
