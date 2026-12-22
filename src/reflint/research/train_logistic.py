"""Train the reference-type Logistic Regression classifier."""
import argparse
import json
import re
from pathlib import Path


def metadata_tokens(text):
    """Add explicit tokens for bibliographic patterns the model should learn."""
    markers = []
    patterns = {
        'HAS_DOI': r'10\.\d{4,9}/', 'HAS_PROC': r'\bproc(?:eedings)?\b|conference|convention',
        'HAS_ISBN': r'\bisbn\b', 'HAS_EDITOR': r'\beds?\.?\b',
        'HAS_ARTICLE_NUMBER': r'art(?:icle)?\.?\s*no\.?',
        'HAS_PAGE_RANGE': r'\b\d+\s*[-–]\s*\d+\b',
        'HAS_VOLUME': r'\bvol(?:ume)?\.?\s*\d|\b\d+\(\d+\)',
        'HAS_THESIS': r'\b(?:thesis|dissertation|ph\.?d\.?)\b',
        'HAS_ET_AL': r'\bet al\.?\b',
    }
    for marker, pattern in patterns.items():
        if re.search(pattern, text, re.I): markers.append(marker)
    return ' '.join(markers)


def main():
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.linear_model import LogisticRegression
        from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
        from sklearn.model_selection import train_test_split, StratifiedKFold, cross_val_score
        from sklearn.pipeline import FeatureUnion
        import joblib
    except ImportError as exc:
        raise SystemExit('Install dependencies first: python3 -m pip install -r requirements.txt') from exc

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('--corpus', action='store_true',
                        help='Read generated citation JSONL with predefined work-level splits')
    parser.add_argument('--model', type=Path, default=Path('data/reference_type_logistic.joblib'))
    parser.add_argument('--metrics', type=Path, help='Save the evaluation report as JSON')
    args = parser.parse_args()
    raw = args.dataset.read_text(encoding='utf8')
    if args.corpus:
        records = [json.loads(line) for line in raw.splitlines() if line.strip()]
        partitions = {'train': [], 'validation': [], 'test': []}
        work_splits = {}
        for row in records:
            split = row['split']
            if work_splits.setdefault(row['work_id'], split) != split:
                parser.error(f"Work appears in multiple splits: {row['work_id']}")
            partitions[split].append((row['text'], row['reference_type']))
        if any(not rows for rows in partitions.values()):
            parser.error('Corpus requires train, validation and test records.')
        x_train, y_train = prepare(partitions['train'])
        x_validation, y_validation = prepare(partitions['validation'])
        x_test, y_test = prepare(partitions['test'])
    else:
        records = json.loads(raw)
        rows = [(r['original_reference'], r['reference_type'])
                for r in records if r.get('original_reference') and r.get('reference_type')]
        texts, labels = prepare(rows)
        x_train, x_test, y_train, y_test = train_test_split(
            texts, labels, test_size=.2, random_state=42, stratify=labels)
    features = FeatureUnion([
        ('word', TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True)),
        ('char', TfidfVectorizer(analyzer='char', ngram_range=(3, 5), min_df=1, sublinear_tf=True)),
    ])
    train_matrix = features.fit_transform(x_train)
    if args.corpus:
        validation_matrix = features.transform(x_validation)
    best_c, best_score = 1.0, -1.0
    for c in (.1, .5, 1.0, 2.0, 10.0):
        candidate = LogisticRegression(C=c, max_iter=2000, class_weight='balanced', random_state=42)
        if args.corpus:
            candidate.fit(train_matrix, y_train)
            predicted = candidate.predict(validation_matrix)
            score = classification_report(y_validation, predicted, output_dict=True,
                                          zero_division=0)['macro avg']['f1-score']
        else:
            cv = StratifiedKFold(5, shuffle=True, random_state=42)
            score = cross_val_score(candidate, train_matrix, y_train, cv=cv, scoring='f1_macro').mean()
        if score > best_score:
            best_c, best_score = c, score
    classifier = LogisticRegression(C=best_c, max_iter=2000, class_weight='balanced', random_state=42)
    classifier.fit(train_matrix, y_train)
    predictions = classifier.predict(features.transform(x_test))
    report = classification_report(y_test, predictions, output_dict=True, zero_division=0)
    artifact = {'features': features, 'classifier': classifier}
    args.model.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, args.model)
    metrics = json.dumps({'records': len(records) if args.corpus else len(rows),
                      'train': len(x_train), 'test': len(x_test),
                      'accuracy': round(float(accuracy_score(y_test, predictions)), 3),
                      'macro_f1': round(float(report['macro avg']['f1-score']), 3),
                      'selected_C': best_c, 'validation_macro_f1': round(float(best_score), 3),
                      'classes': list(classifier.classes_), 'model': str(args.model),
                      'per_class': {str(label): report[str(label)] for label in classifier.classes_
                                    if str(label) in report},
                      'confusion_matrix': confusion_matrix(y_test, predictions,
                                                           labels=classifier.classes_).tolist()}, indent=2)
    if args.metrics:
        args.metrics.parent.mkdir(parents=True, exist_ok=True)
        args.metrics.write_text(metrics + '\n', encoding='utf-8')
    print(metrics)


def prepare(rows):
    return tuple(zip(*[(text + ' ' + metadata_tokens(text), label) for text, label in rows]))


if __name__ == '__main__':
    main()
