import json
from io import BytesIO
from threading import Thread
from unittest import TestCase
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from zipfile import ZipFile

from lxml import etree as xml

from reflint.addin_api import Handler, scan
from reflint.formatting.check import W, read_paragraph
from reflint.documents.document import process
from reflint.pipeline import review
from reflint.documents.word_notes import DOC

TEXT = "A. Rao. 2024, Road safety, IEEE Access, 15, 12–23"


class CitationPrivacy(TestCase):
    def test_body_returned_only_when_requested(self):
        self.assertNotIn('body', process(document(), scan))
        self.assertEqual(process(document(), scan, citations=True)['body'], ['Intro'])


def document(protected=False):
    doc = xml.Element(W+'document', nsmap={'w': W[1:-1]})
    body = xml.SubElement(doc, W+'body')
    for line in ['Intro', 'References', TEXT, 'Appendix', TEXT]:
        p = xml.SubElement(body, W+'p')
        if protected and line == TEXT:
            p = xml.SubElement(p, W+'hyperlink')
        for part in (line[:30], line[30:]):
            if part:
                run = xml.SubElement(p, W+'r')
                xml.SubElement(xml.SubElement(run, W+'rPr'), W+'b')
                xml.SubElement(run, W+'t').text = part
    data = BytesIO()
    with ZipFile(data, 'w') as archive:
        archive.writestr(DOC, xml.tostring(doc))
        archive.writestr('[Content_Types].xml', '<Types/>')
        archive.writestr('word/comments.xml', b'editor content')
    return data.getvalue()


def choices(raw):
    ref, = process(raw, scan)['references']
    row, = review([ref['text']], 'local', None, italics=[ref['italics']])
    return [dict(index=ref['paragraph_index'], text=ref['text'],
                 items=[op for op in row['glassbox']['operations'] if op.get('change')])]


class ExportTests(TestCase):
    def test_reject_embedded_objects_and_remote_resources(self):
        for name, data in [
            ('word/embeddings/object.bin', b'example'),
            ('word/_rels/settings.xml.rels', b'<Relationships><Relationship Type="attachedTemplate" '
             b'TargetMode="External" Target="https://example.org/template"/></Relationships>'),
        ]:
            buf = BytesIO(document())
            with ZipFile(buf, 'a') as archive:
                archive.writestr(name, data)
            with self.assertRaisesRegex(ValueError, 'objects'):
                process(buf.getvalue(), scan)

    def test_can_edit_around_bookmarks_comments_and_fields_but_not_inside(self):
        for marker in ('bookmark', 'commentRange', 'fldSimple', 'complexField'):
            with self.subTest(marker=marker):
                buf = BytesIO()
                with ZipFile(BytesIO(document())) as old, ZipFile(buf, 'w') as new:
                    doc = xml.fromstring(old.read(DOC))
                    p = list(doc.iter(W+'p'))[2]
                    p.clear()

                    def run(parent, value):
                        xml.SubElement(xml.SubElement(parent, W+'r'), W+'t').text = value

                    before, after = TEXT.split('IEEE Access')
                    run(p, before)
                    if marker == 'fldSimple':
                        run(xml.SubElement(p, W+marker, {W+'instr': 'REF journal'}), 'IEEE Access')
                    elif marker == 'complexField':
                        def field(kind):
                            xml.SubElement(xml.SubElement(p, W+'r'), W+'fldChar', {W+'fldCharType': kind})
                        field('begin')
                        xml.SubElement(xml.SubElement(p, W+'r'), W+'instrText').text = ' REF journal '
                        field('separate')
                        run(p, 'IEEE Access')
                        field('end')
                    else:
                        xml.SubElement(p, W+marker+'Start', {W+'id': '7'})
                        run(p, 'IEEE Access')
                        xml.SubElement(p, W+marker+'End', {W+'id': '7'})
                    run(p, after)
                    protected = [xml.tostring(child) for child in list(p)[1:-1]]
                    new.writestr(DOC, xml.tostring(doc))
                    new.writestr('[Content_Types].xml', '<Types/>')
                raw = buf.getvalue()
                self.assertEqual(process(raw, scan)['references'][0]['barriers'],
                                 [(len(before), len(before) + len('IEEE Access'))])
                options = choices(raw)
                with self.assertRaisesRegex(ValueError, 'complex'):
                    process(raw, scan, options)
                options[0]['items'] = [op for op in options[0]['items'] if op['rule'] == 'YEAR_PUNCTUATION']
                revised = process(raw, scan, options)
                with ZipFile(BytesIO(revised)) as src:
                    p = list(xml.fromstring(src.read(DOC)).iter(W+'p'))[2]
                    self.assertIn('2024. Road', read_paragraph(p)[0])
                    self.assertEqual(protected, [xml.tostring(child) for child in list(p)[-1-len(protected):-1]])

    def test_exact_changes_and_second_pass(self):
        raw = document()
        self.assertEqual(process(raw, scan, []), raw)
        decisions = choices(raw)
        self.assertEqual(len(decisions[0]['items']), 3)
        decisions[0]['items'][0]['change']['replacement'] = 'ignored browser value'
        copy = process(raw, scan, decisions)
        self.assertEqual(choices(copy)[0]['items'], [])
        with ZipFile(BytesIO(copy)) as archive:
            self.assertEqual(archive.read('word/comments.xml'), b'editor content')
            paragraphs = xml.fromstring(archive.read(DOC)).find(W+'body').findall(W+'p')
            self.assertEqual([read_paragraph(p)[0] for p in paragraphs],
                             ['Intro', 'References', TEXT.replace('2024,', '2024.')+'.', 'Appendix', TEXT])
            original, flags = read_paragraph(paragraphs[2])
            self.assertEqual(''.join(c for c, on in zip(original, flags) if on), 'IEEE Access')
            for run in paragraphs[2].iter(W+'r'):
                self.assertIsNotNone(run.find(W+'rPr/'+W+'b'))

    def test_reject_invalid_stale_overlap_and_complex_content(self):
        raw = document()
        with self.assertRaises(ValueError):
            process(b'broken', scan)
        with self.assertRaisesRegex(ValueError, 'complex'):
            process(document(True), scan, choices(raw))
        self.assertIn('protected', process(document(True), scan)['references'][0])
        records = choices(raw)
        records[0]['items'] *= 2
        with self.assertRaisesRegex(ValueError, 'overlap'):
            process(raw, scan, records)
        records[0]['text'] = 'stale'
        with self.assertRaisesRegex(ValueError, 'changed'):
            process(raw, scan, records)
        with self.assertRaisesRegex(ValueError, 'manual'):
            process(raw, scan, [dict(index=2, text=TEXT, items=[dict(rule='UNKNOWN', start=0, end=1)])])


