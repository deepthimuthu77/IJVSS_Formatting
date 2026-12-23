"""Collect public IJVSS bibliographies and build an independent paper-level benchmark."""
import argparse
from collections import Counter
from html import unescape
import io
import json
from pathlib import Path
import re
import time
from urllib.request import Request, urlopen

from .collect_corpus import fetch_page, json_rows
from ..verification.crossref_verify import normal
from .evaluate_manuscripts import DOI_PATTERN, clean_doi, evidence, metrics
from .train_logistic import metadata_tokens
from ..classifier import load_model

BASE = 'https://yanthrika.com/eja/index.php/ijvss'
ISSUES = (142, 156, 112, 113, 90, 4)
MIRRORS = (
    ('aitam-417', 'train', 'https://www.adityatekkali.edu.in/reasearch%26development/ucj/417.pdf'),
    ('aitam-342', 'train', 'https://www.adityatekkali.edu.in/reasearch%26development/ucj/342.pdf'),
    ('aitam-339', 'validation', 'https://www.adityatekkali.edu.in/reasearch%26development/ucj/339.pdf'),
    ('aitam-247', 'test', 'https://www.adityatekkali.edu.in/reasearch%26development/ucj/247.pdf'),
    ('ischolar-175148', 'test', 'https://www.i-scholar.in/index.php/IJVSS/article/download/175148/162409'),
    ('minia-nabhan', 'test', 'https://mc.minia.edu.eg/research/admin/Publications/24904230100338ContentServer.pdf'),
)


def download(url):
    with urlopen(Request(url, headers={'User-Agent': 'RefLint bibliographic research'}), timeout=30) as response:
        return response.read()


def meta(html, name):
    values = re.findall(r'<meta\s+name="' + re.escape(name) + r'"\s+content="([^"]+)"', html, re.I)
    return [unescape(value) for value in values]


def citation_doi(text):
    start = re.search(r'10\.\s*\d{4,9}\s*/\s*', text, re.I)
    if not start:
        return None
    suffix = text[start.start():].strip()
    # References frequently end in a DOI split by PDF line or column layout.
    if re.fullmatch(r'[\w./;:()\-\s]+', suffix) and len(suffix.split()) <= 4:
        match = DOI_PATTERN.match(re.sub(r'\s+', '', suffix))
    else:
        match = DOI_PATTERN.match(suffix)
    return clean_doi(match.group()).casefold() if match else None


def bibliography(pdf):
    from pypdf import PdfReader

    if not pdf.startswith(b'%PDF-'):
        return []
    pages = PdfReader(io.BytesIO(pdf)).pages
    text = '\n'.join(page.extract_text() or '' for page in pages).replace('\u00ad', '')
    heading = re.search(r'^\s*(?:\d+\.?\s+)?references\s*:?\s*$', text, re.I | re.M)
    if not heading:
        return []
    tail = re.split(r'^\s*(?:appendix|author biographies|ijvss authors checklist)\b',
                    text[heading.end():], maxsplit=1, flags=re.I | re.M)[0]
    tail = re.sub(r'^.*(?:Int\. J\. Vehicle Structures.*\d|©.*Carbon Magics).*$', '', tail, flags=re.M)
    parts = list(re.finditer(r'^\s*\[\s*(\d+)\s*\]\s*', tail, re.M))
    rows = []
    for index, match in enumerate(parts):
        if int(match[1]) != index + 1:
            break
        end = parts[index + 1].start() if index + 1 < len(parts) else len(tail)
        raw = re.sub(r'\s+', ' ', tail[match.end():end]).strip()
        if len(raw) >= 24:
            rows.append(dict(number=index + 1, text=raw, work_id=citation_doi(raw)))
    return rows if len(rows) >= 3 else []


def collect(directory):
    output = directory / 'papers.jsonl'
    seen = {row['paper_id'] for row in json_rows(output)} if output.exists() else set()
    with output.open('a', encoding='utf-8') as stream:
        for index, issue in enumerate(ISSUES):
            split = 'test' if index in (0, 3) else 'validation' if index == 2 else 'train'
            html = download(f'{BASE}/issue/view/{issue}').decode()
            links = list(dict.fromkeys(re.findall(re.escape(BASE) + r'/article/view/\d+', html)))
            kept = 0
            for url in links:
                paper = url.rsplit('/', 1)[-1]
                if paper in seen:
                    kept += 1
                else:
                    try:
                        article = download(url).decode()
                        rights = meta(article, 'DC.Rights')
                        license_url = next((v for v in rights if 'creativecommons.org/licenses/by/' in v), None)
                        pdf_urls = meta(article, 'citation_pdf_url')
                        if not license_url or not pdf_urls:
                            continue
                        refs = bibliography(download(pdf_urls[0]))
                    except (OSError, ValueError) as exc:
                        print(f'Skipped {paper}: {exc}', flush=True)
                        continue
                    if not refs:
                        continue
                    record = dict(paper_id=paper, issue=issue, split=split, source_url=url,
                                  license=license_url, references=refs,
                                  title=next(iter(meta(article, 'citation_title')), ''))
                    stream.write(json.dumps(record, ensure_ascii=False) + '\n')
                    stream.flush()
                    seen.add(paper)
                    kept += 1
                    print(f'{split} paper {paper}: {len(refs)} references', flush=True)
                    time.sleep(.4)
                if kept >= 5:
                    break


