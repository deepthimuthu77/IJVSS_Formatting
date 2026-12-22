import unittest
from reflint.parsing.reference_parser import parse_reference


class ReferenceParserTests(unittest.TestCase):
    def parse(self, text):
        result = parse_reference(text, [False]*len(text))
        for field in result['fields'].values():
            self.assertEqual(field['text'], text[field['start']:field['end']])
            self.assertEqual(len(field['text']), len(field['italics']))
        return result

    def test_explicit_article_number_and_pages(self):
        article = self.parse('A. Rao. 2024. Safety, IEEE Access, vol. 16, Art. no. 1234.')
        self.assertEqual(article['reference_type'], 'article')
        self.assertFalse(article['fields']['article_number']['verified'])
        journal = self.parse('A. Rao et al. 2024. Safety, IEEE Access, 16(2), 10-20.')
        self.assertEqual(journal['fields']['pages']['text'], '10-20')
        self.assertEqual(journal['fields']['authors']['text'], 'A. Rao et al.')
        self.assertEqual(journal['fields']['issue']['text'], '2')

    def test_conference_and_thesis_candidates(self):
        conference = self.parse('A. Rao. 2024. Safety, Proc. Test Conference, Brighton, UK.')
        self.assertEqual(conference['reference_type'], 'conference')
        self.assertEqual(conference['fields']['conference']['text'], 'Proc. Test Conference')
        thesis = self.parse('A. Rao. 2024. Safety, Ph.D. Thesis, University.')
        self.assertEqual(thesis['reference_type'], 'thesis')
        self.assertTrue(thesis['review_reasons'])

    def test_handbook_chapter_is_book(self):
        chapter = self.parse(
            'P. Kalakonda. 2026. Nanomaterials and nanocomposites for aerospace applications. '
            'in Handbook of Nanomaterials and Nanocomposites for Energy and Environmental Applications, '
            '1-24, https://doi.org/10.1007/978-3-030-11155-7_257-1')
        self.assertEqual(chapter['reference_type'], 'book')

    def test_unknown_year_and_alignment(self):
        self.assertEqual(self.parse('No year or author')['reference_type'], 'unknown')
        with self.assertRaises(ValueError):
            parse_reference('Reference', [])
