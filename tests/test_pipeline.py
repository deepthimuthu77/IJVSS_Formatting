import unittest
from unittest.mock import patch

from reflint.parsing.grobid import parse_tei
from reflint.pipeline import review
from reflint.verification.proposals import doi_proposal
from reflint.verification.reconcile import reconcile


TEXT = 'A. Rao. 2024. Road safety, IEEE Access, 12(2), 45-53.'
DOI = '10.1234/example'
CITED = TEXT + ' https://doi.org/' + DOI
FIELDS = dict(authors=['Rao'], title='Road safety', venue='IEEE Access',
              year='2024', volume='12', issue='2', pages='45-53')
WORK = {'DOI': DOI, 'title': ['Road safety'], 'author': [{'family': 'Rao'}],
        'issued': {'date-parts': [[2024]]}, 'container-title': ['IEEE Access'],
        'volume': '12', 'issue': '2', 'page': '45-53', 'type': 'journal-article'}


class PipelineTests(unittest.TestCase):
    @patch('reflint.pipeline.lookup')
    def test_crossref_author_evidence_keeps_full_order(self, lookup):
        lookup.return_value = dict(WORK, author=[
            {'given': 'Ana María', 'family': 'de la Cruz'},
            {'name': 'Vehicle Research Group'},
            {'given': 'Lee', 'family': 'Smith', 'suffix': 'Jr.'},
        ])
        row, = review([CITED], 'local', ':memory:', online=True)
        self.assertEqual(row['provider_authors'], [
            {'given': 'Ana María', 'family': 'de la Cruz', 'literal': '', 'suffix': ''},
            {'given': '', 'family': '', 'literal': 'Vehicle Research Group', 'suffix': ''},
            {'given': 'Lee', 'family': 'Smith', 'literal': '', 'suffix': 'Jr.'},
        ])

    def test_complete_layout_recovers_venue_without_swallowing_numbers(self):
        from reflint.parsing.general_parser import parse
        from reflint.pipeline import combine
        text = CITED.replace('IEEE Access', 'Int. J. Safety Research')
        work = dict(WORK, **{'container-title': ['International Journal of Safety Research']})
        for printed in ['Safety Research', 'Int. J. Safety Research, 12(2)']:
            row = combine(text, parse(text), dict(FIELDS, venue=printed), work)
            self.assertEqual(row['fields']['venue'], 'Int. J. Safety Research')
            self.assertIn('venue', row['recovered_fields'])
            self.assertFalse(row['review'])
        other = dict(WORK, **{'container-title': ['International Journal of Safety Research Part B']})
        self.assertIn('Check publication venue', combine(
            text, parse(text), dict(FIELDS, venue='Safety Research'), other)['review'])

    def test_registered_short_title_requires_printed_locator_and_series(self):
        fields = dict(FIELDS, venue='J. Env. Res. B')
        text = CITED.replace('IEEE Access', fields['venue'])
        work = dict(WORK, **{'container-title': ['Journal of Environmental Research Part B'],
                             'short-container-title': ['J. Env. Res. B']})
        self.assertFalse(reconcile(text, fields, work)['review'])
        self.assertIn('Check publication venue', reconcile(text, fields, dict(work, volume='13'))['review'])
        omitted = reconcile(text.replace('(2)', ''), dict(fields, issue=None), work)
        self.assertFalse(omitted['review'])
        self.assertIsNone(omitted['fields']['issue'])
        lost = text.replace('Res. B', 'Res.')
        self.assertIn('Check publication venue', reconcile(lost, dict(fields, venue='J. Env. Res.'),
                      dict(work, **{'short-container-title': ['J. Env. Res.']}))['review'])

    def test_conference_year_and_acronym_require_a_complete_match(self):
        venue = 'Proc. 12th Int. Conf. Traffic Safety'
        text = CITED.replace('IEEE Access', venue)
        fields = dict(FIELDS, venue=venue)
        work = dict(WORK, type='proceedings-article')

        def warnings(name):
            return reconcile(text, fields, dict(work, **{'container-title': [name]}))['review']

        full = '2024 12th International Conference on Traffic Safety (ICTS)'
        self.assertFalse(warnings(full))
        for change in [full.replace('12th', '13th'), full.replace('2024', '2023'),
                       full.replace('Safety', 'Signalling'), full.replace('ICTS', 'Part B')]:
            self.assertIn('Check publication venue', warnings(change))

    def test_proceedings_part_must_match_even_with_identical_pages(self):
        name = 'Proceedings of the Institution of Mechanical Engineers, Part G: Journal of Safety'
        work = dict(WORK, **{'container-title': [name]})
        for part in ('G', 'K'):
            venue = 'Proc. IMechE, Part ' + part + ': J. Safety'
            row = reconcile(CITED.replace('IEEE Access', venue), dict(FIELDS, venue=venue), work)
            self.assertEqual('Check publication venue' in row['review'], part != 'G')

    @patch('reflint.pipeline.time.sleep')
    @patch('reflint.pipeline.cached_request')
    def test_lookup_failures_stay_distinct_and_never_change_an_identifier(self, request, sleep):
        from urllib.error import HTTPError
        for exc, expected, attempts in [
            (HTTPError('test', 404, 'missing', {}, None), 'not_found', 1),
            (HTTPError('test', 429, 'wait', {'Retry-After': '10'}, None), 'rate_limited', 1),
            (TimeoutError(), 'timeout', 2),
            (ValueError('invalid metadata'), 'invalid_response', 1),
        ]:
            request.reset_mock()
            request.side_effect = exc
            row, = review([CITED], 'local', ':memory:', online=True)
            self.assertEqual(request.call_count, attempts)
            self.assertEqual(row['lookup_error'], expected)
            self.assertEqual(row['glassbox']['doi_check'],
                             'not_found' if expected == 'not_found' else 'retry')
            self.assertEqual(row['doi_status'], 'unavailable')
            self.assertIn('doi', [entry['field'] for entry in row['review_fields']])
            self.assertIn('Crossref', ' '.join(row['glassbox']['verification']))
            self.assertEqual(row['plan']['text'], CITED)

    def test_doi_check_distinguishes_missing_evidence_and_contradiction(self):
        for reply, state in [(None, 'retry'), (dict(WORK, page=[]), 'retry'),
                             (dict(WORK, DOI='10.1234/other'), 'conflict'), (WORK, 'matched')]:
            with patch('reflint.pipeline.lookup', return_value=reply):
                row, = review([CITED], 'local', None, online=True)
            self.assertEqual(row['glassbox']['doi_check'], state)
            if state != 'matched':
                self.assertTrue(row['glassbox']['needs_review'])
                self.assertFalse(any('url' in o.get('change', {}) for o in row['glassbox']['operations']))
        offline, absent = review([CITED, TEXT], 'local', None)
        self.assertEqual(offline['glassbox']['doi_check'], 'offline')
        self.assertEqual(absent['glassbox']['doi_check'], 'no_doi')

    def test_isolate_bad_reference_and_protect_neighbours(self):
        from xml.etree.ElementTree import ParseError
        invalid = TEXT.replace('Road', 'Road\x02')
        broken = TEXT.replace('2024.', '2024,')
        def extract_reference(text, engine):
            if text == broken:
                raise ParseError()
            return FIELDS

        with patch('reflint.pipeline.extract', side_effect=extract_reference):
            rows = review([TEXT, invalid, broken, TEXT], 'deep', None)
        self.assertEqual([r['glassbox']['needs_review'] for r in rows], [False, True, True, False])
        for r in rows[1:3]:
            self.assertTrue(r['extraction_error'])
            self.assertFalse(any('change' in op for op in r['glassbox']['operations']))

    def test_malformed_provider_result_is_unavailable(self):
        with patch('reflint.pipeline.lookup', side_effect=[dict(WORK, author=[None]), WORK]):
            a, b = review([CITED+'a', CITED], 'local', None, True)
        self.assertEqual(a['doi_status'], 'unavailable')
        self.assertEqual(b['doi_status'], 'matched')

    def test_uncertain_identity_preserves_title_boundary_warning(self):
        from reflint.verification.review_fields import review_fields
        raw = dict(FIELDS, title='Road safety, IEEE Access', venue=None)
        work = dict(WORK, issued={'date-parts': [[2023]]})
        result = reconcile(CITED, raw, work)
        self.assertEqual(result['doi_status'], 'uncertain')
        targets = {entry['field'] for entry in review_fields(CITED, result, work)}
        self.assertTrue({'title', 'venue', 'year'} <= targets)

    def test_local_numeric_boundaries(self):
        self.assertFalse(reconcile(TEXT.replace('), ', '):'), FIELDS)['review'])
        descending = reconcile(TEXT.replace('45-53', '53-45'), dict(FIELDS, pages='53-45'))
        self.assertIn('Check pages', descending['review'])

    @patch('reflint.pipeline.lookup', return_value=WORK)
    @patch('reflint.pipeline.extract', return_value=FIELDS)
    def test_field_review_is_read_only(self, extract, lookup):
        lookup.return_value = dict(WORK, page='44-53')
        row = review([CITED], 'deep', None, True)[0]
        self.assertEqual(row['review_fields'], [
            {'field': 'pages', 'value': '45-53', 'crossref': '44-53'}])
        self.assertIn('Check pages', row['review'])
        self.assertEqual(row['fields']['pages'], '45-53')
        lookup.return_value = WORK
        self.assertFalse(review([CITED], 'deep', None, True)[0]['review_fields'])

    def test_field_review_includes_unparsed_issue(self):
        from reflint.verification.review_fields import review_fields
        row = dict(fields=dict(FIELDS, issue=None), doi_status='uncertain',
                   review=['Insufficient matching title, author and year evidence'])
        checks = review_fields(CITED.replace('12(2)', '12 (2)'), row, dict(WORK, issue=None))
        self.assertIn('issue', {entry['field'] for entry in checks})

    def test_spelling_and_expanded_names_need_locators(self):
        text = CITED.replace('A. Rao', 'A.V. Rao').replace('Road safety', 'Road safety modelling')
        raw = dict(FIELDS, title='Road safety modelling')
        work = dict(WORK, author=[{'family': 'Venkata Rao'}], title=['Road safety modeling'])
        result = reconcile(text, raw, work)
        self.assertFalse(result['review'])
        self.assertEqual(result['fields'], dict(raw, doi=DOI))
        second = reconcile(text, result['fields'], work)
        self.assertFalse(second['review'])
        self.assertFalse(second['recovered_fields'])
        for other in (dict(work, page='1-2'), dict(work, title=['Road safety monitoring']),
                      dict(work, author=[{'family': 'Dev Rao'}])):
            self.assertTrue(reconcile(text, raw, other)['review'])

    def test_subtitle_is_part_of_printed_title(self):
        text = CITED.replace('Road safety', 'Road safety: a survey')
        raw = dict(FIELDS, title='Road safety: a survey')
        work = dict(WORK, subtitle=['a survey'])
        self.assertEqual(reconcile(text, raw, work)['fields']['title'], raw['title'])
        self.assertTrue(reconcile(text, raw, dict(work, subtitle=['other']))['review'])

    def test_final_evidence_checks(self):
        work = dict(WORK, issue=None)
        result = reconcile(CITED, dict(FIELDS, issue=None), work)
        self.assertEqual(result['fields']['issue'], '2')
        self.assertFalse(reconcile(CITED, result['fields'], work)['recovered_fields'])
        text = CITED.replace('Road safety', 'Road safety: an overview')
        self.assertIn('Check title and venue boundary', reconcile(text, FIELDS, WORK)['review'])
        other = TEXT.replace('IEEE Access', 'I nt. IEEE Access')
        self.assertTrue(reconcile(other, dict(FIELDS, title='Road safety, I nt'))['review'])

    def test_partial_metadata_must_not_override_print(self):
        work = dict(WORK, volume='012', page=None, **{'container-title': ['Journal of Safety']})
        text = CITED.replace('IEEE Access', 'J. Safety')
        result = reconcile(text, dict(FIELDS, venue='J. Safety'), work)
        self.assertFalse(result['review'])
        self.assertEqual(result['fields']['volume'], '12')
        self.assertFalse(reconcile(text, result['fields'], work)['review'])
        self.assertTrue(reconcile(text, result['fields'], dict(work, page='42-46'))['review'])

    def test_source_specific_boundaries(self):
        raw = dict(FIELDS, volume=None, issue=None, pages=None, venue=None)
        for tail in ('Springer, Berlin.', 'PhD Thesis, North University.'):
            text = 'A. Rao. 2024. Road safety, ' + tail
            result = reconcile(text, raw)
            self.assertFalse(result['review'])
            self.assertFalse(reconcile(text, result['fields'])['review'])
        self.assertTrue(reconcile('A. Rao. 2024. Road safety, Springer, 15, 20.', raw)['review'])
        self.assertIn('Check patent identifier', reconcile('A. Rao. 2024. Road safety, Patent.', raw)['review'])

    def test_unprinted_issue_stays_absent(self):
        text = CITED.replace('12(2)', '12')
        result = reconcile(text, dict(FIELDS, issue=None), WORK)
        self.assertFalse(result['review'])
        self.assertIsNone(result['fields']['issue'])
        self.assertFalse(reconcile(text, result['fields'], WORK)['review'])
        other = reconcile(CITED.replace('12(2)', '12(3)'), dict(FIELDS, issue='3'), WORK)
        self.assertIn('Check issue', other['review'])

    def test_fragmented_family_names(self):
        text = CITED.replace('Rao', 'D u Bois')
        work = dict(WORK, author=[{'family': 'Du Bois'}])
        result = reconcile(text, dict(FIELDS, authors=['Bois']), work)
        self.assertEqual(result['fields']['authors'], ['Du Bois'])
        self.assertFalse(reconcile(text, result['fields'], work)['recovered_fields'])
        other = text.replace('D u Bois', 'A. Other and A. D u Bois')
        self.assertTrue(reconcile(other, FIELDS, work)['review'])

    def test_provider_article_number_requires_exact_digits(self):
        text = CITED.replace('45-53', '012034')
        raw = dict(FIELDS, pages='12034')
        work = dict(WORK, page=None, **{'article-number': '012034'})
        result = reconcile(text, raw, work)
        self.assertEqual(result['fields']['article_number'], '012034')
        self.assertFalse(result['review'])
        self.assertFalse(reconcile(text, result['fields'], work)['recovered_fields'])
        self.assertTrue(reconcile(text, raw, dict(work, **{'article-number': '12034'}))['review'])

    def test_complete_journal_names(self):
        fields = dict(FIELDS, venue='J. Global Optim.')
        text = CITED.replace('IEEE Access', fields['venue'])
        work = dict(WORK, **{'container-title': ['Journal of Global Optimization']})
        result = reconcile(text, fields, work)
        self.assertFalse(result['review'])
        self.assertFalse(reconcile(text, result['fields'], work)['review'])
        other = dict(work, **{'container-title': ['Journal of Global Optimization B']})
        self.assertTrue(reconcile(text, fields, other)['review'])

    def test_fragmented_range_needs_corroboration(self):
        text = CITED.replace('45-53', '4 5-53')
        raw = dict(FIELDS, pages='4-5')
        result = reconcile(text, raw, WORK)
        self.assertEqual(result['fields']['pages'], '45-53')
        self.assertFalse(reconcile(text, result['fields'], WORK)['recovered_fields'])
        self.assertEqual(reconcile(text, raw, dict(WORK, page='42-53'))['fields']['pages'], '4-5')

    def test_split_year_requires_author_and_title(self):
        text = TEXT.replace('2024', '20 24')
        result = reconcile(text, dict(FIELDS, year=None))
        self.assertEqual(result['fields']['year'], '2024')
        self.assertIsNone(reconcile(text, dict(FIELDS, year=None, title='Else'))['fields']['year'])
        self.assertEqual(reconcile(text, result['fields'])['review'], result['review'])

    def test_literal_zero_padded_locator(self):
        text = TEXT.replace('45-53', '012034')
        result = reconcile(text, dict(FIELDS, pages='12034'))
        self.assertEqual(result['fields']['pages'], '012034')
        self.assertTrue(result['review'])
        self.assertFalse(reconcile(text, result['fields'])['recovered_fields'])
        self.assertEqual(reconcile(text, FIELDS)['fields']['pages'], '45-53')

    @patch('reflint.pipeline.time.sleep')
    @patch('reflint.pipeline.cached_request')
    def test_retry_only_transient_lookup(self, request, sleep):
        from urllib.error import HTTPError
        from reflint.pipeline import lookup

        request.side_effect = [TimeoutError(), WORK]
        self.assertEqual(lookup(DOI, ':memory:'), WORK)
        sleep.assert_called_once()
        request.side_effect = HTTPError('url', 404, 'missing', {}, None)
        self.assertIsNone(lookup(DOI, ':memory:'))
        self.assertEqual(request.call_count, 3)
        request.side_effect = TimeoutError()
        self.assertIsNone(lookup(DOI, ':memory:'))
        self.assertEqual(request.call_count, 5)

    def test_proceedings_with_explicit_page_range(self):
        text = 'A. Rao. 2024. Road safety, Proc. Safety Conference, Paris, France, 45-53.'
        fields = dict(FIELDS, venue='Proc. Safety Conference', volume=None, issue=None)
        result = reconcile(text, fields)
        self.assertFalse(result['review'])
        self.assertFalse(reconcile(text, result['fields'])['review'])
        self.assertTrue(reconcile(text, dict(fields, pages='46-53'))['review'])
        self.assertTrue(reconcile(text.replace('45-53', '45'), dict(fields, pages='45'))['review'])

    def test_print_and_online_year(self):
        work = dict(WORK, published={'date-parts': [[2023]]},
                    **{'published-print': {'date-parts': [[2024]]}})
        result = reconcile(CITED, FIELDS, work)
        self.assertFalse(result['review'])
        self.assertFalse(reconcile(CITED, result['fields'], work)['review'])
        self.assertTrue(reconcile(CITED.replace('2024', '2022'), FIELDS, work)['review'])

    def test_markup_only_title_difference(self):
        work = dict(WORK, title=['Road <i>safety</i>'])
        result = reconcile(CITED, FIELDS, work)
        self.assertFalse(result['review'])
        self.assertFalse(reconcile(CITED, result['fields'], work)['review'])
        self.assertTrue(reconcile(CITED, FIELDS, dict(work, title=['Road <i>safety II</i>']))['review'])

    def test_accented_surnames_need_complete_evidence(self):
        work = dict(WORK, author=[{'family': 'R\u00e1o'}])
        result = reconcile(CITED, FIELDS, work)
        self.assertFalse(result['review'])
        self.assertEqual(result['fields']['authors'], ['Rao'])
        self.assertFalse(reconcile(CITED, result['fields'], work)['review'])
        self.assertTrue(reconcile(CITED, FIELDS, dict(work, page='11-22'))['review'])

    def test_journal_alias_requires_support(self):
        text = CITED.replace('IEEE Access', 'J. Wind Engg.')
        fields = dict(FIELDS, venue='J. Wind Engg.')
        work = dict(WORK, **{'container-title': ['Journal of Wind Engineering']})
        result = reconcile(text, fields, work)
        self.assertFalse(result['review'])
        self.assertEqual(result['fields']['venue'], fields['venue'])
        self.assertFalse(reconcile(text, result['fields'], work)['review'])
        other = dict(work, **{'container-title': ['Journal of Wind Energy']})
        self.assertIn('Check publication venue', reconcile(text, fields, other)['review'])
        conflict = reconcile(text, fields, dict(work, volume='14'))
        self.assertEqual(conflict['review'], ['Check volume'])
        self.assertEqual(conflict['decisions']['venue'], 'equivalent')

    def test_separate_identity_and_pagination(self):
        text = CITED.replace('A. Rao', 'A.V. Rao')
        work = dict(WORK, author=[{'family': 'Venkata Rao'}], page='45-54')
        result = reconcile(text, FIELDS, work)
        self.assertEqual(result['doi_status'], 'matched')
        self.assertEqual(result['decisions']['authors'], 'equivalent')
        self.assertEqual(result['review'], ['Check pages'])
        self.assertEqual(result['fields']['pages'], '45-53')
        self.assertEqual(reconcile(text, result['fields'], work)['review'], result['review'])

    def test_issue_recovery_does_not_require_venue(self):
        work = dict(WORK, **{'container-title': ['Other Journal']})
        result = reconcile(CITED, dict(FIELDS, issue=None, venue=None), work)
        self.assertEqual(result['fields']['issue'], '2')
        self.assertEqual(result['review'], ['Check publication venue'])

    def test_missing_issue_is_not_a_conflict_with_another_field(self):
        row = reconcile(CITED.replace('12(2)', '12'), dict(FIELDS, issue=None), dict(WORK, page='1-3'))
        self.assertEqual(row['review'], ['Check pages'])
        self.assertEqual(row['decisions']['issue'], 'omitted')

    def test_article_number_is_independent_of_venue(self):
        work = dict(WORK, page=None, **{'article-number': '00123', 'container-title': ['Other']})
        row = reconcile(CITED.replace('45-53', '00123'), dict(FIELDS, pages='123'), work)
        self.assertEqual(row['fields']['article_number'], '00123')
        self.assertEqual(row['review'], ['Check publication venue'])

    def test_tei(self):
        xml = """<biblStruct xmlns="urn:tei"><analytic><title>Road safety</title>
        <author><surname>Rao</surname></author><idno type="DOI">10.1234/example</idno>
        </analytic><monogr><title>IEEE Access</title><imprint><date when="2024-03"/>
        <biblScope unit="volume">12</biblScope><biblScope unit="issue">2</biblScope>
        <biblScope unit="page" from="45" to="53"/></imprint></monogr></biblStruct>"""
        self.assertEqual(parse_tei(xml), dict(FIELDS, doi=DOI))

    def test_boundary_recovery_does_not_mutate_input(self):
        raw = dict(FIELDS, title='Road safety, IEEE', venue='Access', issue=None)
        result = reconcile(CITED, raw, WORK)
        self.assertEqual(result['fields'], dict(FIELDS, doi=DOI))
        self.assertEqual(raw['venue'], 'Access')
        self.assertFalse(result['review'])
        self.assertFalse(reconcile(CITED, result['fields'], WORK)['recovered_fields'])

    def test_conflict_cannot_produce_a_doi_change(self):
        other = dict(WORK, title=['The biology of moss'], author=[{'family': 'Smith'}])
        result = reconcile(CITED, FIELDS, other)
        self.assertEqual(result['doi_status'], 'conflict')
        self.assertEqual(result['fields']['title'], FIELDS['title'])
        row = dict(text=CITED, extraction=result, reference_number=1, paragraph_index=2)
        self.assertEqual(doi_proposal(row, None)['status'], 'unresolved')

    def test_incomplete_metadata_and_missing_year_need_review(self):
        for work in (None, {'DOI': DOI}, dict(WORK, title=[]), dict(WORK, author=[])):
            result = reconcile(CITED, FIELDS, work)
            self.assertTrue(result['review'])
            self.assertNotEqual(result['doi_status'], 'matched')
        self.assertTrue(reconcile(CITED.replace('2024', ''), FIELDS, WORK)['review'])

    def test_no_unprinted_volume_or_pages(self):
        result = reconcile(CITED, FIELDS, dict(WORK, volume='55', page='48-99'))
        self.assertEqual(result['fields']['volume'], '12')
        self.assertIn('Check pages', result['review'])
        self.assertIn('Check volume', result['review'])

    @patch('reflint.pipeline.lookup', return_value=WORK)
    @patch('reflint.pipeline.extract', return_value=FIELDS)
    def test_offline_switch_and_duplicate_lookup(self, extract, lookup):
        self.assertEqual(review([CITED], 'crf', None)[0]['doi_status'], 'unavailable')
        extract.assert_called_once_with(CITED, 'crf')
        local = review([TEXT, CITED + ' doi:10.1234/two'], 'deep', None, True)
        self.assertEqual(local[0]['doi_status'], 'no_doi')
        self.assertFalse(local[0]['review'])
        self.assertIn('Multiple DOI candidates', local[1]['review'])
        lookup.assert_not_called()
        matches = review([CITED, CITED], 'deep', None, True)
        lookup.assert_called_once_with(DOI, None, explain=True)
        extract.assert_called_with(CITED, 'deep')
        self.assertEqual([r['doi_status'] for r in matches], ['matched', 'matched'])

    def test_local_boundaries(self):
        self.assertEqual(reconcile(TEXT, dict(FIELDS, volume=None))['fields']['volume'], '12')
        self.assertTrue(reconcile(TEXT.replace('Rao', 'De Rao'), FIELDS)['review'])
        self.assertTrue(reconcile(TEXT.replace('45-53', '12345'), FIELDS)['review'])

    def test_unknown_and_unavailable_engines(self):
        with self.assertRaises(ValueError):
            review([TEXT], 'invalid', None)
        with patch('reflint.pipeline.extract', side_effect=OSError):
            with self.assertRaisesRegex(ConnectionError, 'unavailable'):
                review([TEXT], 'deep', None)
