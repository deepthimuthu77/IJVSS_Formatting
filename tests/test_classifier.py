import tempfile
import unittest
import warnings
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

from reflint.addin_api import load_fallback
from reflint.classifier import DEFAULT_MODEL, build_features, load_model, save_model


class ClassifierTests(unittest.TestCase):
    def test_bundled_model_loads_without_warnings_and_abstains(self):
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            fallback = load_fallback(DEFAULT_MODEL)
            self.assertIsNotNone(fallback)
            confident, uncertain = fallback.suggest([
                'A. Rao. 2024. Synthetic design, IEEE Access, 8(2), 12-23.',
                'A. Rao. 2024. Synthetic design.',
            ])
        self.assertEqual(confident[0], 'journal')
        self.assertAlmostEqual(confident[1], 0.9938314036789674, places=10)
        self.assertIsNone(uncertain)

    def test_export_preserves_feature_order_and_probabilities(self):
        texts = ['Study of road safety', 'A. García. Tyres, 3–7.', 'City proceedings',
                 'Conference on engines', 'PhD thesis', 'Dissertation on road wear']
        features = build_features()
        model = LogisticRegression().fit(features.fit_transform(texts),
                                         ['journal', 'journal', 'conference', 'conference', 'thesis', 'thesis'])
        samples = ['García. Road safety.', 'PhD thesis, 3–7.', 'New conference']
        expected = model.predict_proba(features.transform(samples))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.npz'
            save_model(path, {'features': features, 'classifier': model})
            restored = load_model(path)
            features.transformer_list.reverse()
            with self.assertRaisesRegex(ValueError, 'feature order'):
                save_model(path, {'features': features, 'classifier': model})
        np.testing.assert_array_equal(restored['classifier'].classes_, model.classes_)
        actual = restored['classifier'].predict_proba(restored['features'].transform(samples))
        np.testing.assert_allclose(actual, expected, rtol=1e-12)

    def test_invalid_archive_leaves_rule_checks_available(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.npz'
            np.savez(path, format='unknown')
            with self.assertLogs('reflint.addin_api', 'WARNING'):
                self.assertIsNone(load_fallback(path))
