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


class Autofix(unittest.TestCase):
    def test_safe_and_uncertain(self):
        from autofix import corrections
        def apply(s):
            edits = corrections(s,[False]*len(s),'either')
            return ''.join(edits.get(i,c) for i,c in enumerate(s))
        raw = 'A. Rao et al., 2024, Safety. J. Testing, 16(2) 10-20'
        expected = 'A. Rao et al. 2024. Safety. J. Testing, 16(2), 10-20.'
        self.assertEqual(apply(raw),expected)
        self.assertEqual(apply(expected),expected)
        for text in ['A. Rao. 2024. Safety. J. Testing, 16(2), 10-20 https://doi.org/10.1234/test-20',
                     'A. Rao, 2024. PhD Thesis, University', 'Unknown, 2024. Title']:
            self.assertEqual(apply(text),text)

    def test_clean_result(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            root = Path(tmp)
            paper = root/'demo.docx'
            write_doc(paper,',')
            before = paper.read_bytes()
            create(paper)
            review = root/'reviews/demo/demo-review.docx'
            self.assertFalse(process(review,'either',True))
            self.assertEqual(paper.read_bytes(),before)
            self.assertEqual(validate(current(review),'either')[0],0)
