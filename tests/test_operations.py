import unittest
from unittest.mock import patch

from reflint.pipeline import review


DOI = '10.1234/test'
TEXT = 'A. Rao. 2024. Road safety, Int. J. Mech. Sci., 12, 45-53.'
CITED = TEXT + ' doi:' + DOI
FIELDS = dict(authors=['Rao'], title='Road safety', venue='Int. J. Mech. Sci',
              year='2024', volume='12', issue=None, pages='45-53')
WORK = {'DOI': DOI, 'title': ['Road safety'], 'author': [{'family': 'Rao'}],
        'issued': {'date-parts': [[2024]]}, 'container-title': ['Int. J. Mech. Sci.'],
        'volume': '12', 'issue': '2', 'page': '45-53', 'type': 'journal-article'}


def run_check(text, fields=FIELDS, work=WORK, flags=None):
    with patch('reflint.pipeline.extract', return_value=fields), \
            patch('reflint.pipeline.lookup', return_value=work):
        return review([text], 'deep', None, True, italics=[flags])[0]


def actions(row):
    return {op['rule']: op['action'] for op in row['glassbox']['operations']}


class OperationsTests(unittest.TestCase):
    def test_generic_scan_requires_a_literal_year_and_numeric_local_issue(self):
        text = TEXT.replace('12,', '12(3B),')
        self.assertTrue(run_check(text, dict(FIELDS, issue='3B'))['glassbox']['needs_review'])
        split = run_check(TEXT.replace('2024.', '20 24.'))
        self.assertTrue(split['glassbox']['formatting_review'])

    def test_confirmed_printed_comma_is_independent_of_venue_conflict(self):
        work = dict(WORK, **{'container-title': ['Journal of Other Research']})
        row = run_check(CITED, work=work)
        self.assertIn('Check publication venue', row['glassbox']['verification'])
        self.assertEqual(actions(row)['TITLE_SEPARATOR'], 'skip')
        self.assertTrue(row['glassbox']['needs_review'])
        changed = run_check(CITED.replace('safety,', 'safety.'), work=work)
        self.assertEqual(actions(changed)['TITLE_SEPARATOR'], 'review')

    def test_author_comma_preview_requires_complete_printed_names(self):
        text = TEXT.replace('A. Rao.', 'A. Rao, B. Sen, and C. Das.')
        fields = dict(FIELDS, authors=['Rao', 'Sen', 'Das'])
        row = run_check(text, fields)
        self.assertFalse(row['glassbox']['needs_review'])
        self.assertTrue(row['glassbox']['needs_action'])
        self.assertEqual(actions(row)['AUTHOR_SERIAL_COMMA'], 'preview')
        corrected = text.replace(', and', ' and')
        self.assertNotIn('AUTHOR_SERIAL_COMMA', actions(run_check(corrected, fields)))
        self.assertTrue(run_check(text)['glassbox']['needs_review'])

    def test_linked_checks_preserve_the_source_hold(self):
        fields = dict(FIELDS, volume=None, pages=None, venue=None)
        row = run_check('A. Rao. 2024. Road safety, Some Publisher.', fields)
        self.assertIn('Unconfirmed title and venue boundary', row['review'])
        self.assertEqual(actions(row)['REFERENCE_REVIEW'], 'linked')
        self.assertEqual(row['glassbox']['verification'], ['Check source type, title boundary and locator'])
        self.assertTrue(row['glassbox']['needs_review'])

    def test_supported_alias_clears_related_punctuation_only_when_printed(self):
        fields = dict(FIELDS, venue='J. Intell. Sys')
        text = CITED.replace('Int. J. Mech. Sci.', 'J. Intell. Sys.')
        work = dict(WORK, issue=None, **{'container-title': ['Journal of Intelligent Systems']})
        row = run_check(text, fields, work)
        self.assertFalse(row['glassbox']['needs_review'])
        for other in (dict(work, page='45-51'),
                      dict(work, **{'container-title': ['Journal of Intelligent Systems A']})):
            self.assertTrue(run_check(text, fields, other)['glassbox']['needs_review'])

    def test_numbered_author_prefix_needs_exact_surnames_after_accent_folding(self):
        text = '[1] ' + CITED
        work = dict(WORK, author=[{'family': 'R\u00e1o'}], issue=None)
        self.assertEqual(run_check(text, work=work)['doi_status'], 'matched')
        self.assertEqual(run_check(text, work=dict(work, volume='15'))['doi_status'], 'uncertain')
        self.assertEqual(run_check(text, work=dict(work, author=[{'family': 'Raos'}]))['doi_status'],
                         'uncertain')

    def test_single_title_variant_requires_corroboration(self):
        title = 'Modelling vehicle sus pension dynamics'
        fields = dict(FIELDS, title=title)
        text = CITED.replace('Road safety', title)
        work = dict(WORK, title=['Modeling vehicle suspension dynamics'], issue=None)
        row = run_check(text, fields, work)
        self.assertEqual(row['doi_status'], 'matched')
        self.assertEqual(row['fields']['title'], title)
        self.assertEqual(row['decisions']['title'], 'equivalent')
        for other in (dict(work, page='45-56'), dict(work, volume='17'),
                      dict(work, author=[{'family': 'Ray'}]), dict(work, issued={'date-parts': [[2025]]}),
                      dict(work, title=['Modeling vehicle suspension dynamics II'])):
            self.assertNotEqual(run_check(text, fields, other)['doi_status'], 'matched')

    def test_missing_provider_pages_are_different_from_a_disagreement(self):
        incomplete = run_check(CITED, work=dict(WORK, author=[]))['glassbox']
        self.assertEqual(incomplete['evidence']['authors'], 'provider_unavailable')
        self.assertTrue(incomplete['needs_review'])
        for page, state in [(None, 'provider_unavailable'), ('45-58', 'disagreement'),
                            ('45-53', 'matched')]:
            box = run_check(CITED, work=dict(WORK, page=page))['glassbox']
            self.assertEqual(box['evidence']['pages'], state)
            self.assertEqual(box['needs_review'], state == 'disagreement')

    def test_printed_full_range_supports_only_matching_abbreviated_endpoint(self):
        text = CITED.replace('45-53', '145-153')
        fields = dict(FIELDS, pages='145-153')
        row = run_check(text, fields, dict(WORK, page='145-53'))
        self.assertEqual(row['glassbox']['evidence']['pages'], 'equivalent')
        self.assertFalse(row['review'])
        for page in ('145-54', '144-53', '145-3', 'S145-53'):
            self.assertIn('Check pages', run_check(text, fields, dict(WORK, page=page))['review'])

    def test_chapter_does_not_need_a_journal_volume(self):
        text = CITED.replace('12, ', '')
        fields = dict(FIELDS, volume=None)
        work = dict(WORK, type='book-chapter', volume=None, issue=None)
        row = run_check(text, fields, work)
        self.assertEqual(row['applicability']['volume'], 'not_applicable')
        self.assertFalse(row['glassbox']['needs_review'])
        self.assertTrue(run_check(text, fields, dict(work, page='45-54'))['glassbox']['needs_review'])
        self.assertTrue(run_check(text, fields, WORK)['glassbox']['needs_review'])
        missing = run_check(TEXT.replace('2024. ', ''), dict(FIELDS, year=None))
        self.assertEqual(missing['applicability']['year'], 'missing_required')

    def test_recognized_sources_do_not_require_journal_fields(self):
        fields = dict(FIELDS, venue=None, volume=None, pages=None)
        for suffix, kind in [('Academic Press.', 'book'), ('US Patent No. 1234567.', 'patent'),
                             ('Technical Report AB-17, North Institute.', 'report'),
                             ('PhD Dissertation, North University.', 'thesis')]:
            row = run_check('A. Rao. 2024. Road safety, ' + suffix, fields)
            self.assertEqual(row['decisions']['source_type'], kind)
            self.assertFalse(row['glassbox']['needs_review'])
        for suffix in ('Academic Press, 12.', 'Patent.', 'Technical Report.', 'PhD Thesis.'):
            row = run_check('A. Rao. 2024. Road safety, ' + suffix, fields)
            self.assertTrue(row['glassbox']['needs_review'])
        event = 'Proc. Safety Conference, Paris'
        row = run_check('A. Rao. 2024. Road safety, ' + event + ', France.', dict(fields, venue=event))
        self.assertTrue(row['glassbox']['needs_review'])

    def test_missing_optional_issue_and_doi_need_no_edit(self):
        row = run_check(TEXT)
        self.assertFalse(row['glassbox']['needs_review'])
        self.assertEqual(actions(row)['DOI_LOOKUP'], 'skip')
        self.assertEqual(actions(row)['TITLE_SEPARATOR'], 'skip')
        row = run_check(CITED)
        self.assertEqual(row['decisions']['issue'], 'omitted')
        self.assertFalse(row['fields']['issue'])
        self.assertFalse(row['glassbox']['needs_review'])
        self.assertEqual(actions(row)['DOI_HTTPS'], 'preview')
        proposal = next(o for o in row['glassbox']['operations'] if o['rule'] == 'DOI_HTTPS')
        self.assertEqual(proposal['original'], 'doi:' + DOI)
        corrected = CITED.replace(proposal['original'], proposal['replacement'])
        self.assertNotIn('DOI_HTTPS', actions(run_check(corrected)))

    def test_printed_issue_disagreement_and_missing_year_are_held(self):
        pages_only = run_check(CITED.replace('12, ', ''), dict(FIELDS, volume=None))
        self.assertIn('issue', pages_only['glassbox']['omitted'])
        self.assertNotIn('Check issue', pages_only['review'])
        self.assertIn('Check volume', pages_only['review'])
        row = run_check(CITED.replace('12,', '12(3),'))
        self.assertIn('Check issue', row['glassbox']['verification'])
        row = run_check(TEXT.replace('2024. ', ''), dict(FIELDS, year=None))
        self.assertIn('Missing year', row['glassbox']['verification'])

    def test_page_conflict_does_not_prevent_independent_year_fix(self):
        bad = CITED.replace('2024.', '2024,')
        work = dict(WORK, page='45-54')
        row = run_check(bad, work=work)
        self.assertIn('Check pages', row['glassbox']['verification'])
        self.assertTrue(row['glassbox']['needs_review'])
        edit, = [op['edit'] for op in row['glassbox']['operations'] if op['action'] == 'auto']
        fixed = bad.replace(edit['before'], edit['after'])
        self.assertEqual(fixed, CITED)
        self.assertNotIn('auto', actions(run_check(fixed, work=work)).values())

    def test_disputed_year_blocks_only_dependent_changes(self):
        work = dict(WORK, issued={'date-parts': [[2023]]})
        row = run_check(CITED.replace('2024.', '2024,'), work=work)
        self.assertEqual(actions(row)['YEAR_PUNCTUATION'], 'review')
        self.assertEqual(actions(row)['DOI_HTTPS'], 'review')
        self.assertTrue(row['glassbox']['verification'])

    def test_unknown_source_does_not_invent_an_issue_check(self):
        fields = dict(FIELDS, volume=None, pages=None)
        row = run_check(TEXT.replace(', 12, 45-53', ''), fields)
        self.assertIn('Check publication type or locator', row['review'])
        self.assertNotIn('issue', [entry['field'] for entry in row['review_fields']])
        self.assertTrue(row['glassbox']['needs_review'])

    def test_unavailable_doi_is_not_optional(self):
        row = run_check(CITED, work=None)
        self.assertTrue(row['glassbox']['needs_review'])
        self.assertIn('DOI metadata unavailable', row['glassbox']['verification'])
        self.assertEqual(actions(row)['DOI_HTTPS'], 'review')

    def test_abbreviation_requires_numeric_and_series_agreement(self):
        text = CITED.replace('Int. J. Mech. Sci.', 'Transport Analyt.')
        fields = dict(FIELDS, venue='Transport Analyt')
        work = dict(WORK, issue=None, **{'container-title': ['Transport Analytics']})
        self.assertFalse(run_check(text, fields, work)['review'])
        other = dict(work, **{'container-title': ['Transport Analytics B']})
        self.assertIn('Check publication venue', run_check(text, fields, other)['review'])
        self.assertIn('Check pages', run_check(text, fields, dict(work, page='45-55'))['review'])

    def test_real_italic_finding_needs_approval(self):
        text = TEXT.replace('Int. J. Mech. Sci.', 'Journal of Physics')
        row = run_check(text, dict(FIELDS, venue='Journal of Physics'), flags=[False] * len(text))
        self.assertEqual(actions(row)['JOURNAL_ABBREVIATION'], 'approve')
        operation = next(op for op in row['glassbox']['operations']
                         if op['rule'] == 'JOURNAL_ABBREVIATION')
        self.assertEqual(operation['change']['replacement'], 'J. Phys.')
        self.assertTrue(operation['change']['italic'])
        self.assertTrue(row['glassbox']['formatting_review'])
        self.assertFalse(row['glassbox']['verification'])
        with self.assertRaises(ValueError):
            run_check(TEXT, flags=[])
