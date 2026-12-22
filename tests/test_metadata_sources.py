import unittest

from reflint.verification.metadata_sources import consensus


class MetadataConsensusTests(unittest.TestCase):
    def test_agreement_is_verified(self):
        result = consensus([
            {'source': 'Crossref', 'doi': '10.1234/road', 'title': 'Road safety',
             'container': 'IEEE Access', 'year': 2024},
            {'source': 'OpenAlex', 'doi': '10.1234/road', 'title': 'Road safety',
             'container': 'IEEE Access', 'year': 2024},
        ])
        self.assertEqual(result['status'], 'verified')
        self.assertEqual(result['fields']['doi'], '10 1234 road')

    def test_conflicting_year_requires_approval(self):
        result = consensus([
            {'source': 'Crossref', 'doi': '10.1234/road', 'title': 'Road safety', 'year': 2023},
            {'source': 'Publisher', 'doi': '10.1234/road', 'title': 'Road safety', 'year': 2024},
        ])
        self.assertEqual(result['status'], 'needs_approval')
        self.assertTrue(any('year' in item for item in result['conflicts']))

    def test_publisher_locator_wins(self):
        result = consensus([
            {'source': 'Crossref', 'doi': '10.1234/road', 'title': 'Road safety', 'year': 2024,
             'page': '1-10'},
            {'source': 'Publisher', 'doi': '10.1234/road', 'title': 'Road safety', 'year': 2024,
             'page': 'e101'},
        ])
        self.assertEqual(result['fields']['page'], 'e101')


if __name__ == '__main__':
    unittest.main()
