"""Suggest labels for dataset records using the approved formatting rules."""
import argparse
import json
from pathlib import Path

from ..formatting.autofix import corrections
from ..formatting.check import check
from .review_dataset import save_records


def suggest(record):
    if record.get('review_status') == 'reviewed':
        return record
    text = record['original_reference']
    flags = [False] * len(text)
    for field in record['fields'].values():
        flags[field['start']:field['end']] = field['italics']
    issues = check(text, flags, 'comma')
    edits = corrections(text, flags, 'comma')
    proposed = ''.join(edits.get(i, char) for i, char in enumerate(text))
    updated_flags = []
    for i, flag in enumerate(flags):
        updated_flags.extend([flag]*len(edits.get(i, text[i])))
    remaining = check(proposed, updated_flags, 'comma')
    uncertain = (record['reference_type'] in ('unknown', 'book', 'thesis', 'conference')
                 or bool(record['review_reasons'])
                 or any(message.startswith('Review') for message in remaining))
    label = 'ambiguous' if uncertain else 'incorrect' if issues else 'correct'
    return dict(record, editor_label=label, label_source='automated_suggestion',
                review_status='needs_editor_review',
                error_categories=issues,
                corrected_reference=proposed if proposed != text else None,
                remaining_findings=remaining)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.resolve() == args.dataset.resolve():
        parser.error('Choose a new output file to preserve existing labels')
    records = [suggest(json.loads(line)) for line in args.dataset.read_text(encoding='utf8').splitlines() if line.strip()]
    save_records(args.output, records)
    from collections import Counter
    print(dict(Counter(record['editor_label'] for record in records)))


if __name__ == '__main__':
    main()
