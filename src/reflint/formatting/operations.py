"""Make one formatting decision per finding, independently of verification."""
import re

from .autofix import corrections
from .check import YEAR
from ..parsing.doi import find_doi
from .findings import Finding, validate_reference, word_italics_findings
from ..parsing.general_parser import parse
from ..verification.reconcile import literal_tail, surname_evidence
from ..parsing.reference_parser import parse_reference
from ..rules import RULES, title_separator


def inspect_text(text, observed=None, doi_titles=None, *, reader=None):
    reader = reader or parse(text)
    flags = [v is True for v in observed] if observed is not None else [False] * len(text)
    parsed = parse_reference(text, flags)
    # Use the independent boundary only for a complete, unambiguous journal suffix.
    spans = reader['spans']
    token = find_doi(text)
    body = text[:token.start].rstrip() if token else text
    if (parsed['reference_type'] == 'unknown' and 'journal' not in parsed['fields']
            and reader['kind'] == 'journal' and not reader['notes']
            and {'authors', 'title', 'venue', 'volume', 'pages'} <= spans.keys()
            and re.fullmatch(r'\d+-\d+', reader['fields']['pages'])
            and (tail := literal_tail(body, reader['fields'])) and tail['anchored']):
        parsed['reference_type'] = 'journal'
        for name, target in [('title', 'title'), ('venue', 'journal')]:
            lo, hi = spans[name]
            parsed['fields'][target] = dict(text=text[lo:hi], start=lo, end=hi,
                                            italics=flags[lo:hi], verified=False)
        parsed['reader_journal'] = spans['venue']
    findings = [f.to_dict() for f in validate_reference(text, flags, doi_titles=doi_titles)
                if f.rule_id not in ('JOURNAL_ITALICS', 'TITLE_ITALICS')]
    if observed is not None:
        findings.extend(f.to_dict() for f in word_italics_findings(text, observed, parsed))
    if locator := parsed['fields'].get('locator'):
        findings.append(Finding('LOCATOR_REVIEW', 'warning', locator['start'], locator['end'],
                                'Verify whether this is a page or article number.',
                                'Check the publication’s metadata', 'blue').to_dict())
    edits = {}
    for position, replacement in corrections(text, flags, title_separator()).items():
        lo, hi = position, position + 1
        while lo > 0 and not text[lo - 1].isspace():
            lo -= 1
        while hi < len(text) and not text[hi].isspace():
            hi += 1
        before = text[lo:hi]
        if len(before) <= 230 and text.count(before) == 1:
            edits[position] = {'before': before,
                               'after': text[lo:position] + replacement + text[position + 1:hi]}
    return parsed, findings, edits


DEPENDENCIES = {
    'AUTHOR_SERIAL_COMMA': ('authors',), 'YEAR_PUNCTUATION': ('year',),
    'TITLE_SEPARATOR': ('title', 'venue'), 'FINAL_STOP': ('pages',),
    'JOURNAL_ITALICS': ('venue',), 'TITLE_ITALICS': ('title',),
    'WORK_TITLE_ITALICS': ('title',), 'CONFERENCE_ITALICS': ('venue',),
    'VOLUME_SEPARATOR': ('volume', 'issue', 'pages'),
    'VOLUME_ISSUE_FORMAT': ('volume', 'issue'), 'ARTICLE_NUMBER_FORMAT': ('pages',),
    'LOCATOR_REVIEW': ('pages',), 'DOI_HTTPS': ('doi',), 'DOI_LOOKUP': ('doi',),
}


def title_boundary(text, fields):
    """Locate the exact printed separator, including abbreviated journal names."""
    year = YEAR.search(text)
    title, venue = fields.get('title'), fields.get('venue')
    if not year or not title or not venue:
        return None
    match = re.compile(r'[.,]?\s+' + re.escape(title) + r'([.,])\s+' +
                       re.escape(venue) + r'(?=[.,\s]|$)', re.I).match(text, year.end())
    return match.start(1) if match else None


def confirmed_structure(body, row, work):
    fields, states = row['fields'], row['decisions']
    if states.get('source') == 'printed':
        return True
    if (work and row['doi_status'] == 'matched'
            and work.get('type') in ('book-chapter', 'proceedings-article')
            and row['applicability']['volume'] == 'not_applicable'
            and states['venue'] in ('matched', 'equivalent')):
        pages = fields.get('pages') or ''
        interval = re.fullmatch(r'(\d+)[-\u2013](\d+)', pages)
        return bool(interval and int(interval[1]) < int(interval[2])
                    and pages == work.get('page') and body.rstrip('.').endswith(', ' + pages))
    local = (row['doi_status'] == 'no_doi' and states.get('venue') == 'printed'
             and states['volume'] == states['pages'] == 'printed'
             and states.get('source') != 'needs review')
    verified = (work and work.get('type') == 'journal-article'
                and row['doi_status'] == 'matched' and states['venue'] in ('matched', 'equivalent'))
    if not (local or verified):
        return False
    tail = literal_tail(body, fields)
    if not tail or not tail['anchored'] or not fields.get('pages'):
        return False
    if local and tail['issue'] and not re.fullmatch(r'\d+(?:[-\u2013]\d+)?', tail['issue']):
        return False
    if any((tail[k] or '') != (fields.get(k) or '') for k in ('volume', 'issue', 'pages')):
        return False
    issue = '(' + tail['issue'] + ')' if tail['issue'] else ''
    suffix = tail['volume'] + issue + ', ' + tail['pages']
    return body.rstrip('.').endswith(', ' + suffix)


