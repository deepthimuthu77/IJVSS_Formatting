import json
from unittest import TestCase

from reflint.library import import_library


class LibraryTests(TestCase):
    def test_equivalent_formats(self):
        bib = '@article{rao, author={Rao, Amit}, title={{Road} safety}, year={2024}, journal={Traffic}, volume={12}, pages={1--9}, doi={10.1234/test}}'
        ris = 'TY  - JOUR\nAU  - Rao, Amit\nTI  - Road safety\nJO  - Traffic\nVL  - 12\nPY  - 2024/01\nSP  - 1\nEP  - 9\nDO  - 10.1234/test\nER  - '
        csl = json.dumps([{'author': [{'given': 'Amit', 'family': 'Rao'}], 'title': 'Road safety',
                           'container-title': 'Traffic', 'volume': '12', 'issued': {'date-parts': [[2024]]},
                           'page': '1–9', 'DOI': 'https://doi.org/10.1234/test'}])
        for kind, content in [('bib', bib), ('ris', ris), ('json', csl)]:
            record, = import_library(kind, content)
            self.assertEqual(record['text'], 'A. Rao. 2024. Road safety, Traffic, 12, 1–9. https://doi.org/10.1234/test')

    def test_no_partial_import_or_fabricated_fields(self):
        for kind, bad in [('json', '[{"title":"One"},{}]'), ('ris', 'TY  - JOUR\nTI  - A'),
                          ('bib', '@misc{a,title={One}}\n@book{bad'), ('json', '[null]')]:
            with self.assertRaises(ValueError):
                import_library(kind, bad)
        entry, = import_library('json', '{"title":"道路"}')
        self.assertEqual(entry['text'], '道路.')
