"""Promote triage records when Crossref returns a high-confidence match."""
import argparse
import json
import os
import sqlite3
import tempfile
from pathlib import Path

from ..parsing.reference_parser import parse_reference
from ..verification.resolver import Resolver


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('--cache', type=Path, default=Path('data/crossref_cache.sqlite3'))
    args = parser.parse_args()
    rows = json.loads(args.dataset.read_text(encoding='utf8'))
    connection = sqlite3.connect(args.cache)
    resolver = Resolver()
    counts = {}
    try:
        for row in rows:
            if row.get('triage_status') not in ('metadata_conflict', 'needs_editor_review'):
                continue
            text = row.get('corrected_reference') or row.get('generated_correction') or row.get('original_reference', '')
            parsed = parse_reference(text, [False] * len(text))
            result = resolver.resolve(parsed, connection)
            row['resolver_result'] = result.to_dict()
            if result.confidence == 'high':
                row['triage_status'] = 'auto_approved'
            counts[row['triage_status']] = counts.get(row['triage_status'], 0) + 1
    finally:
        connection.close()
    fd, temp = tempfile.mkstemp(dir=args.dataset.parent, suffix='.json.tmp')
    with os.fdopen(fd, 'w', encoding='utf8') as handle:
        json.dump(rows, handle, ensure_ascii=False, indent=2); handle.write('\n')
    os.replace(temp, args.dataset)
    print(json.dumps(counts, indent=2))


if __name__ == '__main__': main()