def printed_author_list(body, fields):
    year = YEAR.search(body)
    names = fields.get('authors') or []
    return (year and len(names) >= 3 and year.group() == fields.get('year')
            and surname_evidence(body[:year.start()], names))


def evidence(row, work):
    """Describe evidence separately from the decision to request review."""
    result = {}
    states = row['decisions']
    for field, use in row['applicability'].items():
        state = states.get(field)
        if field == 'doi':
            result[field] = row['doi_status']
        elif use in ('optional', 'not_applicable', 'missing_required'):
            result[field] = use
        elif state in ('equivalent', 'matched'):
            result[field] = state if row['doi_status'] == 'matched' else 'tentative'
        elif state in ('unresolved', 'partial', 'recoverable'):
            result[field] = 'unresolved'
        elif state == 'printed':
            result[field] = 'printed'
        else:
            result[field] = 'unverified'
    if row['doi_status'] in ('matched', 'uncertain', 'unavailable'):
        provider = work or {}
        available = {
            'title': any(provider.get('title') or []),
            'venue': any(provider.get('container-title') or []),
            'authors': bool(provider.get('author')) and all(
                a.get('family') for a in provider['author']),
            'year': any((provider.get(k) or {}).get('date-parts') for k in (
                'published', 'published-print', 'published-online', 'issued', 'approved')),
        }
        for name, present in available.items():
            if not present and row['fields'].get(name):
                result[name] = 'provider_unavailable'
    if not work or row['doi_status'] != 'matched':
        return result
    for field, name in [('volume', 'volume'), ('issue', 'issue'), ('pages', 'page')]:
        value = row['fields'].get(field)
        expected = work.get(name)
        if field == 'pages' and states.get('locator') == 'article_number':
            result[field] = 'matched_article_number'
        elif result[field] in ('optional', 'not_applicable', 'matched', 'equivalent'):
            continue
        elif not expected:
            result[field] = 'provider_unavailable' if value else 'absent'
        elif not value:
            result[field] = 'provider_only'
        elif states[field] == 'unresolved':
            result[field] = 'disagreement' if value != str(expected) else 'unresolved'
    return result


def verification_tasks(row):
    """Group dependent warnings without losing the original field checks."""
    tasks = list(row['review'])
    if ('Check publication type or locator' in tasks
            and 'Unconfirmed title and venue boundary' in tasks):
        tasks.remove('Unconfirmed title and venue boundary')
        tasks[tasks.index('Check publication type or locator')] = (
            'Check source type, title boundary and locator')
    return tasks


