import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from zipfile import ZipFile
from contextlib import redirect_stdout
from io import StringIO
from reflint.highlight import create, current, process, validate
from reflint.documents.word_notes import COMMENTS, DOC, NS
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
                self.assertEqual(len(ET.fromstring(z.read(COMMENTS))),2)
                self.assertIn(b'w:highlight',z.read(DOC))
            write_doc(pending,'.')
            self.assertEqual(process(pending,'either'),0)
            self.assertEqual(current(review).parent,root/'cleaned')
            self.assertFalse(pending.exists())
            self.assertEqual(review.read_bytes(),before)


class Autofix(unittest.TestCase):
    def test_safe_and_uncertain(self):
        from reflint.formatting.autofix import corrections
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


class JournalItalics(unittest.TestCase):
    def test_confidence(self):
        from reflint.formatting.check import journal_span
        for name in ['IEEE Access','Journal of Vehicle Studies','Int. J. Vehicle Structures & Systems']:
            s = f'A. Rao. 2024. Road safety, {name}, 16(2), 10-20.'
            a,b = journal_span(s)
            self.assertEqual(s[a:b],name)
        for text in ['Road safety, J. Testing, 16(2), 10-20.',
                     'Road safety, IEEE Access, 16.',
                     'IEEE Access, 16(2), 10-20.',
                     'IEEE Access in practice, Unknown, 16(2), 10-20.',
                     'Conference report, IEEE Access, 16(2), 10-20.']:
            self.assertIsNone(journal_span('A. Rao. 2024. '+text))

    def test_split_runs_and_manual_review(self):
        from reflint.formatting.autofix import fix
        from reflint.formatting.check import entries
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            root = Path(tmp)
            paper = root/'sample.docx'
            write_doc(paper,',')
            with ZipFile(paper) as z:
                parts = {k:z.read(k) for k in z.namelist()}
            for name in ['IEEE','Unknown']:
                parts_xml = parts[DOC].decode().replace('Road safety, ',f'Road safety, {name} ')
                parts_xml = parts_xml.replace('Vehicle Studies','Access')
                with ZipFile(paper,'w') as z:
                    for k,v in parts.items():
                        z.writestr(k,parts_xml if k==DOC else v)
                out = root/(name+'.docx')
                fix(paper,out,'either')
                s,flags = next(entries(out))
                a = s.index(name)
                b = s.index(', 16')
                self.assertEqual(s,f'A. Rao. 2024. Road safety, {name} Access, 16(2), 10-20.')
                self.assertFalse(any(flags[:a]+flags[b:]))
                if name=='IEEE':
                    self.assertTrue(all(flags[a:b]))
                    again = root/'again.docx'
                    fix(out,again,'either')
                    self.assertEqual(list(entries(again)),list(entries(out)))
                else:
                    self.assertFalse(flags[a])
                    review = create(paper)
                    self.assertTrue(process(review,'either',True))
                    with ZipFile(current(review)) as z:
                        self.assertIn(b'commentReference',z.read(DOC))
                        self.assertIn(b'highlight',z.read(DOC))
