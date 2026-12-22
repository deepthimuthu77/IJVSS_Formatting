import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from reflint.formatting.check import W
from reflint.research.training_dataset import build, group_id


class DatasetTests(unittest.TestCase):
    def test_groups_normalized_duplicates(self):
        self.assertEqual(group_id('A. Rao. 2024. Safety.'), group_id('A Rao 2024 Safety'))

    def test_record_has_editor_labels_and_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sample.docx'
            body = (
                f'<w:document xmlns:w="{W[1:-1]}"><w:body>'
                '<w:p><w:r><w:t>References:</w:t></w:r></w:p>'
                '<w:p><w:r><w:t>A. Rao. 2024. Safety, IEEE Access, 16(2), 10-20.</w:t></w:r></w:p>'
                '</w:body></w:document>'
            )
            with ZipFile(path, 'w') as document:
                document.writestr('word/document.xml', body)
            records = build([path])
            self.assertEqual(len(records), 1)
            record = records[0]
            self.assertEqual(record['review_status'], 'unreviewed')
            self.assertIsNone(record['editor_label'])
            self.assertEqual(record['fields']['year']['text'], '2024')
            json.dumps(record)
