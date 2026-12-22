"""Review-only Crossref notices and candidate comparisons."""
import html
import re

from .crossref_verify import work_year
from .title_search import identity, supported_source

DOI = re.compile(r'10\.\d{4,9}/[^\s<>?#\\]+', re.I)
ALERTS = {'retraction': 'Retraction', 'partial_retraction': 'Partial retraction',
          'withdrawal': 'Withdrawal', 'expression_of_concern': 'Expression of concern',
          'removal': 'Removal', 'retracted': 'Retraction'}


def publication(work):
    # update-to describes what a notice updates, not the status of the notice.
    if not work or not isinstance(work.get('updated-by', []), list):
        return {'status': 'unavailable', 'notices': []}
    notices = []
    malformed = False
    for item in work.get('updated-by', []):
        if not isinstance(item, dict) or not isinstance(item.get('type'), str):
            malformed = True
            continue
        kind = re.sub(r'[\s-]+', '_', item['type'].strip().lower())
        if kind not in ALERTS:
            continue
        date = item.get('updated')
        stamp = str(date.get('date-time', ''))[:10] if isinstance(date, dict) else ''
        doi = item.get('DOI')
        notices.append(dict(label=ALERTS[kind], doi=doi if isinstance(doi, str) and DOI.fullmatch(doi) else '',
                            source='Retraction Watch' if item.get('source') == 'retraction-watch' else 'Crossref',
                            date=stamp if re.fullmatch(r'\d{4}-\d\d-\d\d', stamp) else ''))
    status = 'alert' if notices else 'unavailable' if malformed else 'none_reported'
    return {'status': status, 'notices': notices}


def comparison(text, row, works):
    choices = []
    seen = set()
    for work in works:
        doi = work['DOI']
        if not DOI.fullmatch(doi) or doi.lower() in seen:
            continue
        seen.add(doi.lower())
        try:
            matches = bool(identity(row['fields'], work))
            corroborated = matches and supported_source(text, row, work)
        except (TypeError, AttributeError, KeyError, IndexError, ValueError):
            matches = corroborated = False
        choices.append(dict(doi=doi, title=html.unescape((work.get('title') or [''])[0])[:500],
                            authors=[a.get('family', '') for a in work.get('author', [])[:12]],
                            year=work_year(work), venue=(work.get('container-title') or [''])[0],
                            volume=work.get('volume'), issue=work.get('issue'),
                            pages=work.get('page') or work.get('article-number'),
                            identity=matches, supported=bool(corroborated),
                            publication=publication(work)))
    return choices


def attach_publication(row, work, online, doi):
    candidate = next((c for c in row.get('candidates', []) if c['doi'] == row.get('candidate_doi')), None)
    if candidate:
        result = candidate['publication']
    elif online and work and str(work['DOI']).casefold() == str(doi).casefold():
        result = publication(work)
    else:
        result = {'status': 'unavailable' if online else 'offline', 'notices': []}
    row['publication'] = result
    if result['notices']:
        row['review'].append('Check publication notice before citing this work')
        if candidate:
            row['unverified_doi'] = row.pop('candidate_doi')
            row['search_status'] = 'notice'
