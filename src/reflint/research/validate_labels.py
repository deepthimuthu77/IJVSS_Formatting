"""Validate generated and editor-supplied corrected references."""
import argparse
import json
from collections import Counter
from pathlib import Path

from ..formatting.findings import validate_reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    args = parser.parse_args()
    rows = json.loads(args.dataset.read_text(encoding='utf8'))
    checked = passed = 0
    categories = Counter()
    unresolved = []
    for row in rows:
        corrected = row.get('corrected_reference') or row.get('generated_correction')
        if not corrected:
            continue
        checked += 1
        findings = validate_reference(corrected, [False] * len(corrected))
        errors = [f for f in findings if f.severity == 'error'
                  and f.rule_id not in ('JOURNAL_ITALICS', 'TITLE_ITALICS')]
        if not errors:
            passed += 1
        else:
            unresolved.append({'record_id': row.get('record_id'),
                               'findings': [f.message for f in errors]})
            categories.update(f.rule_id for f in errors)
    print(json.dumps({'checked': checked, 'passed': passed,
                      'still_failing': checked - passed,
                      'remaining_categories': dict(categories),
                      'unresolved_examples': unresolved[:20]}, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
