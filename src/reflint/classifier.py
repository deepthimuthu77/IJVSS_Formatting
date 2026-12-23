"""Versioned inference data for the word and character TF-IDF classifier."""
import json
from pathlib import Path
import warnings


FORMAT = 'reflint-tfidf-logistic-1'
DEFAULT_MODEL = Path(__file__).resolve().parents[2] / 'data/reference_type_logistic.npz'


def build_features(vocabularies=None):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import FeatureUnion

    vocabularies = vocabularies or {}
    return FeatureUnion([
        (name, TfidfVectorizer(analyzer=name, ngram_range=span, sublinear_tf=True,
                               vocabulary=vocabularies.get(name)))
        for name, span in [('word', (1, 2)), ('char', (3, 5))]
    ])


def save_model(path, artifact):
    import numpy as np

    path = Path(path)
    if path.suffix == '.joblib':
        import joblib
        joblib.dump(artifact, path)
        return
    if path.suffix != '.npz':
        raise ValueError('Choose .npz for portable inference or .joblib for a trusted local experiment.')
    classifier = artifact['classifier']
    arrays = dict(format=FORMAT, classes=np.asarray(classifier.classes_, dtype=str),
                  coefficients=classifier.coef_, intercept=classifier.intercept_)
    expected = dict(build_features().transformer_list)
    transforms = artifact['features'].transformer_list
    if [name for name, _ in transforms] != list(expected):
        raise ValueError('Unexpected TF-IDF feature order.')
    for name, vectorizer in transforms:
        params = vectorizer.get_params()
        params['vocabulary'] = None
        if params != expected[name].get_params():
            raise ValueError('Unexpected TF-IDF configuration for ' + name)
        # UTF-8 keeps storage proportional to actual token lengths.
        tokens = sorted(vectorizer.vocabulary_, key=vectorizer.vocabulary_.get)
        raw = json.dumps(tokens, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        arrays[name + '_tokens'] = np.frombuffer(raw, dtype=np.uint8)
        arrays[name + '_idf'] = vectorizer.idf_
    np.savez_compressed(path, **arrays)


def load_model(path):
    path = Path(path)
    if path.suffix == '.joblib':
        # Explicit legacy files must be trusted and match the installed runtime.
        import joblib
        from sklearn.exceptions import InconsistentVersionWarning
        with warnings.catch_warnings():
            warnings.simplefilter('error', InconsistentVersionWarning)
            return joblib.load(path)
    if path.suffix != '.npz':
        raise ValueError('Expected a RefLint .npz or trusted .joblib model.')

    import numpy as np
    from sklearn.linear_model import LogisticRegression

    with np.load(path, allow_pickle=False) as arrays:
        if arrays['format'].item() != FORMAT:
            raise ValueError('Unknown RefLint classifier format.')
        vocabularies = {name: json.loads(arrays[name + '_tokens'].tobytes()) for name in ('word', 'char')}
        features = build_features(vocabularies)
        width = 0
        for name, vectorizer in features.transformer_list:
            weights = arrays[name + '_idf']
            if weights.shape != (len(vocabularies[name]),) or not np.isfinite(weights).all():
                raise ValueError('Invalid TF-IDF weights for ' + name)
            vectorizer.idf_ = weights
            width += weights.size
        model = LogisticRegression()
        model.classes_ = arrays['classes']
        model.coef_ = arrays['coefficients']
        model.intercept_ = arrays['intercept']
        model.n_features_in_ = width
        count = model.classes_.size
        rows = 1 if count == 2 else count
        if (count < 2 or model.classes_.shape != (count,) or model.classes_.dtype.kind != 'U'
                or model.coef_.shape != (rows, width) or model.intercept_.shape != (rows,)
                or not np.isfinite(model.coef_).all() or not np.isfinite(model.intercept_).all()):
            raise ValueError('Invalid reference classifier parameters.')
        return {'features': features, 'classifier': model}
