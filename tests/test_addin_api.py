import unittest

from reflint.addin_api import scan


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
