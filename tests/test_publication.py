import unittest
from unittest.mock import patch

from reflint.pipeline import review
from reflint.verification.publication import publication

TEXT = 'A. Rao. 2024. Road safety in winter, Traffic, 45-53.'
WORK = {'DOI': '10.1234/example', 'title': ['Road safety in winter'], 'author': [{'family': 'Rao'}],
        'issued': {'date-parts': [[2024]]}, 'container-title': ['Traffic'], 'volume': '12',
        'issue': '2', 'page': '45-53', 'type': 'journal-article'}
NOTICE = {'DOI': '10.1234/notice', 'type': 'retraction', 'source': 'retraction-watch',
          'updated': {'date-time': '2025-01-02T00:00:00Z'}}


class PublicationTests(unittest.TestCase):
    @patch('reflint.pipeline.lookup')
    def test_notice_direction_and_availability(self, lookup):
        text = TEXT + ' https://doi.org/10.1234/example'
        self.assertEqual(review([text], 'local', None)[0]['publication']['status'], 'offline')
        lookup.assert_not_called()
        lookup.return_value = dict(WORK, **{'updated-by': [NOTICE]})
        row, = review([text], 'local', None, True)
        self.assertEqual(row['publication']['notices'][0]['date'], '2025-01-02')
        self.assertIn('Check publication notice before citing this work', row['glassbox']['verification'])
        self.assertEqual(publication({'update-to': [NOTICE]})['status'], 'none_reported')
        self.assertEqual(publication({'updated-by': [None]})['status'], 'unavailable')
        lookup.return_value = 'timeout'
        self.assertEqual(review([text], 'local', None, True)[0]['publication']['status'], 'unavailable')

    @patch('reflint.pipeline.search')
    def test_multiple_and_retracted_candidates(self, search):
        retracted = dict(WORK, **{'updated-by': [NOTICE]})
        search.return_value = [retracted, dict(WORK, DOI='10.1234/b')]
        row, = review([TEXT], 'local', None, True, True)
        self.assertEqual(len(row['candidates']), 2)
        self.assertEqual(row['search_status'], 'ambiguous')
        self.assertNotIn('candidate_doi', row)
        search.return_value = [retracted]
        row, = review([TEXT], 'local', None, True, True)
        self.assertEqual(row['publication']['status'], 'alert')
        self.assertFalse(any(op.get('rule') == 'DOI_ADD' for op in row['glassbox']['operations']))
