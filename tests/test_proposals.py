import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from reflint.verification.proposals import doi_proposal


class ProposalTests(unittest.TestCase):
    def test_verified_missing_doi_inserts_at_end(self):
        row = {'reference_number': 1, 'paragraph_index': 3,
               'text': 'A. Rao. 2024. Road safety, IEEE Access, 16, 10-20.'}
        with tempfile.TemporaryDirectory() as temp, patch('reflint.verification.proposals.verify', return_value={
            'status': 'verified', 'doi': 'https://doi.org/10.1234/road', 'reasons': []
        }):
            proposal = doi_proposal(row, Path(temp) / 'cache.sqlite3')
        self.assertEqual(proposal['status'], 'proposed')
        self.assertEqual(proposal['before'], '')
        self.assertEqual(proposal['proposed_reference'], row['text'] + ' https://doi.org/10.1234/road')

    def test_existing_doi_is_replaced_only_when_verified(self):
        row = {'reference_number': 2, 'paragraph_index': 4,
               'text': 'A. Rao. 2024. Road safety, IEEE Access, 16, 10-20. doi:10.1234/road'}
        with tempfile.TemporaryDirectory() as temp, patch('reflint.verification.proposals.verify', return_value={
            'status': 'verified', 'doi': 'https://doi.org/10.1234/road', 'reasons': []
        }):
            proposal = doi_proposal(row, Path(temp) / 'cache.sqlite3')
        self.assertEqual(proposal['before'], 'doi:10.1234/road')
        self.assertTrue(proposal['proposed_reference'].endswith('https://doi.org/10.1234/road'))

    def test_unverified_doi_cannot_be_applied(self):
        row = {'reference_number': 3, 'paragraph_index': 5,
               'text': 'A. Rao. 2024. Road safety, IEEE Access, 16, 10-20.'}
        with tempfile.TemporaryDirectory() as temp, patch('reflint.verification.proposals.verify', return_value={
            'status': 'review', 'doi': None, 'reasons': ['Multiple close DOI candidates']
        }):
            proposal = doi_proposal(row, Path(temp) / 'cache.sqlite3')
        self.assertEqual(proposal['status'], 'unresolved')
        self.assertNotIn('after', proposal)
