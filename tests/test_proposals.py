from unittest import TestCase
from unittest.mock import patch

from reflint.verification.proposals import doi_proposal, propose


TEXT = 'A. Rao. 2024. Road safety, IEEE Access, 16, 10-20.'
URL = 'https://doi.org/10.1234/road'
WORK = {'DOI': '10.1234/road', 'title': ['Road safety'],
        'issued': {'date-parts': [[2024]]}, 'author': [{'family': 'Rao'}],
        'type': 'journal-article', 'volume': '16', 'page': '10-20',
        'container-title': ['IEEE Access']}


def proposal(text=TEXT, **extra):
    return doi_proposal(dict(reference_number=1, paragraph_index=3, text=text, **extra), None)


class ProposalTests(TestCase):
    @patch('reflint.pipeline.search', return_value=[WORK])
    def test_verified_missing_doi_inserts_at_end(self, search):
        for text in (TEXT, TEXT[:-1]):
            p = proposal(text)
            self.assertEqual(p['status'], 'proposed')
            self.assertEqual(p['before'], '')
            self.assertEqual(p['proposed_reference'], TEXT+' '+URL)
            self.assertEqual(p['url'], URL)
        search.assert_called_with('Road safety', None)

    @patch('reflint.pipeline.lookup', return_value=WORK)
    def test_existing_doi_is_replaced_only_when_verified(self, lookup):
        text = TEXT+' doi:10.1234/road'
        p = proposal(text)
        self.assertEqual(p['before'], 'doi:10.1234/road')
        self.assertEqual(p['proposed_reference'], TEXT+' '+URL)
        self.assertEqual(proposal(TEXT+' '+URL, links=[URL])['status'], 'already_correct')
        self.assertEqual(proposal(TEXT+' '+URL, links=[])['url'], URL)
        self.assertEqual(proposal(text, links=['https://example.org'])['status'], 'unresolved')
        lookup.return_value = dict(WORK, title=['Unrelated paper'])
        self.assertEqual(proposal(text)['status'], 'unresolved')

    @patch('reflint.pipeline.search')
    def test_missing_title_does_not_send_a_citation(self, search):
        self.assertEqual(proposal('A. Rao. 2024.')['status'], 'unresolved')
        search.assert_not_called()

    @patch('reflint.pipeline.search')
    def test_unverified_candidate_cannot_be_applied(self, search):
        for candidates in ([WORK, dict(WORK, DOI='10.1234/b')], [dict(WORK, author=[])],
                           [dict(WORK, page='10-29')], [dict(WORK, DOI='bad')], [], None):
            search.return_value = candidates
            result = proposal()
            self.assertEqual(result['status'], 'unresolved')
            self.assertNotIn('after', result)
        self.assertIn('unavailable', result['reason'])

    def test_invalid_rows_fail_validation(self):
        with self.assertRaises(ValueError):
            propose([None], None)

    @patch('reflint.pipeline.search')
    def test_other_templates_require_type_specific_evidence(self, search):
        for title, suffix, kind, evidence in [
            ('Wind tunnel testing', 'Proc. AeroTech Congress, Brighton, UK', 'proceedings-article',
             dict(event={'name': 'AeroTech Congress', 'location': 'Brighton, UK'})),
            ('Vehicle mechanics', '10-20, ISBN 9780306406157', 'book', dict(ISBN=['978-0306406157'])),
            ('Braking systems', 'PhD Thesis, Example University, London', 'dissertation',
             dict(publisher='Example University')),
        ]:
            with self.subTest(kind=kind):
                text = f'A. Rao. 2024. {title}, {suffix}.'
                work = dict(DOI='10.1234/example', title=[title], type=kind, author=WORK['author'],
                            issued=WORK['issued'])
                for candidate in (work, dict(work, type='journal-article', **evidence)):
                    search.return_value = [candidate]
                    self.assertEqual(proposal(text)['status'], 'unresolved')
                search.return_value = [dict(work, **evidence)]
                self.assertEqual(proposal(text)['url'], 'https://doi.org/10.1234/example')
                search.assert_called_with(title, None)
