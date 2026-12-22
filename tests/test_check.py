import tempfile
import unittest
from zipfile import ZipFile
from reflint.formatting.check import check, entries, W


def scan(before='A. Rao. 2024. Road safety, ', after=', 16(2), 10-20.', italic=True, rule='either'):
    journal = 'Vehicle Studies'
    return check(before+journal+after, [False]*len(before)+[italic]*len(journal)+[False]*len(after),rule)


class Tests(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(scan(), [])
        self.assertEqual(scan(after=', vol. 12, pp. 1–9, https://doi.org/10.1234/a.b'), [])

    def test_italics(self):
        self.assertIn('journal italics', str(scan(italic=False)))

    def test_periods(self):
        result = str(scan('A. Rao, 2024, Road safety, ', ', 16(2), 10-20'))
        for part in ['before year','after year','final full stop']:
            self.assertIn(part,result)

    def test_commas(self):
        result = str(scan(after=' 16(2) 10-20.'))
        self.assertIn('comma before',result)
        self.assertIn('comma after',result)
        self.assertIn('comma after title',str(scan('A. Rao. 2024. Road safety. ',rule='comma')))

    def test_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = tmp+'/test.docx'
            with ZipFile(path,'w') as z:
                body = ''.join(f'<p><r><rPr><i/></rPr><t>{s}</t></r></p>'
                               for s in ['Body','REFERENCES:', 'Entry','Appendix A','Other'])
                z.writestr('word/document.xml',f'<document xmlns="{W[1:-1]}"><body>{body}</body></document>')
            self.assertEqual(list(entries(path)), [('Entry',[True]*5)])
