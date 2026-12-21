import unittest

from reflint.findings import validate_reference
from reflint.rules import RULES, title_separator


class StructuredFindings(unittest.TestCase):
    def test_approved_policy(self):
        self.assertEqual(title_separator(), 'comma')
        self.assertFalse(RULES['types']['journal']['include_article_number'])
        self.assertTrue(RULES['types']['article']['include_article_number'])
        self.assertEqual(RULES['types']['conference']['italic_field'], 'conference')

    def test_http_doi_has_location_and_suggestion(self):
        text = 'A. Rao. 2024. Safety, IEEE Access, 16(2), 10-20. http://doi.org/10.1234/example'
        findings = validate_reference(text, [False]*len(text))
        doi = next(f for f in findings if f.rule_id == 'DOI_HTTPS')
        self.assertEqual(text[doi.start:doi.end], '10.1234/example')
        self.assertEqual(doi.suggestion, 'https://doi.org/10.1234/example')
        self.assertEqual(doi.severity, 'error')

    def test_missing_doi_needs_lookup(self):
        text = 'A. Rao. 2024. Safety, IEEE Access, 16(2), 10-20.'
        findings = validate_reference(text, [False]*len(text))
        doi = next(f for f in findings if f.rule_id == 'DOI_LOOKUP')
        self.assertIsNone(doi.start)
        self.assertEqual(doi.severity, 'warning')
