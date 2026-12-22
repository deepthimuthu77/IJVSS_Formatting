"""Generate conservative corrected references and refreshed labels."""
import json
import os
import re
import tempfile
from pathlib import Path
from ..formatting.check import JOURNALS, JOURNAL_ABBREVIATIONS

DOI = re.compile(r'(?:https?://doi\.org/|https?://dx\.doi\.org/|doi\s*:\s*)?(10\.\d{4,9}/[^\s]+)', re.I)


def correct(text):
    value = ''.join(ch for ch in text if ch not in '\u200b\u200c\u200d\ufeff\x05')
    categories = []
    # IJVSS author policy removes the serial comma.
    value, n = re.subn(r',\s+and\s+', ' and ', value, count=1, flags=re.I)
    if n: categories.append('Comma present before and in author list')
    # Numeric-only volume, issue, and article notation.
    value, n = re.subn(r'\bvol(?:ume)?\.?\s*(\d+)\s*,\s*no\.?\s*(\d+)\s*,?', r'\1(\2),', value, flags=re.I)
    if n: categories.append('Incorrect volume and issue format')
    value, n = re.subn(r'\bvol(?:ume)?\.?\s*(\d+)\s*,?', r'\1,', value, flags=re.I)
    if n: categories.append('Incorrect volume and issue format')
    value, n = re.subn(r'\bArt(?:icle)?\.?\s*no\.?\s*(\d+)', r'\1', value, flags=re.I)
    if n: categories.append('Incorrect article number format')
    value, n = re.subn(r'\bpp?\.\s*(\d+\s*[-–]\s*\d+)', r'\1', value, flags=re.I)
    if n: categories.append('Incorrect page range format')
    # Normalize DOI links and remove trailing punctuation from the URL only.
    match = DOI.search(value)
    if match:
        doi = match.group(1).rstrip('.,;')
        normalized = 'https://doi.org/' + doi
        old = match.group(0)
        if old != normalized:
            value = value[:match.start()] + normalized + value[match.end():]
            categories.append('Incorrect DOI format')
    # ISBN is lower priority than an available page range.
    if re.search(r'\b\d+\s*[-–]\s*\d+\b', value) and re.search(r'ISBN\s*:?', value, re.I):
        value, n = re.subn(r'[,;]?\s*ISBN\s*:?[\dXx -]+', '', value, flags=re.I)
        if n: categories.append('ISBN retained when page range is available')
    # The approved template uses a comma between title and journal. Use a
    # known journal boundary so punctuation inside the title is not changed.
    year = re.search(r'\b(?:19|20)\d{2}\b', value)
    journal_match = None
    if year:
        for journal in sorted(JOURNALS, key=len, reverse=True):
            match = re.search(re.escape(journal), value[year.end():], re.I)
            if match:
                candidate = year.end() + match.start()
                if journal_match is None or candidate < journal_match.start():
                    journal_match = re.match(r'.*', value[candidate:])
                    journal_start = candidate
    if journal_match and journal_start > year.end():
        prefix = value[:journal_start]
        punctuation = re.search(r'[.]\s*$', prefix)
        if punctuation:
            value = prefix[:punctuation.start()] + ', ' + value[journal_start:]
            categories.append('Incorrect paper title punctuation')
    # Use the preferred abbreviation only for journals with an explicit alias.
    for full, abbreviated in JOURNAL_ABBREVIATIONS.items():
        value, n = re.subn(r'(?<!\w)' + re.escape(full) + r'(?!\w)', abbreviated, value, flags=re.I)
        if n and full.casefold() != abbreviated.casefold():
            categories.append('Incorrect journal name format')
    return re.sub(r'\s{2,}', ' ', value).strip(), list(dict.fromkeys(categories))


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    args = parser.parse_args()
    rows = json.loads(args.source.read_text(encoding='utf8'))
    changed = 0
    for row in rows:
        if row.get('review_status') == 'labelled_in_chat' and row.get('corrected_reference'):
            continue
        original = row.get('original_reference', '')
        corrected, categories = correct(original)
        row['generated_correction'] = corrected
        row['generated_correction_categories'] = categories
        if corrected != original:
            changed += 1
            row['auto_correction_status'] = 'deterministic_correction'
            row['editor_label'] = 'incorrect'
            row['review_status'] = 'needs_editor_review'
            row['label_source'] = 'deterministic_template_rules'
            row['error_categories'] = list(dict.fromkeys(row.get('error_categories', []) + categories))
        else:
            row['auto_correction_status'] = 'no_deterministic_change'
    fd, temp = tempfile.mkstemp(dir=args.source.parent, suffix='.json.tmp')
    with os.fdopen(fd, 'w', encoding='utf8') as handle:
        json.dump(rows, handle, ensure_ascii=False, indent=2); handle.write('\n')
    os.replace(temp, args.source)
    print(f'Generated deterministic corrections for {changed} of {len(rows)} records')


if __name__ == '__main__': main()
