import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from zipfile import ZipFile
from contextlib import redirect_stdout
from io import StringIO
from highlight import create, current, process, validate
from word_notes import COMMENTS, DOC, NS
from xml.etree import ElementTree as ET


def write_doc(path, punctuation):
    xml = f'''<w:document xmlns:w="{NS}"><w:body>
    <w:p><w:r><w:t>References</w:t></w:r></w:p>
    <w:p><w:r><w:t>A. Rao{punctuation} 2024. Road safety, </w:t></w:r>
    <w:r><w:rPr><w:i/></w:rPr><w:t>Vehicle Studies</w:t></w:r>
    <w:r><w:t>, 16(2), 10-20.</w:t></w:r></w:p></w:body></w:document>'''
    with ZipFile(path,'w') as z:
        z.writestr(DOC,xml)
        z.writestr('word/_rels/document.xml.rels','<Relationships/>')
        z.writestr('[Content_Types].xml','<Types/>')


class Validation(unittest.TestCase):
    def test_cycle(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            root = Path(tmp)
            paper = root/'demo.docx'
            write_doc(paper,',')
            create(paper)
            review = root/'reviews/demo/demo-review.docx'
            before = review.read_bytes()
            self.assertEqual(validate(review,'either')[0],1)
            self.assertEqual(before,review.read_bytes())
            self.assertEqual(process(review,'either'),1)
            pending = current(review)
            self.assertEqual(pending.parent,root/'needs_review')
            with ZipFile(pending) as z:
                self.assertEqual(len(ET.fromstring(z.read(COMMENTS))),1)
                self.assertIn(b'w:highlight',z.read(DOC))
            write_doc(pending,'.')
            self.assertEqual(process(pending,'either'),0)
            self.assertEqual(current(review).parent,root/'cleaned')
            self.assertFalse(pending.exists())
            self.assertEqual(review.read_bytes(),before)
