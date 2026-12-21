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
    parser.add_argument('--model', type=Path, default=Path('data/reference_type_logistic.joblib'))
    args = parser.parse_args()
    records = json.loads(args.dataset.read_text(encoding='utf8'))
    rows = [(r.get('original_reference', ''), r.get('reference_type'))
            for r in records if r.get('original_reference') and r.get('reference_type')]
    texts, labels = zip(*[(text + ' ' + metadata_tokens(text), label) for text, label in rows])
    x_train, x_test, y_train, y_test = train_test_split(
        texts, labels, test_size=.2, random_state=42, stratify=labels)
    features = FeatureUnion([
        ('word', TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True)),
        ('char', TfidfVectorizer(analyzer='char', ngram_range=(3, 5), min_df=1, sublinear_tf=True)),
    ])
    train_matrix = features.fit_transform(x_train)
    best_c, best_score = 1.0, -1.0
    for c in (.1, .5, 1.0, 2.0, 10.0):
        candidate = LogisticRegression(C=c, max_iter=2000, class_weight='balanced', random_state=42)
        scores = cross_val_score(candidate, train_matrix, y_train, cv=StratifiedKFold(5, shuffle=True, random_state=42), scoring='f1_macro')
        if scores.mean() > best_score:
            best_c, best_score = c, scores.mean()
    classifier = LogisticRegression(C=best_c, max_iter=2000, class_weight='balanced', random_state=42)
    classifier.fit(train_matrix, y_train)
    predictions = classifier.predict(features.transform(x_test))
    report = classification_report(y_test, predictions, output_dict=True, zero_division=0)
    artifact = {'features': features, 'classifier': classifier}
    args.model.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, args.model)
    print(json.dumps({'records': len(rows), 'train': len(x_train), 'test': len(x_test),
                      'accuracy': round(float(accuracy_score(y_test, predictions)), 3),
                      'macro_f1': round(float(report['macro avg']['f1-score']), 3),
                      'selected_C': best_c, 'validation_macro_f1': round(float(best_score), 3),
                      'classes': list(classifier.classes_), 'model': str(args.model),
                      'confusion_matrix': confusion_matrix(y_test, predictions,
                                                           labels=classifier.classes_).tolist()}, indent=2))


if __name__ == '__main__':
    main()
