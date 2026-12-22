"""Build an editor-reviewable JSONL dataset from Word manuscripts."""
import argparse
import hashlib
import json
import re
from pathlib import Path

from ..formatting.check import entries
from ..parsing.reference_parser import parse_reference


def normalized(text):
    return ' '.join(re.sub(r'[^\w]+', ' ', text.casefold()).split())


def group_id(text):
    return hashlib.sha256(normalized(text).encode('utf8')).hexdigest()[:16]


def build(paths):
    records = []
    for path in sorted(paths):
        if path.name.startswith('~$') or '-review' in path.stem:
            continue
        for number, (text, italics) in enumerate(entries(path), 1):
            parsed = parse_reference(text, italics)
            records.append({
                'record_id': f'{path.stem}:{number}',
                'manuscript_id': path.stem,
                'reference_number': number,
                'duplicate_group': group_id(text),
                'original_reference': text,
                'reference_type': parsed['reference_type'],
                'type_status': parsed['type_status'],
                'fields': parsed['fields'],
                'review_reasons': parsed['review_reasons'],
                'metadata_status': parsed['metadata_status'],
                'error_categories': [],
                'corrected_reference': None,
                'editor_label': None,
                'review_status': 'unreviewed'
            })
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, nargs='?', default=Path.cwd())
    parser.add_argument('-o', '--output', type=Path,
                        default=Path('data/training_examples.jsonl'))
    args = parser.parse_args()
    paths = sorted(args.source.glob('*.docx')) if args.source.is_dir() else [args.source]
    records = build(paths)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('w', encoding='utf8') as output:
        for record in records:
            output.write(json.dumps(record, ensure_ascii=False) + '\n')
    groups = len({record['duplicate_group'] for record in records})
    print(f'Wrote {len(records)} records in {groups} duplicate groups to {args.output}')


if __name__ == '__main__':
    main()
