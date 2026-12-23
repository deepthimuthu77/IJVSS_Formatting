from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from lxml import etree as xml

from reflint.addin_api import scan
from reflint.documents.approval import receipt
from reflint.documents.document import process
from reflint.documents.document import HYPERLINK, REL_NS, RID
from reflint.documents.word_notes import DOC, RELS
from reflint.formatting.check import W
from reflint.formatting.templates import render
from reflint.pipeline import review


TEXT = 'A. Rao. 2024. Road safety in cities, IEEE Access, 12(2), 45-53.'
URL = 'https://doi.org/10.1234/road'
WORK = {
    'DOI': '10.1234/road',
    'title': ['Road safety in cities'],
    'author': [{'family': 'Rao'}],
    'issued': {'date-parts': [[2024]]},
    'container-title': ['IEEE Access'],
    'volume': '12',
    'issue': '2',
    'type': 'journal-article',
    'page': '45-53',
}


def plan(text, work=WORK, *, search=None, flags=None, links=None):
    with (
        patch('reflint.pipeline.lookup', return_value=work),
        patch('reflint.pipeline.search', return_value=search),
    ):
        (row,) = review(
            [text],
            'local',
            None,
            True,
            search is not None,
            italics=[flags if flags is not None else [False] * len(text)],
            links=[links or []],
        )
    return row


def edits(row):
    return [op for op in row['glassbox']['operations'] if 'change' in op]


def fixture(text):
    root = xml.Element(W + 'document', nsmap={'w': W[1:-1]})
    body = xml.SubElement(root, W + 'body')
    for value in ['References', text, 'Appendix', 'Keep this text']:
        p = xml.SubElement(body, W + 'p')
        xml.SubElement(xml.SubElement(p, W + 'r'), W + 't').text = value
    buf = BytesIO()
    with ZipFile(buf, 'w') as z:
        z.writestr(DOC, xml.tostring(root))
        z.writestr('[Content_Types].xml', '<Types/>')
    return buf.getvalue()


