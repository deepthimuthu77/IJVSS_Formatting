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

    def test_serial_comma_is_flagged(self):
        text = 'A. Rao, B. Das, and C. Lee. 2024. Safety, IEEE Access, vol. 16, pp. 10-20.'
        findings = validate_reference(text, [False]*len(text))
        finding = next(f for f in findings if f.rule_id == 'AUTHOR_SERIAL_COMMA')
        self.assertEqual(finding.suggestion, 'Remove the comma before and')

    def test_volume_issue_without_separator_is_flagged(self):
        text = 'A. Rao. 2024. Safety, IEEE Access, vol. 16 no. 2, pp. 10-20.'
        findings = validate_reference(text, [False]*len(text))
        self.assertTrue(any(f.rule_id == 'VOLUME_ISSUE_FORMAT' for f in findings))

    def test_article_number_without_period_is_flagged(self):
        text = 'A. Rao. 2024. Safety, IEEE Access, vol. 16, Art no. 1234.'
        findings = validate_reference(text, [False]*len(text))
        self.assertTrue(any(f.rule_id == 'ARTICLE_NUMBER_FORMAT' for f in findings))

    def test_doi_with_invisible_characters_is_malformed_with_original_span(self):
        for link in ('https://doi.\u200corg/10.1234/example',
                     'https://doi.org/10.\u200c1234/example',
                     'https://doi.org/10.1234/exa\u200cmple',
                     'https://doi.org/10.1234/example\u200c'):
            with self.subTest(link=link):
                text = f'A. Rao. 2024. Test citation, IEEE Access, 16(2), 10-20. {link}.'
                doi_findings = [f for f in validate_reference(text, [False]*len(text))
                                if f.rule_id.startswith('DOI_')]
                self.assertEqual([f.rule_id for f in doi_findings], ['DOI_MALFORMED'])
                finding = doi_findings[0]
                self.assertEqual(text[finding.start:finding.end], link)
                self.assertEqual(finding.suggestion, 'https://doi.org/10.1234/example')

    def test_journal_abbreviation_is_not_mistaken_for_title_separator(self):
        text = ('E. Kannan. 2019. Improvement in film cooling effectiveness, '
                'J. Thermal Sci. & Engg. Apps., 11(2), 021014. https://doi.org/10.1115/1.4041937.')
        findings = validate_reference(text, [False]*len(text))
        self.assertNotIn('TITLE_SEPARATOR', {f.rule_id for f in findings})
        with_period = text.replace('effectiveness,', 'effectiveness.')
        findings = validate_reference(with_period, [False]*len(with_period))
        comma = next(f for f in findings if f.rule_id == 'TITLE_SEPARATOR')
        self.assertEqual(comma.start, with_period.index('effectiveness.') + len('effectiveness'))

    def test_handbook_chapter_requires_separator_before_doi(self):
        text = 'A. Rao. 2024. Road safety. Handbook of Road Safety, 1-24 https://doi.org/10.1234/chapter.'
        findings = validate_reference(text, [False]*len(text))
        self.assertIn('Review missing separator before link', [f.message for f in findings])