def glassbox(text, row, findings, edits, work=None):
    fields, states = row['fields'], row['decisions']
    disputed = {item['field'] for item in row['review_fields']}
    verify = verification_tasks(row)
    operations = []
    boundary = title_boundary(text, fields)
    layout = row.get('layout') or {}
    if layout.get('kind') in ('journal', 'article'):
        end_title = layout['spans']['title'][1]
        start_journal = layout['spans']['journal'][0]
        if text[end_title:start_journal].strip() == RULES['title_separator']:
            boundary = text.index(RULES['title_separator'], end_title, start_journal)
    token = find_doi(text)
    body = text[:token.start].rstrip() if token else text
    for finding in findings:
        rule, message = finding['rule_id'], finding['message']
        start, end = finding['start'], finding['end']
        if rule in ('DOI_MALFORMED', 'DOI_TITLE_MISMATCH'):
            if message not in verify and not (rule == 'DOI_MALFORMED' and 'Malformed DOI' in verify):
                verify.append(message)
            continue
        dependencies = DEPENDENCIES.get(rule, ('source',))
        if rule == 'YEAR_PUNCTUATION' and 'before' in message:
            dependencies = ('authors', 'year')
        if rule == 'REFERENCE_REVIEW' and message == 'Review journal and volume manually':
            dependencies = ('source', 'venue', 'volume', 'issue', 'pages')
        blocked = disputed.intersection(dependencies)
        blocked.update(k for k in dependencies if states.get(k) in ('partial', 'unresolved'))
        if 'pages' in dependencies and states.get('locator') == 'unresolved':
            blocked.add('pages')
        action, reason, replacement = 'review', message, None
        if rule == 'DOI_LOOKUP':
            action, reason = 'skip', 'No printed DOI. Lookup is optional.'
        elif (rule == 'REFERENCE_REVIEW' and layout.get('kind') == 'book-chapter'
              and work and work.get('type') == 'book-chapter' and row['doi_status'] == 'matched'
              and states.get('venue') in ('matched', 'equivalent') and states.get('year') == 'matched'
              and not disputed and message in ('Review journal and volume manually', 'Review source type or year')):
            action, reason = 'skip', 'Confirmed chapter, book and year.'
        elif (rule == 'REFERENCE_REVIEW' and states.get('source') == 'needs review'
              and 'Check publication type or locator' in row['review']
              and message in ('Review journal and volume manually', 'Review source type or year')):
            action, reason = 'linked', 'Covered by source verification. Leave text unchanged.'
        elif (rule == 'VOLUME_ISSUE_FORMAT' and states.get('source_type') == 'patent'
              and re.search(r'\bpatent\s+$', body[:start], re.I)):
            action, reason = 'skip', 'Patent identifier, not a journal issue.'
        elif (rule == 'TITLE_SEPARATOR' and boundary is not None
              and text[boundary] == RULES['title_separator']
              and (not blocked or states['title'] in ('matched', 'equivalent', 'printed')
                   or layout.get('kind') in ('journal', 'article'))):
            action, reason = 'skip', 'Printed title already has the required separator.'
        elif blocked:
            reason = 'Check ' + ', '.join(sorted(blocked))
        elif (rule == 'TITLE_SEPARATOR' and boundary is not None and boundary == start
              and states['title'] in ('matched', 'equivalent')):
            action, replacement = 'preview', RULES['title_separator']
        elif rule == 'DOI_HTTPS' and row['doi_status'] == 'matched' and token:
            if token.identifier and not find_doi(text[token.end:]) and not any(
                    f['rule_id'] == 'DOI_TITLE_MISMATCH' for f in findings):
                start, end = token.start, token.end
                action, replacement = 'preview', RULES['doi_prefix'] + token.identifier
        elif rule == 'REFERENCE_REVIEW' and message in (
                'Review journal and volume manually', 'Review source type or year'):
            year = YEAR.search(body)
            if (confirmed_structure(body, row, work)
                    and (message != 'Review source type or year'
                         or (year and year.group() == fields.get('year') and 'year' not in disputed))):
                action, reason = 'skip', 'Confirmed source structure. No volume edit needed.'
        elif rule == 'LOCATOR_REVIEW' and states.get('locator') == 'article_number':
            action, reason = 'skip', 'Metadata confirms the printed article number.'
        elif rule == 'LOCATOR_REVIEW' and states.get('locator') == 'page':
            action, reason = 'skip', 'Metadata confirms the printed page number.'
        elif rule.endswith('_ITALICS') or rule in ('VOLUME_ISSUE_FORMAT', 'ARTICLE_NUMBER_FORMAT'):
            action = 'approve'
        elif (rule == 'AUTHOR_SERIAL_COMMA' and start not in edits
              and re.fullmatch(r',\s+and\s+', text[start:end], re.I)
              and printed_author_list(body, fields)):
            action, replacement = 'preview', text[start + 1:end]
        elif rule in ('YEAR_PUNCTUATION', 'FINAL_STOP', 'VOLUME_SEPARATOR',
                      'AUTHOR_SERIAL_COMMA') and start in edits:
            if rule != 'YEAR_PUNCTUATION' or len(YEAR.findall(body)) == 1:
                action = 'auto'
        op = dict(rule=rule, action=action, reason=reason, start=start, end=end,
                  original=text[start:end] if start is not None else None,
                  fields=list(dependencies), source='IJVSS + field checks',
                  confidence='high' if action in ('auto', 'preview') else 'unrated')
        if rule == 'REFERENCE_REVIEW' and message in (
                'Review journal and volume manually', 'Review source type or year'):
            op['evidence_only'] = True
        if action == 'auto':
            op['edit'] = edits[start]
            before, after = op['edit']['before'], op['edit']['after']
            offset = start - text.index(before)
            op['change'] = {'start': start, 'end': start + 1,
                            'replacement': after[offset:offset + 1 + len(after) - len(before)]}
        elif action == 'approve' and rule.endswith('_ITALICS'):
            op['change'] = {'start': start, 'end': end, 'italic': rule != 'TITLE_ITALICS'}
        if replacement is not None:
            op['replacement'] = replacement
        operations.append(op)
    formatting = any(op['action'] in ('approve', 'review') for op in operations)
    omitted = [name for name, state in states.items() if state == 'omitted']
    preview = any(op['action'] == 'preview' for op in operations)
    return dict(operations=operations, omitted=omitted, evidence=evidence(row, work),
                needs_action=preview or formatting or bool(verify),
                verification=verify, formatting_review=formatting,
                needs_review=formatting or bool(verify))
