"""Compare two saved extraction runs against independent, partial reference labels."""
import argparse
import json
from pathlib import Path
import re
import unicodedata


def normalized(name, value):
    """Use the frozen reference benchmark's field-specific equality rules."""
    if value is None:
        return None
    if isinstance(value, list):
        return tuple(normalized('surname', item) for item in value)
    text = unicodedata.normalize('NFKC', str(value)).casefold()
    if name == 'doi':
        return text.strip().removeprefix('https://doi.org/')
    if name in ('year', 'pages', 'volume', 'issue'):
        return re.sub(r'\s+', '', text.replace('\u2013', '-').replace('\u2014', '-'))
    return ''.join(c for c in text if c.isalnum())


def automatic(box):
    return [(op['rule'], op['change']) for op in box['operations'] if op['action'] == 'auto']


def compare(labels, before, after):
    """Report IDs and field names only. A score gain cannot offset a lost label."""
    if not labels or before.keys() != after.keys() or not labels.keys() <= before.keys():
        raise ValueError('Supply labels and two runs with the same sample IDs.')
    correct = total = held = 0
    regressions = {}
    releases, unknown, false_clears, changed = [], [], [], []
    for sample in sorted(before):
        label = labels.get(sample, {})
        fields = label.get('fields', {})
        required = label.get('must_review', False)
        if not isinstance(fields, dict) or type(required) is not bool or (
                sample in labels and not fields and not required):
            raise ValueError('Each label needs expected fields or a required review.')
        original, candidate = before[sample], after[sample]
        previous, current = original['glassbox'], candidate['glassbox']
        if any(type(box['needs_review']) is not bool for box in (previous, current)):
            raise ValueError('Missing or invalid review decision.')
        held += current['needs_review']
        wrong = False
        for name, value in fields.items():
            expected = normalized(name, value)
            total += 1
            if normalized(name, candidate['fields'].get(name)) == expected:
                correct += 1
            else:
                wrong = True
                if normalized(name, original['fields'].get(name)) == expected:
                    regressions.setdefault(sample, []).append(name)
        if not current['needs_review']:
            if wrong or required:
                false_clears.append(sample)
            if previous['needs_review']:
                releases.append(sample)
                if not fields and not required:
                    unknown.append(sample)
        if automatic(previous) != automatic(current):
            changed.append(sample)
    return dict(samples=len(after), held=held, labelled_fields=total, field_matches=correct,
                released=releases, unlabelled_releases=unknown, false_clears=false_clears,
                regressions=regressions, changed_auto_edits=changed,
                passed=not (unknown or false_clears or regressions or changed))


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate key in benchmark input.')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('labels', 'baseline', 'candidate'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        inputs = [json.loads(p.read_bytes(), object_pairs_hook=unique_keys)
                  for p in (args.labels, args.baseline, args.candidate)]
        report = compare(*inputs)
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        parser.error('Invalid benchmark files. Check the schema, labels and sample IDs.')
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
