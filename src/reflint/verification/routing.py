"""Prioritize pending checks without changing edit eligibility or clearance."""

# New or unrecognized holds default to editorial attention.
EVIDENCE_GAPS = frozenset({
    'Insufficient matching title, author and year evidence',
    'Unconfirmed author boundary', 'Unconfirmed title and venue boundary',
    'Check source type, title boundary and locator', 'Check publication type or locator',
    'Check title and venue boundary', 'Check page versus article number',
    'Check publication venue', 'Check title', 'Check author names',
    'Check report number', 'Check standard identifier', 'Check patent identifier',
    'Check thesis institution', 'Check manual edition', 'Check website address',
    'Check publication details before using the suggested DOI',
    'Multiple DOI candidates match the title, authors and year',
    'Check invalid DOI candidate data from Crossref',
    'DOI metadata unavailable',
})


def route_review(row):
    box = row['glassbox']
    editorial, pending = [], []
    for reason in box['verification']:
        gap = reason in EVIDENCE_GAPS or (
            box.get('doi_check') == 'retry' and reason == row.get('lookup_message'))
        if reason == 'Check publication venue' and row.get('doi_status') == 'matched':
            if any(f['field'] == 'venue' and f['value'] and f['crossref']
                   for f in row.get('review_fields', [])):
                gap = False
        (pending if gap else editorial).append(reason)
    for op in box['operations']:
        if op['action'] in ('review', 'approve'):
            target = pending if op['action'] == 'review' and op.get('evidence_only') else editorial
            if op['reason'] not in target:
                target.append(op['reason'])
    route = None
    if box['needs_review']:
        route = 'verify-only' if pending and not editorial else 'editorial'
    box.update(review_route=route, editorial_reasons=editorial, verification_uncertainty=pending)
