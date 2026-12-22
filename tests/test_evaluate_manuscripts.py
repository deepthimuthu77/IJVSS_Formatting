import unittest

from reflint.research.evaluate_manuscripts import evidence


class ManuscriptEvidenceTests(unittest.TestCase):
    def test_doi_match_requires_matching_title(self):
        doi = '10.1234/chapter'
        work = {'DOI': doi, 'type': 'book-chapter', 'title': ['Dynamics of Vehicle Suspensions']}
        label, _ = evidence('A. Rao. 2025. An unrelated title.', {'fields': {}}, doi, {doi: work})
        self.assertIsNone(label)
        label, _ = evidence('A. Rao. 2025. Dynamics of Vehicle Suspensions.',
                            {'fields': {}}, doi, {doi: work})
        self.assertEqual(label, 'chapter')

    def test_mdpi_policy_requires_number_to_match_doi(self):
        doi = '10.3390/drones2020019'
        text = 'A. Rao. 2018. Analysis of a Low-Cost Instrumentation Platform.'
        work = {'DOI': doi, 'type': 'journal-article', 'title': ['Analysis of a Low-Cost Instrumentation Platform'],
                'volume': '2', 'issue': '2', 'page': '19', 'issued': {'date-parts': [[2018]]}}
        self.assertEqual(evidence(text, {'fields': {}}, doi, {doi: work})[0], 'article')
        work['page'] = '20'
        self.assertIsNone(evidence(text, {'fields': {}}, doi, {doi: work})[0])
