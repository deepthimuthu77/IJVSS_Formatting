"""Evaluate reference classification on unchanged manuscript text."""
import argparse
from collections import Counter
from contextlib import closing
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import sqlite3

from ..formatting.check import entries
from ..verification.crossref_verify import clean_doi, normal, normalize_reference_text, work_year
from ..parsing.reference_parser import parse_reference
from .train_logistic import metadata_tokens
from ..classifier import load_model


DOI_PATTERN = re.compile(r'10\.\d{4,9}/\S+', re.I)
MDPI_PAGINATION_POLICY = 'https://www.mdpi.com/news/784'
MDPI_DOI_POLICY = 'https://blog.mdpi.com/2026/02/03/digital-object-identifiers/'


def manuscript_rows(directory):
    for path in sorted(directory.glob('*.docx')):
        if path.name.startswith('~$'):
            continue
        for number, (text, italics) in enumerate(entries(path), 1):
            parsed = parse_reference(text, italics)
            match = DOI_PATTERN.search(normalize_reference_text(text))
            doi = clean_doi(match.group()).casefold() if match else None
            yield path.stem, number, text, parsed, doi


def manuscript_identities(directory):
    if directory is None:
        return set(), set()
    records = list(manuscript_rows(directory))
    return ({doi for _, _, _, _, doi in records if doi},
            {normal(parsed['fields']['title']['text']) for _, _, _, parsed, _ in records
             if parsed['fields'].get('title', {}).get('text')})


def source_type(work):
    kind = work.get('type')
    if kind == 'journal-article':
        article = str(work.get('article-number') or '').strip()
        pages = (work.get('page') or '').strip()
        if article.isdecimal() and pages in ('', article):
            return 'article'
        if not article and re.fullmatch(r'[A-Za-z]?\d+\s*[-–]\s*[A-Za-z]?\d+', pages):
            return 'journal'
        return None
    return {'proceedings-article': 'conference', 'book': 'book',
            'monograph': 'book', 'book-chapter': 'chapter', 'dissertation': 'thesis'}.get(kind)


def mdpi_number_confirmed(work):
    """Recognise MDPI article numbers deposited in Crossref's page field."""
    doi = work.get('DOI', '').lower()
    year = work_year(work)
    volume, issue, page = (str(work.get(field) or '') for field in ('volume', 'issue', 'page'))
    if (work.get('type') != 'journal-article' or not doi.startswith('10.3390/')
            or year is None or year < 2016
            or not all(re.fullmatch(r'[0-9]+', field) for field in (volume, issue, page))):
        return False
    locator = f'{int(volume)}{int(issue):02d}{int(page):04d}'
    return bool(re.fullmatch(r'10\.3390/[a-z]+0?' + locator, doi))


def evidence(text, parsed, doi, cached):
    if not doi:
        return None, 'No supplied DOI'
    work = cached.get(doi)
    if not work:
        return None, 'DOI metadata missing from local cache'
    if clean_doi(work.get('DOI', '')).casefold() != doi:
        return None, 'Crossref DOI differs'
    source_title = normal(next(iter(work.get('title') or []), ''))
    parsed_title = normal(parsed['fields'].get('title', {}).get('text', ''))
    if (len(source_title) < 12 or
            (f' {source_title} ' not in f' {normal(text)} '
             and (not parsed_title or SequenceMatcher(None, source_title, parsed_title).ratio() < .94))):
        return None, 'Manuscript title does not sufficiently match DOI metadata'
    kind = source_type(work)
    if kind is None and mdpi_number_confirmed(work):
        return 'article', f'Title and DOI match Crossref; article number confirmed by {MDPI_PAGINATION_POLICY} and {MDPI_DOI_POLICY}'
    if kind is None:
        return None, 'Metadata does not distinguish a supported type or locator'
    return kind, 'Title and DOI match Crossref type and locator evidence'


def metrics(rows, predictions):
    from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

    scored = [(row['expected'], predicted) for row, predicted in zip(rows, predictions) if row['expected']]
    if not scored:
        return {'references': 0}
    expected, observed = zip(*scored)
    labels = sorted(set(expected) | set(observed))
    report = classification_report(expected, observed, labels=labels, output_dict=True, zero_division=0)
    return {'references': len(scored), 'accuracy': float(accuracy_score(expected, observed)),
            'classes': labels, 'per_class': {label: report[label] for label in labels},
            'macro_f1': float(sum(report[k]['f1-score'] for k in set(expected)) / len(set(expected))),
            'confusion_matrix': confusion_matrix(expected, observed, labels=labels).tolist()}


def evaluate(directory, cache, models):
    uri = cache.resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        payloads = connection.execute("SELECT key, response FROM crossref_cache WHERE key LIKE 'doi:%'")
        cached = {key[4:]: json.loads(value) for key, value in payloads}
    rows, seen, unique = [], set(), []
    for manuscript, number, text, parsed, doi in manuscript_rows(directory):
        expected, reason = evidence(text, parsed, doi, cached)
        rows.append(dict(manuscript=manuscript, reference=number, original_reference=text, doi=doi,
                         expected=expected, evidence=reason, parser_prediction=parsed['reference_type'],
                         predictions={}))
        identity = doi or normal(text)
        if expected and identity not in seen:
            unique.append(len(rows) - 1)
            seen.add(identity)
    scores = {}
    inputs = [row['original_reference'] + ' ' + metadata_tokens(row['original_reference']) for row in rows]
    predictions = {'rules': [row['parser_prediction'] for row in rows]}
    for path in models:
        artifact = load_model(path)
        matrix = artifact['features'].transform(inputs)
        estimates = artifact['classifier'].predict_proba(matrix)
        classes = artifact['classifier'].classes_
        name = path.parent.name
        predictions[name] = []
        for row, probabilities in zip(rows, estimates):
            best = int(probabilities.argmax())
            label = str(classes[best])
            row['predictions'][name] = {'type': label, 'probability': float(probabilities[best])}
            predictions[name].append(label)
    for name, observed in predictions.items():
        scores[name] = {'unique_works': metrics([rows[i] for i in unique], [observed[i] for i in unique]),
                        'all_scored_occurrences': metrics(rows, observed)}
    return dict(scanned_references=len(rows), scored_references=sum(bool(row['expected']) for row in rows),
                unique_scored_works=len(unique), unscored_reasons=Counter(row['evidence'] for row in rows
                                                                         if not row['expected']),
                supported_types=Counter(rows[i]['expected'] for i in unique),
                models=scores, records=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--cache', required=True, type=Path)
    parser.add_argument('--model', required=True, action='append', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    report = evaluate(args.source, args.cache, args.model)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    summary = {key: value for key, value in report.items() if key != 'records'}
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