class LocalWebTests(TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server = server
        server.web = True
        server.doi_titles = {}
        server.doi_cache = server.reference_type_fallback = None
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.client = HTTPConnection(*server.server_address, timeout=5)
        self.addCleanup(self.client.close)

    def test_hosted_scan_requires_key_and_approved_origin(self):
        self.server.web = False
        self.server.hosted = True
        self.server.word_origins = {'https://pane.example.org'}
        self.server.access_token = 'test-key' * 6
        headers = {'Content-Type': 'application/json', 'Origin': 'https://pane.example.org'}
        body = json.dumps({'paragraphs': ['References', TEXT]})
        def post(path, extra):
            self.client.request('POST', path, body, {**headers, **extra})
            response = self.client.getresponse()
            response.read()
            return response.status
        valid = {'Authorization': 'Bearer ' + self.server.access_token}
        self.assertEqual(post('/scan', {}), 401)
        self.assertEqual(post('/scan', {'Authorization': 'Bearer invalid'}), 401)
        self.assertEqual(post('/scan', {**valid, 'Origin': 'https://other.example.org'}), 403)
        self.assertEqual(post('/document', valid), 403)
        self.assertEqual(post('/scan', valid), 200)

    def test_word_requests_only_allow_the_configured_pane(self):
        self.server.web = False
        self.server.word_origins = {'https://pane.example.org'}
        for origin, status in [('https://pane.example.org', 204), ('null', 403),
                               ('https://unrelated.example.org', 403)]:
            headers = {'Origin': origin, 'Content-Type': 'application/json'}
            self.client.request('OPTIONS', '/extract', headers=headers)
            response = self.client.getresponse()
            self.assertEqual(response.status, status)
            self.assertEqual(response.getheader('Access-Control-Allow-Origin'),
                             origin if status == 204 else None)
            response.read()
            body = json.dumps(dict(texts=[TEXT], engine='local'))
            self.client.request('POST', '/extract', body, headers)
            response = self.client.getresponse()
            self.assertEqual(response.status, 200 if status == 204 else 403)
            response.read()

    def test_invalid_flags_cannot_authorize_edits(self):
        body = json.dumps(dict(texts=[TEXT], engine='local', italics=[['false']*len(TEXT)]))
        self.client.request('POST', '/extract', body, {'Content-Type': 'application/json'})
        response = self.client.getresponse()
        self.assertEqual(response.status, 400)
        self.assertIn('Italics', json.load(response)['error'])

    def test_shortcuts_require_same_origin_active_launcher_and_fixed_action(self):
        from unittest.mock import patch
        port = self.server.server_port
        headers = {'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{port}',
                   'X-RefLint-Instance': 'trial'}
        def submit(body, values=headers):
            self.client.request('POST', '/quick-launch', json.dumps(body), values)
            response = self.client.getresponse()
            response.read()
            return response.status
        with patch('reflint.quick_launch.pin_shortcut', return_value='requested') as pin:
            self.assertEqual(submit({'action': 'pin'}), 403)
            self.server.instance = 'trial'
            for bad in [{'Origin': 'https://example.org'}, {'X-RefLint-Instance': 'other'},
                        {'Sec-Fetch-Site': 'cross-site'}]:
                self.assertEqual(submit({'action': 'pin'}, {**headers, **bad}), 403)
            self.assertEqual(submit({'action': 'pin', 'path': 'other'}), 400)
            self.assertEqual(submit({'action': 'other'}), 400)
            pin.assert_not_called()
            self.assertEqual(submit({'action': 'pin'}), 200)
            pin.assert_called_once_with('pin')

    def test_setup_checks_only_known_engines(self):
        from unittest.mock import patch
        with patch('reflint.parsing.grobid.HTTPConnection') as connect:
            service = connect.return_value
            response = service.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'true'
            def probe(engine):
                self.client.request('POST', '/setup-check', json.dumps({'engine': engine}),
                                    {'Content-Type': 'application/json'})
                return self.client.getresponse()

            self.assertEqual(probe('https://example.org').status, 400)
            connect.assert_not_called()
            self.assertTrue(json.load(probe('deep'))['ready'])
            connect.assert_called_once_with('127.0.0.1', 18071, timeout=2)
            service.request.assert_called_once_with('GET', '/api/isalive')
            response.status = 302
            self.assertFalse(json.load(probe('crf'))['ready'])
            service.request.side_effect = TimeoutError
            self.assertFalse(json.load(probe('crf'))['ready'])

    def test_http_request_contract_and_recovery(self):
        for route, body, mime, extra, status in [
            ('/scan', b'{}', 'octet-stream', {}, 415),
            ('/document', b'{}', 'json', {}, 415),
            ('/document', b'{}', 'octet-stream', {'Selection-Bytes': '1'}, 400),
            ('/export', b'{}', 'octet-stream', {}, 400),
            ('/extract', b'{"online": "false"}', 'json', {}, 400),
            ('/extract', b'{"private reference"', 'json', {}, 400),
            ('/extract', b'{"texts":["A. Roy. 2024. Example."],"engine":"local"}', 'json', {}, 200),
        ]:
            with self.subTest(route=route, status=status):
                self.client.request('POST', route, body, {'Content-Type': 'application/'+mime, **extra})
                response = self.client.getresponse()
                data = response.read()
                self.assertEqual(response.status, status, data)
                self.assertEqual(response.getheader('Cache-Control'), 'no-store')
                self.assertNotIn(b'private reference', data)

    def test_same_origin_offline_scan_and_export(self):
        self.client.request('GET', '/')
        page = self.client.getresponse()
        self.assertEqual(page.getheader('Referrer-Policy'), 'no-referrer')
        self.assertIn("object-src 'none'", page.getheader('Content-Security-Policy'))
        self.assertIn(b'Paste text', page.read())
        raw = document()
        binary = {'Content-Type': 'application/octet-stream'}
        self.client.request('POST', '/document', raw, {**binary, 'Origin': 'https://example.org'})
        self.assertEqual(self.client.getresponse().status, 403)
        self.client.request('POST', '/document', raw, binary)
        ref, = json.load(self.client.getresponse())['references']
        self.assertEqual(ref['text'], TEXT)
        request = json.dumps(dict(texts=[TEXT], engine='local', italics=[ref['italics']],
                                  source_ids=[ref['source_id']]))
        self.client.request('POST', '/extract', request.encode(), {'Content-Type': 'application/json'})
        result, = json.load(self.client.getresponse())['results']
        self.assertFalse(result['lookup_enabled'])
        items = [op for op in result['glassbox']['operations'] if op.get('change')]
        selection = json.dumps([dict(index=2, text=TEXT, items=items)], ensure_ascii=False).encode()
        different = BytesIO(raw)
        with ZipFile(different, 'a') as z:
            z.writestr('word/footer1.xml', '<footer/>')
        for invalid, file in [(json.dumps(choices(raw)).encode(), raw), (selection, different.getvalue())]:
            self.client.request('POST', '/export', invalid+file, {**binary, 'Selection-Bytes': str(len(invalid))})
            blocked = self.client.getresponse()
            self.assertEqual(blocked.status, 400)
            self.assertIn('Scan again', json.load(blocked)['error'])
        self.client.request('POST', '/export', selection+raw,
                            {**binary, 'Selection-Bytes': str(len(selection))})
        response = self.client.getresponse()
        self.assertEqual(response.getheader('Cache-Control'), 'no-store')
        self.assertFalse(choices(response.read())[0]['items'])