def collect_mirrors(directory):
    output = directory / 'papers.jsonl'
    seen = {row['paper_id'] for row in json_rows(output)} if output.exists() else set()
    with output.open('a', encoding='utf-8') as stream:
        for paper, split, url in MIRRORS:
            if paper in seen:
                continue
            try:
                refs = bibliography(download(url))
            except (OSError, ValueError) as exc:
                print(f'Skipped {paper}: {exc}', flush=True)
                continue
            print(f'{split} paper {paper}: {len(refs)} references', flush=True)
            if refs:
                stream.write(json.dumps(dict(paper_id=paper, split=split, source_url=url,
                                             references=refs), ensure_ascii=False) + '\n')
                stream.flush()


def label(directory):
    papers = list(json_rows(directory / 'papers.jsonl'))
    split_by_mirror = {paper: split for paper, split, _ in MIRRORS}
    for paper in papers:
        paper['split'] = split_by_mirror.get(paper['paper_id'], paper['split'])
    path = directory / 'metadata.jsonl'
    cached = {r['key']: r['work'] for r in json_rows(path)} if path.exists() else {}
    for paper in papers:
        for ref in paper['references']:
            ref['work_id'] = citation_doi(ref['text'])
    dois = sorted({r['work_id'] for p in papers for r in p['references'] if r['work_id']} - cached.keys())
    with path.open('a', encoding='utf-8') as output:
        for start in range(0, len(dois), 20):
            group = dois[start:start + 20]
            query = ','.join(f'doi:{doi}' for doi in group)
            items = fetch_page({'filter': query, 'rows': len(group)}, None)
            found = {w['DOI'].casefold(): w for w in items}
            for doi in group:
                cached[doi] = found.get(doi)
                output.write(json.dumps(dict(key=doi, work=cached[doi]), ensure_ascii=False) + '\n')
            output.flush()
            print(f'Metadata: {min(start + 20, len(dois))}/{len(dois)}', flush=True)
    with (directory / 'labeled_references.jsonl').open('w', encoding='utf-8') as output:
        for paper in papers:
            origin = {k: v for k, v in paper.items() if k != 'references'}
            for ref in paper['references']:
                if reviewed := ref.get('reviewed'):
                    row = dict(**origin, number=ref['number'], text=ref['text'],
                               work_id=ref['work_id'] or citation_doi(reviewed['evidence_url']),
                               reference_type=reviewed['reference_type'],
                               evidence=reviewed['evidence_url'],
                               cited_title=normal(reviewed['cited_title']))
                    output.write(json.dumps(row, ensure_ascii=False) + '\n')
                    continue
                label, reason = evidence(ref['text'], {'fields': {}}, ref['work_id'], cached)
                work = cached.get(ref['work_id']) or {}
                prefix = re.split(r'https?://|\bdoi\s*:', ref['text'], maxsplit=1, flags=re.I)[0]
                range_printed = re.search(r',\s*(?:pp?\.\s*)?\d+\s*[-–]\s*\d+\s*[.,]?\s*$', prefix)
                if (not label and reason == 'Metadata does not distinguish a supported type or locator'
                        and work.get('type') == 'journal-article' and range_printed):
                    label, reason = 'journal', 'DOI and title match Crossref journal type; page range printed in citation'
                if len(re.findall(r'https?://(?:dx\.)?doi\.org/', ref['text'], re.I)) > 1:
                    label, reason = None, 'PDF extraction appears to merge citation lines'
                source_title = normal(next(iter(work.get('title') or []), ''))
                row = dict(**origin, **ref, reference_type=label, evidence=reason,
                           cited_title=source_title)
                output.write(json.dumps(row, ensure_ascii=False) + '\n')


def expand(directory, pilot, samples):
    previous = list(json_rows(pilot / 'papers.jsonl'))
    additions = list(json_rows(samples))
    ids = [paper['paper_id'] for paper in previous + additions]
    if len(ids) != len(set(ids)):
        raise ValueError('Each source paper must appear only once.')
    papers = [paper for paper in previous if paper['split'] != 'test'] + additions
    (directory / 'papers.jsonl').write_text(
        ''.join(json.dumps(paper, ensure_ascii=False) + '\n' for paper in papers), encoding='utf-8')
    if not (directory / 'metadata.jsonl').exists():
        (directory / 'metadata.jsonl').write_bytes((pilot / 'metadata.jsonl').read_bytes())


