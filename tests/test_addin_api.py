import unittest
from unittest.mock import Mock

from reflint.addin_api import ReferenceTypeFallback, scan


class AddinScanTests(unittest.TestCase):
    def test_reference_section_and_counts(self):
        result = scan(['Introduction', 'References',
                       'A. Rao, and B. Das. 2024. Road safety, IEEE Access, 16, 10-20.',
                       'Acknowledgements', 'Other text'])
        self.assertEqual(result['summary']['references'], 1)
        self.assertEqual(result['references'][0]['paragraph_index'], 2)
        self.assertGreater(result['summary']['errors'], 0)

    def test_missing_heading(self):
        with self.assertRaisesRegex(ValueError, 'References heading'):
            scan(['Introduction', 'A. Rao. 2024. Road safety.'])

    def test_numbered_references_heading_is_accepted(self):
        result = scan(['Introduction', '3. References (47)',
                       'A. Rao. 2024. Road safety, IEEE Access, 16, 10-20.'])
        self.assertEqual(result['summary']['references'], 1)

    def test_ml_suggestions_leave_rule_types_and_findings_intact(self):
        unresolved = 'A. Rao. 2024. Aerodynamic design, Aero. Sci. & Tech., 99, 105575.'
        confirmed_by_rules = 'A. Rao. 2024. Road safety, IEEE Access, 16, 10-20.'
        missing_year = 'A. Rao. Aerodynamic design, Aero. Sci. & Tech.'
        paragraphs = ['References', unresolved, confirmed_by_rules, missing_year]
        fallback = Mock()
        fallback.suggest.return_value = [('article', .876)]
        baseline = scan(paragraphs)
        result = scan(paragraphs, fallback)
        fallback.suggest.assert_called_once_with([unresolved])
        proposed, journal, yearless = result['references']
        self.assertEqual((proposed['reference_type'], proposed['reference_type_source']),
                         ('article', 'ml'))
        self.assertEqual(proposed['reference_type_score'], .876)
        self.assertEqual(proposed['findings'], baseline['references'][0]['findings'])
        self.assertEqual(journal, baseline['references'][1])
        self.assertEqual(yearless, baseline['references'][2])
        self.assertEqual(result['summary']['ml_suggestions'], 1)

    def test_fallback_abstains_and_recovers_from_inference_failure(self):
        paragraphs = ['References', 'A. Rao. 2024. Aerodynamic design, 99, 105575.']
        fallback = Mock()
        fallback.suggest.return_value = [None]
        self.assertEqual(scan(paragraphs, fallback), scan(paragraphs))
        fallback.suggest.side_effect = RuntimeError('Model unavailable')
        with self.assertLogs('reflint.addin_api', level='ERROR'):
            self.assertEqual(scan(paragraphs, fallback), scan(paragraphs))

    def test_fallback_requires_minimum_score(self):
        class Scores(list):
            def argmax(self):
                return max(range(len(self)), key=self.__getitem__)

        features = Mock()
        classifier = Mock(classes_=['article', 'journal'])
        classifier.predict_proba.return_value = [Scores([.88, .12]), Scores([.7, .3])]
        fallback = ReferenceTypeFallback({'features': features, 'classifier': classifier})
        suggestions = list(fallback.suggest(['With DOI 10.1000/example', 'A short citation']))
        self.assertEqual(suggestions, [('article', .88), None])
        self.assertIn('HAS_DOI', features.transform.call_args.args[0][0])