class TemplateTests(TestCase):
    def test_mixed_resolver_consumes_whole_prefix_once(self):
        for prefix in ('http://doi:', 'https://DOI: ', 'http://https://doi.org/'):
            text = TEXT + ' ' + prefix + WORK['DOI'] + '.'
            changes = [o['change'] for o in edits(plan(text))]
            result, flags = render(text, changes, [False] * len(text))
            self.assertEqual(result, TEXT + ' ' + URL + '.')
            self.assertFalse(edits(plan(result, flags=flags, links=[URL])))
        for prefix in ('https://example.org/doi:', 'https://other.org/?id='):
            bad = plan(TEXT + ' ' + prefix + WORK['DOI'])
            self.assertFalse(any('url' in op['change'] for op in edits(bad)))
            self.assertTrue(bad['glassbox']['needs_review'])

    def test_title_style_does_not_undo_venue_style(self):
        for venue in ('AIP Conf. Proc.', 'IEEE Access'):
            text = TEXT.replace('IEEE Access', venue)
            start = text.index(venue)
            flags = [False] * len(text)
            flags[start:start + len(venue)] = [True] * len(venue)
            self.assertFalse(any(op['rule'].endswith('_ITALICS') for op in edits(plan(text, flags=flags))))
            flags[text.index('Road')] = True
            self.assertTrue(any(op['rule'] == 'TITLE_ITALICS' for op in edits(plan(text, flags=flags))))

    def test_missing_separator_does_not_defer_venue_style(self):
        text = TEXT.replace('IEEE Access', 'Int. J. Advanced Sci. and Tech.').replace('), ', ') ')
        changes = [o['change'] for o in edits(plan(text))]
        result, flags = render(text, changes, [False] * len(text))
        self.assertTrue(flags[result.index('Advanced')])
        self.assertFalse(edits(plan(result, flags=flags)))

    def test_remove_only_page_label_preserving_final_stop(self):
        raw = TEXT.replace('12(2), ', 'Vol. 12, No. 2, pp. ')[:-1]
        row = plan(raw)
        self.assertEqual(row['plan']['text'], TEXT)
        self.assertEqual(next(o['original'] for o in edits(row) if o['rule'] == 'PAGE_RANGE'), 'pp. ')
        corrected, flags = render(raw, [o['change'] for o in edits(row)], [False]*len(raw))
        self.assertFalse(edits(plan(corrected, flags=flags)))
        self.assertNotIn('PAGE_RANGE', [o['rule'] for o in edits(plan(TEXT.replace('45-53', 'p. 1234')))])

    def test_update_only_the_verified_hyperlink_and_stop_at_next_heading(self):
        old = URL.replace('https://doi.org/', 'http://dx.doi.org/')
        text = TEXT+' '+old
        with ZipFile(BytesIO(fixture(TEXT+' '))) as z:
            root = xml.fromstring(z.read(DOC))
        _, ref, end, other = root.find(W+'body')
        end.find('.//'+W+'t').text = 'Editorial statement'
        props = xml.Element(W+'pPr')
        xml.SubElement(props, W+'pStyle').set(W+'val', 'Heading2')
        end.insert(0, props)
        for paragraph in (ref, other):
            link = xml.SubElement(paragraph, W+'hyperlink')
            link.set(RID, 'shared')
            run = xml.SubElement(link, W+'r')
            xml.SubElement(xml.SubElement(run, W+'rPr'), W+'b')
            xml.SubElement(run, W+'t').text = old
        rels = xml.Element('{'+REL_NS+'}Relationships')
        xml.SubElement(rels, '{'+REL_NS+'}Relationship', Id='shared', Target=old,
                       Type=HYPERLINK, TargetMode='External')
        buf = BytesIO()
        with ZipFile(buf, 'w') as z:
            z.writestr(DOC, xml.tostring(root))
            z.writestr(RELS, xml.tostring(rels))
            z.writestr('[Content_Types].xml', '<Types/>')
        raw = buf.getvalue()
        ref, = process(raw, scan)['references']
        row = plan(text, links=ref['links'])
        ops = edits(row)
        for op in ops:
            op['receipt'] = receipt(text, ref['italics'], ref['links'], op)
        output = process(raw, scan, [dict(index=1, text=text, items=ops)])
        updated, = process(output, scan)['references']
        self.assertEqual(updated['text'], TEXT+' '+URL)
        self.assertEqual(updated['links'], [URL])
        self.assertFalse(edits(plan(updated['text'], flags=updated['italics'], links=updated['links'])))
        with ZipFile(BytesIO(output)) as z:
            links = list(xml.fromstring(z.read(DOC)).iter(W+'hyperlink'))
            self.assertIsNotNone(links[0].find('.//'+W+'b'))
            self.assertEqual(links[1].get(RID), 'shared')
            self.assertEqual(xml.fromstring(z.read(RELS))[0].get('Target'), old)
        for target in (old+'-another', 'https://example.org/', old.replace('doi.org', 'doi.org.example')):
            held = plan(text, links=[target])
            self.assertFalse(any('url' in op['change'] for op in edits(held)))
            self.assertTrue(held['glassbox']['verification'])

    def test_five_templates_and_repeat_render(self):
        article = TEXT.replace('45-53', 'Art. no. 004512') + ' doi:10.1234/road'
        article_work = dict(WORK, page=None, **{'article-number': '004512'})
        for kind, text, expected, italic, work in [
            ('journal', TEXT.replace('12(2)', 'Vol. 12, No. 2'), TEXT, 'IEEE Access', WORK),
            (
                'article',
                article,
                TEXT.replace('45-53', '004512') + ' ' + URL,
                'IEEE Access',
                article_work,
            ),
            (
                'conference',
                'A. Roy. 2024. Flight, Proceedings of Aero Congress, Rome, Italy.',
                'A. Roy. 2024. Flight, Proc. Aero Congress, Rome, Italy.',
                'Proc. Aero Congress',
                None,
            ),
            (
                'book',
                'A. Ray. 2008. Materials, 12-25, ISBN 9780306406157.',
                'A. Ray. 2008. Materials, 12-25.',
                'Materials',
                None,
            ),
            (
                'thesis',
                'A. Kay. 2019. Aerodynamics, PhD Thesis, City University, Rome.',
                'A. Kay. 2019. Aerodynamics, PhD Thesis, City University, Rome.',
                'Aerodynamics',
                None,
            ),
        ]:
            with self.subTest(kind=kind):
                row = plan(text, work)
                self.assertEqual(row['plan']['template'], kind)
                self.assertEqual(row['plan']['text'], expected)
                self.assertEqual([expected[a:b] for a, b in row['plan']['italic_spans']], [italic])
                text2, flags = render(text, [op['change'] for op in edits(row)], [False] * len(text))
                again = plan(text2, work, flags=flags, links=[URL] if URL in expected else [])
                self.assertEqual(again['plan']['text'], expected)
                self.assertFalse(edits(again))

    def test_doi_needs_independent_evidence_even_when_other_fields_pass(self):
        row = plan(TEXT, search=[WORK])
        self.assertEqual(row['candidate_doi'], WORK['DOI'])
        self.assertEqual(row['plan']['text'], TEXT + ' ' + URL)
        self.assertEqual(next(o for o in edits(row) if o['rule'] == 'DOI_ADD')['action'], 'approve')
        empty = plan(TEXT, search=[])
        self.assertEqual(empty['search_status'], 'unconfirmed')
        self.assertFalse(empty['glassbox']['verification'])
        self.assertFalse(any('url' in op['change'] for op in edits(empty)))
        for records in (
            [dict(WORK, page='45-57')],
            [dict(WORK, author=[{'family': 'Doe'}])],
            [WORK, dict(WORK, DOI='10.1234/other')],
            [dict(WORK, DOI='javascript:alert(1)')],
        ):
            row = plan(TEXT, search=records)
            self.assertFalse(any('url' in op['change'] for op in edits(row)))
            self.assertTrue(row['glassbox']['verification'])

    def test_confirmed_identity_does_not_authorize_wrong_locator_or_link(self):
        for w in (WORK, dict(WORK, page=None, **{'article-number': '4321'}), None):
            raw = TEXT.replace('45-53', 'Art. no. 1234') + ' ' + URL
            row = plan(raw, w, links=['https://example.org'])
            self.assertIn('Art. no. 1234', row['plan']['text'])
            self.assertTrue(row['plan']['requires_review'])
            self.assertFalse(any('url' in op['change'] for op in edits(row)))

    def test_serial_comma_full_names_and_no_invented_issue(self):
        raw = TEXT.replace('A. Rao', 'A. Rao, B. Lee, and C. Wu').replace('(2)', '')
        row = plan(raw)
        self.assertEqual(row['plan']['text'], raw.replace(', and', ' and'))
        abbreviated = raw.replace('A. Rao, B. Lee, and C. Wu', 'A. Rao et al')
        self.assertEqual(plan(abbreviated)['plan']['text'], abbreviated)

    def test_reject_modified_plan_and_preserve_hyperlink_on_second_pass(self):
        raw = fixture(TEXT)
        row = plan(TEXT, search=[WORK])
        selected = edits(row)
        for op in selected:
            op['receipt'] = receipt(TEXT, [False] * len(TEXT), [], op)
        choices = [dict(index=1, text=TEXT, items=selected)]
        copy = process(raw, scan, choices)
        (ref,) = process(copy, scan)['references']
        self.assertEqual(ref['links'], [URL])
        self.assertEqual(ref['text'], TEXT + ' ' + URL)
        self.assertFalse(edits(plan(ref['text'], flags=ref['italics'], links=ref['links'])))
        with ZipFile(BytesIO(copy)) as z:
            relationship = xml.fromstring(z.read(RELS))[0]
            self.assertEqual(relationship.get('TargetMode'), 'External')
            self.assertEqual(relationship.get('Target'), URL)
        selected[-1]['change']['url'] = 'https://example.org'
        with self.assertRaisesRegex(ValueError, 'changed'):
            process(raw, scan, choices)

    def test_numbered_issue_conflict_and_ambiguous_book_stay_untouched(self):
        text = TEXT.replace('12(2)', 'Vol. 12, No. 3') + ' ' + URL
        self.assertIn('No. 3', plan(text)['plan']['text'])
        book = 'A. Rao. 2011. Vehicle mechanics, ISBN 9780306406157.'
        self.assertIn('ISBN', plan(book)['plan']['text'])

    def test_explicit_order_year_and_book_volume(self):
        reversed_text = TEXT.replace('12(2), 45-53', '45-53, Vol. 12, No. 2')
        year = TEXT.replace('. 2024.', ' (2024).')
        book = 'A. Rao. 2024. Materials, Vol. 12, No. 2, 12-25, ISBN-13: 9780306406157.'
        for raw, expected, italic in [
            (reversed_text, TEXT, 'IEEE Access'),
            (year, TEXT, 'IEEE Access'),
            (book, 'A. Rao. 2024. Materials, 12(2), 12-25.', 'Materials'),
            (
                TEXT.replace('IEEE Access', 'Journal of Materials Science'),
                TEXT.replace('IEEE Access', 'J. Materials Science'),
                'J. Materials Science',
            ),
        ]:
            with self.subTest(raw=raw):
                row = plan(raw)
                out, flags = render(raw, [o['change'] for o in edits(row)], [False] * len(raw))
                self.assertEqual(out, expected)
                self.assertEqual(''.join(c for c, f in zip(out, flags) if f), italic)
                self.assertFalse(edits(plan(out, flags=flags)))
        for raw in (reversed_text.replace('Vol. ', ''), reversed_text.replace('45-53', '53-45')):
            self.assertNotIn('FIELD_ORDER', [op['rule'] for op in edits(plan(raw))])

    def test_disputed_identity_protects_dependent_changes(self):
        raw = TEXT + ' doi:10.1234/road'
        row = plan(raw, dict(WORK, title=['Different paper'], author=[{'family': 'Smith'}]))
        self.assertEqual(row['doi_status'], 'conflict')
        self.assertFalse(edits(row))

    def test_approval_subset_rechecks_flags_links_and_text(self):
        row = plan(TEXT, search=[WORK])
        ops = edits(row)
        op = next(o for o in ops if o['rule'] == 'JOURNAL_ITALICS')
        op['receipt'] = receipt(TEXT, [False] * len(TEXT), [], op)
        choices = [dict(index=1, text=TEXT, items=[op])]
        copy = process(fixture(TEXT), scan, choices)
        (ref,) = process(copy, scan)['references']
        self.assertEqual(ref['text'], TEXT)
        self.assertFalse(ref['links'])
        with self.assertRaisesRegex(ValueError, 'changed'):
            process(copy, scan, choices)
        with self.assertRaisesRegex(ValueError, 'changed'):
            process(fixture(TEXT.replace('Rao', 'Rai')), scan, choices)
