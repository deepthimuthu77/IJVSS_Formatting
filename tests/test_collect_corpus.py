import json
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from reflint.research.collect_corpus import accept, examples, export, render


class CorpusTests(unittest.TestCase):
    def source(self, **overrides):
        return {
            'type': 'journal-article', 'DOI': '10.1234/corpus',
            'title': ['A study of vehicle dynamics'],
            'author': [{'given': 'Anne-Marie', 'family': 'Rao'},
                       {'given': 'B.', 'family': 'Das'}],
            'issued': {'date-parts': [[2024]]}, 'container-title': ['Journal of Testing'],
            'volume': '12', 'issue': '2', **overrides,
        }

    def test_requires_explicit_evidence_for_article_numbers(self):
        self.assertIsNone(accept(self.source(page='12345')))
        self.assertEqual(accept(self.source(page='12-24'))['reference_type'], 'journal')
        work = accept(self.source(**{'article-number': '12345'}))
        self.assertEqual(work['reference_type'], 'article')
        text, spans = render(work)
        self.assertEqual(text[slice(*spans[0])], 'Journal of Testing')
        self.assertIn('A.-M. Rao and B. Das. 2024.', text)
        for variant in examples(work):
            for edit in variant['errors']:
                if edit['action'] == 'replace':
                    repair = variant['text'][:edit['start']] + edit['replacement'] + variant['text'][edit['end']:]
                    self.assertEqual(repair, text)

    def test_keeps_all_variants_in_their_works_split(self):
        works = [accept(self.source(DOI=f'10.1234/corpus-{n}', page='12-24')) for n in range(20)]
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(io.StringIO()):
            path = Path(temp)
            export(works, {'journal': 20}, path)
            rows = [json.loads(line) for line in (path / 'citations.jsonl').read_text().splitlines()]
        splits = {}
        for row in rows:
            self.assertEqual(splits.setdefault(row['work_id'], row['split']), row['split'])
            if row['errors']:
                self.assertEqual(row['split'], 'train')
        self.assertEqual(len(splits), 20)
        self.assertEqual(set(splits.values()), {'train', 'validation', 'test'})

    def test_thesis_can_use_institutional_approval_year(self):
        source = self.source(type='dissertation', issued={'date-parts': [[None]]},
                             approved={'date-parts': [[2021]]},
                             institution=[{'name': 'Test University'}])
        work = accept(source)
        self.assertEqual(work['year'], 2021)
        self.assertEqual(work['year_field'], 'institutional approval')
        self.assertIn(', Test University.', render(work)[0])
