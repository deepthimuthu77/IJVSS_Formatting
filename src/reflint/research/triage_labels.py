"""Route reference labels into automatic approval and manual-review queues."""
import argparse
import json
import os
import re
import tempfile
from pathlib import Path

from ..formatting.findings import validate_reference


def triage(row):
    text = row.get('corrected_reference') or row.get('generated_correction') or row.get('original_reference', '')
    findings = validate_reference(text, [False] * len(text))
    errors = [f for f in findings if f.severity == 'error'
              and f.rule_id not in ('JOURNAL_ITALICS', 'TITLE_ITALICS')]
    reasons = row.get('review_reasons', [])
    has_doi = bool(re.search(r'10\.\d{4,9}/', text, re.I))
    if row.get('review_status') == 'labelled_in_chat':
        return 'editor_approved'
    if row.get('reference_type') == 'unknown':
        return 'needs_editor_review'
    if reasons:
        return 'metadata_conflict'
    if not errors and has_doi:
        return 'auto_approved'
    if not has_doi and not errors:
        return 'no_doi_available'
    return 'needs_editor_review'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    args = parser.parse_args()
    rows = json.loads(args.dataset.read_text(encoding='utf8'))
    counts = {}
    for row in rows:
        status = triage(row)
        row['triage_status'] = status
        counts[status] = counts.get(status, 0) + 1
    fd, temp = tempfile.mkstemp(dir=args.dataset.parent, suffix='.json.tmp')
    with os.fdopen(fd, 'w', encoding='utf8') as handle:
        json.dump(rows, handle, ensure_ascii=False, indent=2); handle.write('\n')
    os.replace(temp, args.dataset)
    print(json.dumps({'total': len(rows), 'counts': counts}, indent=2))


if __name__ == '__main__': main()
