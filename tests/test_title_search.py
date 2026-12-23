import unittest
from unittest.mock import patch

from reflint.pipeline import review


TEXT = 'A. Rao. 2024. Road safety in winter, Traffic, 45-53.'
FIELDS = dict(authors=['Rao'], year='2024', title='Road safety in winter',
              venue='Traffic', volume=None, issue=None, pages='45-53')
WORK = {'DOI': '10.1234/example', 'title': [FIELDS['title']], 'author': [{'family': 'Rao'}],
        'issued': {'date-parts': [[2024]]}, 'container-title': ['Traffic'], 'volume': '12',
        'issue': '2', 'page': '45-53', 'type': 'journal-article'}


@patch('reflint.pipeline.extract', return_value=FIELDS)
@patch('reflint.pipeline.search')
class TitleSearchTests(unittest.TestCase):
    def test_optional_search_cannot_turn_an_empty_result_into_an_error(self, search, extract):
        text = TEXT.replace('Traffic, ', 'Traffic, 12(2), ')
        extract.return_value = dict(FIELDS, volume='12', issue='2')
        for replies in (None, [], [dict(WORK, title=['Different paper'])]):
            search.return_value = replies
            row, = review([text], 'deep', None, True, True)
            self.assertFalse(row['glassbox']['needs_review'])
            self.assertIn(row['search_status'], ('unavailable', 'unconfirmed'))
            self.assertEqual(row['plan']['text'], text)
            self.assertNotIn('candidate_doi', row)

    def test_optional_search_keeps_substantive_disagreements(self, search, extract):
        text = TEXT.replace('Traffic, ', 'Traffic, 12(2), ')
        extract.return_value = dict(FIELDS, volume='12', issue='2')
        for replies in ([dict(WORK, page='34-42')], [WORK, dict(WORK, DOI='10.1234/next')],
                        [dict(WORK, author=[{'family': 'Smith'}])]):
            search.return_value = replies
            row, = review([text], 'deep', None, True, True)
            self.assertTrue(row['glassbox']['needs_review'])
            self.assertNotIn('candidate_doi', row)

    def test_requires_two_switches(self, search, extract):
        for online, enabled in ((False, True), (True, False)):
            self.assertTrue(review([TEXT], 'deep', None, online, enabled)[0]['review'])
        search.assert_not_called()

    def test_candidate_never_inserts_doi(self, search, extract):
        search.return_value = [WORK]
        results = review([TEXT, TEXT], 'crf', None, True, True)
        search.assert_called_once_with(FIELDS['title'], None)
        for result in results:
            self.assertFalse(result['review'])
            self.assertEqual(result['candidate_doi'], WORK['DOI'])
            self.assertEqual(result['doi_status'], 'no_doi')
            self.assertEqual(result['fields'], FIELDS)

    def test_uncertainty_keeps_review(self, search, extract):
        for candidates in (None, [], [WORK, dict(WORK, DOI='10.1234/y')],
                           [dict(WORK, page='4-5')], [dict(WORK, author=[])], [None]):
            search.return_value = candidates
            result = review([TEXT], 'deep', None, True, True)[0]
            self.assertTrue(result['review'])
            self.assertNotIn('candidate_doi', result)
            if result['search_status'] == 'candidate':
                self.assertEqual(result['unverified_doi'], WORK['DOI'])
            else:
                self.assertNotIn('unverified_doi', result)
