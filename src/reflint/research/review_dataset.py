"""Review JSONL reference labels interactively and save progress locally."""
import argparse
import json
import os
from pathlib import Path
import tempfile

LABELS = {'c': 'correct', 'i': 'incorrect', 'a': 'ambiguous'}
TYPES = ('journal', 'article', 'conference', 'book', 'thesis', 'unknown')


def save_records(path, records):
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf8', dir=path.parent,
                                     delete=False) as output:
        temporary = Path(output.name)
        try:
            for record in records:
                output.write(json.dumps(record, ensure_ascii=False) + '\n')
            output.flush()
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    os.replace(temporary, path)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('dataset', type=Path)
    cli.add_argument('--source', help='Only review manuscript IDs containing this text')
    args = cli.parse_args()
    path = args.dataset
    records = [json.loads(line) for line in path.read_text(encoding='utf8').splitlines() if line.strip()]
    for record in records:
        if args.source and args.source.casefold() not in record['manuscript_id'].casefold():
            continue
        if record['review_status'] == 'reviewed':
            continue
        print('\n', record['record_id'], '\n', record['original_reference'])
        print('Candidate type', record['reference_type'])
        print('Fields', ', '.join(f"{key}={value['text']}" for key,value in record['fields'].items()))
        print('Review notes', ', '.join(record['review_reasons']) or 'None')
        choice = input('[c]orrect [i]ncorrect [a]mbiguous [s]kip [q]uit > ').strip().lower()
        if choice == 'q':
            break
        if choice not in LABELS:
            continue
        kind = input(f"Type ({'/'.join(TYPES)}) [{record['reference_type']}] > ").strip()
        if kind and kind not in TYPES:
            print('Unknown type. Entry skipped.')
            continue
        categories = []
        correction = None
        if choice == 'i':
            categories = [v.strip() for v in input('Error categories, comma separated > ').split(',') if v.strip()]
            correction = input('Corrected reference > ').strip()
            if not categories or not correction:
                print('Categories and corrected text are needed. Entry skipped.')
                continue
        record.update(editor_label=LABELS[choice], error_categories=categories,
                      corrected_reference=correction, review_status='reviewed')
        if kind:
            record['reference_type'] = kind
            record['type_status'] = 'editor_reviewed'
        save_records(path, records)


if __name__ == '__main__':
    main()