def prepare(directory, corpora, previous_labels=None):
    rows = list(json_rows(directory / 'labeled_references.jsonl'))
    known_dois, known_titles = set(), set()
    for corpus in corpora:
        for work in json_rows(corpus / 'works.jsonl'):
            known_dois.add(work['work_id'])
            known_titles.add(normal(work['title']))
    def keys(row):
        return {x for x in (row['work_id'], row['cited_title']) if x}
    if previous_labels:
        for row in json_rows(previous_labels):
            if row['reference_type']:
                known_dois.add(row['work_id'])
                known_titles.add(row['cited_title'])
    reserved = {value for row in rows if row['split'] == 'test' for value in keys(row)}
    validation = {value for row in rows if row['split'] == 'validation' for value in keys(row)}
    blocked = blocked_pilot_titles(corpora[0], reserved | validation) | reserved | validation
    with (directory / 'training.jsonl').open('w', encoding='utf-8') as output:
        for row in json_rows(corpora[0] / 'citations.jsonl'):
            if row['split'] == 'train' and row['work_id'] not in blocked:
                output.write(json.dumps(row, ensure_ascii=False) + '\n')
        seen = set()
        for row in rows:
            split = row['split']
            own = keys(row)
            if not row['reference_type'] or (split != 'test' and own & reserved):
                continue
            if split == 'train' and own & validation:
                continue
            if split == 'test' and own & (known_dois | known_titles):
                continue
            identity = row['work_id'] or row['cited_title']
            if (identity, split) in seen:
                continue
            seen.add((identity, split))
            item = {k: row[k] for k in ('work_id', 'text', 'reference_type', 'split', 'paper_id', 'number')}
            item['work_id'] = identity
            for _ in range(8 if split == 'train' else 1):
                output.write(json.dumps(item, ensure_ascii=False) + '\n')
    counts = Counter(split for _, split in seen)
    audit = dict(papers_by_split={split: len({r['paper_id'] for r in rows if r['split'] == split})
                                 for split in ('train', 'validation', 'test')},
                 extracted_references=len(rows),
                 verified_labels=sum(bool(r['reference_type']) for r in rows),
                 verified_types=Counter(r['reference_type'] for r in rows if r['reference_type']),
                 distinct_real_works_used=counts,
                 unverified_reasons=Counter(r['evidence'] for r in rows if not r['reference_type']))
    (directory / 'audit.json').write_text(json.dumps(audit, indent=2) + '\n')
    print('Real works included:', counts, flush=True)


def blocked_pilot_titles(corpus, reserved):
    return {w['work_id'] for w in json_rows(corpus / 'works.jsonl') if normal(w['title']) in reserved}


def compare(directory, models):
    holdout = [dict(expected=r['reference_type'], **r)
               for r in json_rows(directory / 'training.jsonl') if r['split'] == 'test']
    texts = [r['text'] + ' ' + metadata_tokens(r['text']) for r in holdout]
    report = {}
    for path in models:
        artifact = load_model(path)
        prediction = artifact['classifier'].predict(artifact['features'].transform(texts))
        report[path.parent.name] = metrics(holdout, prediction)
        paper_ids = {row.get('paper_id') for row in holdout}
        report[path.parent.name]['by_paper'] = {
            paper: metrics([row for row in holdout if row.get('paper_id') == paper],
                           [p for row, p in zip(holdout, prediction) if row.get('paper_id') == paper])
            for paper in sorted(paper_ids - {None})
        }
        for row, kind in zip(holdout, prediction):
            row.setdefault('predictions', {})[path.parent.name] = str(kind)
    (directory / 'comparison.json').write_text(json.dumps(report, indent=2) + '\n')
    (directory / 'test_predictions.json').write_text(json.dumps(holdout, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps({name: {k: v for k, v in result.items() if k in ('references','accuracy','macro_f1')}
                      for name, result in report.items()}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['collect', 'mirrors', 'expand', 'label', 'prepare', 'compare'])
    parser.add_argument('--output', type=Path, default=Path('data/corpus_ijvss'))
    parser.add_argument('--corpus', type=Path, action='append', default=[])
    parser.add_argument('--model', type=Path, action='append', default=[])
    parser.add_argument('--pilot', type=Path)
    parser.add_argument('--samples', type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.stage == 'prepare':
        if not args.corpus:
            parser.error('prepare requires at least one --corpus.')
        prepare(args.output, args.corpus, args.pilot / 'labeled_references.jsonl' if args.pilot else None)
    elif args.stage == 'expand':
        if not args.pilot or not args.samples or args.output.resolve() == args.pilot.resolve():
            parser.error('expand requires --pilot and --samples, and a separate --output directory.')
        expand(args.output, args.pilot, args.samples)
    elif args.stage == 'compare':
        compare(args.output, args.model)
    else:
        {'collect': collect, 'mirrors': collect_mirrors, 'label': label}[args.stage](args.output)


if __name__ == '__main__':
    main()
