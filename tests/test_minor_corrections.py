import unittest

from reflint.addin_api import scan


class MinorCorrectionsTests(unittest.TestCase):
    def test_punctuation_fix_preserves_dotted_journal_and_is_repeatable(self):
        text = 'A. Rao and B. Das. 2024, Road safety, Int. J. Mech. Sci., 16(2), 10-20.'
        for _ in range(10):
            row = scan(['References', text])['references'][0]
            if not row['minor_corrections']:
                break
            edit = row['minor_corrections'][0]
            self.assertEqual(text.count(edit['before']), 1)
            text = text.replace(edit['before'], edit['after'], 1)
        self.assertIn('2024. Road safety', text)
        self.assertIn('Int. J. Mech. Sci.', text)
        self.assertEqual(scan(['References', text])['references'][0]['minor_corrections'], [])

    def test_missing_author_does_not_enable_automatic_punctuation(self):
        row = scan(['References', '2024, Road safety, Int. J. Mech. Sci., 16, 10-20'])['references'][0]
        self.assertEqual(row['minor_corrections'], [])
