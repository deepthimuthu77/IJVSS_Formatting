"""Serve the Word task pane or the loopback-only browser workspace."""
import argparse
import hmac
import json
import logging
import socket
import sys
import sqlite3
import ssl
import os
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .classifier import DEFAULT_MODEL, load_model
from . import quick_launch
from .formatting.operations import inspect_text
from .verification.crossref_verify import clean_doi
from .research.train_logistic import metadata_tokens
from .verification.proposals import propose
from .pipeline import review
from .startup import open_workspace
from .parsing.grobid import available
from .documents.approval import receipt

ASSETS = Path(__file__).resolve().parents[2] / 'addin'
DEFAULT_DOI_CACHE = ASSETS.parent / 'data/crossref_cache.sqlite3'
MAX_BODY = 2_000_000
MIN_MODEL_SCORE = 0.75
LOGGER = logging.getLogger(__name__)


class ReferenceTypeFallback:
    def __init__(self, artifact):
        self.features = artifact['features']
        self.classifier = artifact['classifier']

    def suggest(self, texts):
        inputs = [f'{text} {metadata_tokens(text)}' for text in texts]
        estimates = self.classifier.predict_proba(self.features.transform(inputs))
        for scores in estimates:
            best = scores.argmax()
            score = float(scores[best])
            if score >= MIN_MODEL_SCORE:
                yield str(self.classifier.classes_[best]), score
            else:
                yield None


def load_fallback(model_path):
    try:
        fallback = ReferenceTypeFallback(load_model(model_path))
        # Catch incompatible or incomplete artifacts before accepting scans.
        list(fallback.suggest(['A. Rao. 2024. Example reference, Example Journal, 1, 1-5.']))
        return fallback
    except Exception as exc:
        LOGGER.warning('Reference type model unavailable (%s). Running rule checks.', exc)
        return None


def load_doi_titles(path):
    if not path.is_file():
        return {}
    titles = {}
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as connection:
            for key, payload in connection.execute("SELECT key, response FROM crossref_cache WHERE key LIKE 'doi:%'"):
                try:
                    work = json.loads(payload)
                    identifier = clean_doi(work['DOI']).casefold()
                    title = work['title'][0]
                except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                    continue
                if identifier == key[4:] and isinstance(title, str):
                    titles[identifier] = title
    except sqlite3.Error as exc:
        LOGGER.warning('Crossref title cache unavailable (%s).', exc)
    return titles


def scan(paragraphs, fallback=None, doi_titles=None, *, individual=False):
    if not isinstance(paragraphs, list) or len(paragraphs) > 5000:
        raise ValueError('Expected an array of document paragraphs (maximum 5000).')
    import re
    def paragraph_text(value):
        return value.get('text', '') if isinstance(value, dict) else value

    def is_references_heading(value):
        text = paragraph_text(value)
        if not isinstance(text, str):
            return False
        normalized = re.sub(r'[\u00a0\t\r\n]+', ' ', text).strip()
        normalized = re.sub(r'^\s*(?:\d+[.)]?|[IVXLC]+[.)]?)\s*', '', normalized, flags=re.I)
        return bool(re.fullmatch(r'references(?:\s*[:.]?\s*(?:\(\s*\d+\s*\)|\d+)?)?', normalized, re.I))

    heading = next((i for i, p in enumerate(paragraphs) if is_references_heading(p)), None)
    if heading is None:
        raise ValueError('No References heading was found. Add a standalone paragraph named References, References:, or References (n).')
    results = []
    candidates = []
    for index in range(heading + 1, len(paragraphs)):
        value = paragraphs[index]
        if isinstance(value, dict):
            if not individual and value.get('heading') is True:
                break
            text_value, supplied_flags = value.get('text'), value.get('italics')
        else:
            text_value, supplied_flags = value, None
        if not isinstance(text_value, str):
            raise ValueError('Every paragraph must be text.')
        text = text_value.strip()
        if not text:
            continue
        if not individual and re.match(r'^(?:appendi(?:x|ces)|acknowledg(?:e)?ments?|author biographies|ijvss authors checklist|points to check before submission|s\.\s*no\.?|supplement|declarations|funding|conflict of interest)\b', text, re.I):
            break
        observed = None
        if isinstance(supplied_flags, list) and len(supplied_flags) == len(text_value):
            leading = len(text_value) - len(text_value.lstrip())
            observed = supplied_flags[leading:leading + len(text)]
        parsed, findings, edits = inspect_text(text, observed, doi_titles)
        reference_type = parsed['reference_type']
        row = {'paragraph_index': index, 'reference_number': len(results) + 1,
               'text': text, 'reference_type': reference_type,
               'reference_type_source': 'rules' if reference_type != 'unknown' else 'unresolved',
               'findings': findings}
        row['minor_corrections'] = [
            dict(edit, reference_text=text, paragraph_index=index, reference_number=len(results) + 1)
            for edit in list(edits.values())[:1]]
        fields = parsed['fields']
        if reference_type == 'unknown' and 'year' in fields and 'authors' in fields:
            candidates.append(row)
        results.append(row)
    if not results:
        raise ValueError('No reference paragraphs were found after the heading.')
    if fallback is not None and candidates:
        try:
            suggestions = list(fallback.suggest([row['text'] for row in candidates]))
            paired = list(zip(candidates, suggestions, strict=True))
            for row, suggestion in paired:
                if suggestion is not None:
                    reference_type, score = suggestion
                    row.update(reference_type=reference_type, reference_type_source='ml',
                               reference_type_score=round(score, 3))
        except Exception:
            LOGGER.exception('Reference type fallback failed. Returning rule results.')
    return {'references': results, 'summary': {
        'references': len(results),
        'errors': sum(f['severity'] == 'error' for r in results for f in r['findings']),
        'warnings': sum(f['severity'] == 'warning' for r in results for f in r['findings']),
        'ml_suggestions': sum(r['reference_type_source'] == 'ml' for r in results)}}


class Handler(BaseHTTPRequestHandler):
    timeout = 30
    server_version = 'RefLint'
    sys_version = ''

    @property
    def web(self):
        return getattr(self.server, 'web', False)

    def local_request(self):
        host = self.headers.get('Host')
        port = self.server.server_port
        return (host in (f'127.0.0.1:{port}', f'localhost:{port}')
                and self.headers.get('Origin', 'http://' + str(host)) == 'http://' + str(host))

    def word_origin(self):
        origin = self.headers.get('Origin')
        if getattr(self.server, 'hosted', False):
            return self.headers.get_all('Origin', []) == [origin] and origin in self.server.word_origins
        port = self.server.server_port
        return (not self.web and origin is not None and
                (origin in (f'https://localhost:{port}', f'https://127.0.0.1:{port}')
                 or origin in getattr(self.server, 'word_origins', ())))

    def reject_request(self, status=403, message='Use the configured RefLint workspace.'):
        # Drain small requests before closing so Windows clients receive the error.
        length = self.headers.get('Content-Length', '')
        if length.isascii() and length.isdigit() and len(length) <= 5 and int(length) <= 65536:
            self.rfile.read(int(length))
        return self._json(status, {'error': message})

    def log_request(self, *args):
        # Do not log paths, query strings or manuscript identifiers.
        pass

    def end_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
        if self.web:
            self.send_header('Content-Security-Policy', "default-src 'self'; frame-ancestors 'none'; "
                             "base-uri 'none'; form-action 'none'; object-src 'none'; connect-src 'self'")
        super().end_headers()

    def _json(self, code, payload):
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        origin = self.headers.get('Origin')
        if self.word_origin():
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.web and not self.local_request():
            return self._json(403, {'error': 'Open RefLint on localhost.'})
        route = urlparse(self.path).path
        assets = {'/': ('taskpane.html', 'text/html; charset=utf-8'),
                  '/taskpane.html': ('taskpane.html', 'text/html; charset=utf-8'),
                  '/word/taskpane.js': ('word/taskpane.js', 'text/javascript; charset=utf-8'),
                  '/shared/client.js': ('shared/client.js', 'text/javascript; charset=utf-8'),
                  '/shared/onboarding.js': ('shared/onboarding.js', 'text/javascript; charset=utf-8'),
                  '/shared/setup.js': ('shared/setup.js', 'text/javascript; charset=utf-8'),
                  '/shared/setup.css': ('shared/setup.css', 'text/css; charset=utf-8'),
                  '/shared/workspace.js': ('shared/workspace.js', 'text/javascript; charset=utf-8'),
                  '/shared/approvals.js': ('shared/approvals.js', 'text/javascript; charset=utf-8'),
                  '/shared/session.js': ('shared/session.js', 'text/javascript; charset=utf-8'),
                  '/shared/vault.js': ('shared/vault.js', 'text/javascript; charset=utf-8'),
                  '/shared/account.js': ('shared/account.js', 'text/javascript; charset=utf-8'),
                  '/shared/checkpoints.js': ('shared/checkpoints.js', 'text/javascript; charset=utf-8'),
                  '/shared/library.js': ('shared/library.js', 'text/javascript; charset=utf-8'),
                  '/shared/citations.js': ('shared/citations.js', 'text/javascript; charset=utf-8'),
                  '/shared/interaction.js': ('shared/interaction.js', 'text/javascript; charset=utf-8'),
                  '/word/review.js': ('word/review.js', 'text/javascript; charset=utf-8'),
                  '/config.js': ('config.js', 'text/javascript; charset=utf-8'),
                  '/shared/style.css': ('shared/style.css', 'text/css; charset=utf-8'),
                  '/icon.png': ('icon.png', 'image/png'),
                  '/icon.svg': ('icon.svg', 'image/svg+xml')}
        if self.web:
            assets['/'] = ('web/web.html', 'text/html; charset=utf-8')
            assets['/web/web.js'] = ('web/web.js', 'text/javascript; charset=utf-8')
        if route == '/health':
            return self._json(200, {'status': 'ok',
                                    'instance': getattr(self.server, 'instance', None),
                                    'shortcut': getattr(self.server, 'shortcut', 'manual'),
                                    'ml_fallback_enabled': self.server.reference_type_fallback is not None,
                                    'doi_metadata_available': bool(self.server.doi_titles)})
        if route not in assets:
            return self._json(404, {'error': 'Not found'})
        name, mime = assets[route]
        content = (ASSETS / name).read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        route = urlparse(self.path).path
        if getattr(self.server, 'hosted', False):
            if not self.word_origin() or route not in ('/scan', '/extract', '/proposals'):
                return self.reject_request()
            values = self.headers.get_all('Authorization', [])
            expected = 'Bearer ' + self.server.access_token
            if len(values) != 1 or not hmac.compare_digest(values[0].encode(), expected.encode()):
                return self.reject_request(401, 'Enter a valid editor access key in Scan settings.')
        lengths = self.headers.get_all('Content-Length', [])
        if ('Transfer-Encoding' in self.headers or len(lengths) != 1 or not lengths[0].isascii()
                or not lengths[0].isdigit() or len(lengths[0]) > 10
                or len(self.headers.get_all('Selection-Bytes', [])) > 1):
            return self._json(400, {'error': 'A single valid request length is required.'})
        if not self.web and (('Origin' in self.headers and not self.word_origin())
                             or self.headers.get_content_type() != 'application/json'):
            return self.reject_request()
        if self.web and (not self.local_request() or self.headers.get_content_type() not in
                         ('application/json', 'application/octet-stream')):
            return self.reject_request()
        if self.web and route in ('/document', '/export'):
            if self.headers.get_content_type() != 'application/octet-stream':
                return self.reject_request(415, 'Send a binary Word document.')
            return self.document(route)
        if route == '/quick-launch':
            if (not self.web or not getattr(self.server, 'instance', None)
                    or self.headers.get_all('Origin') != ['http://' + self.headers['Host']]
                    or self.headers.get('Sec-Fetch-Site') not in (None, 'same-origin')
                    or self.headers.get('X-RefLint-Instance') != self.server.instance):
                return self.reject_request()
        elif route not in ('/scan', '/proposals', '/extract', '/import', '/setup-check'):
            return self._json(404, {'error': 'Not found'})
        if self.headers.get_content_type() != 'application/json':
            return self.reject_request(415, 'Send the scan request as JSON.')
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length <= 0 or length > MAX_BODY:
                return self._json(413, {'error': 'Document payload is empty or too large.'})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError('A JSON object is required.')
            if any(type(payload.get(flag, False)) is not bool for flag in ('online', 'search_titles')):
                raise ValueError('Verification options must be true or false.')
            if route == '/quick-launch':
                if payload not in ({'action': 'pin'}, {'action': 'desktop'}):
                    raise ValueError('Choose a supported shortcut action.')
                return self._json(200, {'result': quick_launch.pin_shortcut(payload['action'])})
            if route == '/setup-check':
                return self._json(200, {'ready': available(payload.get('engine'))})
            if route == '/import':
                from .library import import_library
                return self._json(200, {'records': import_library(payload.get('format'), payload.get('content'))})
            if route == '/extract':
                if getattr(self.server, 'hosted', False) and payload.get('engine') != 'local':
                    return self._json(400, {'error': 'Select RefLint · Local for hosted scans.'})
                try:
                    rows = review(payload.get('texts'), payload.get('engine'),
                                  self.server.doi_cache, payload.get('online') is True,
                                  payload.get('search_titles') is True,
                                  italics=payload.get('italics'), links=payload.get('links'),
                                  doi_titles=self.server.doi_titles)
                except ConnectionError as exc:
                    return self._json(503, {'error': str(exc)})
                if self.web:
                    links = payload.get('links') or [None] * len(rows)
                    sources = payload.get('source_ids', [None] * len(rows))
                    if not isinstance(sources, list) or len(sources) != len(rows):
                        raise ValueError('Invalid source list. Scan again.')
                    for i, flags in enumerate(payload.get('italics') or []):
                        source = sources[i]
                        if flags is not None and isinstance(source, str) and len(source) == 64:
                            for op in rows[i]['glassbox']['operations']:
                                if 'change' in op:
                                    op['receipt'] = receipt(payload['texts'][i], flags, links[i], op, source)
                return self._json(200, {'results': rows})
            if route == '/scan':
                return self._json(200, scan(payload.get('paragraphs'), self.server.reference_type_fallback,
                                            self.server.doi_titles, individual=self.web))
            return self._json(200, {'proposals': propose(payload.get('references'), self.server.doi_cache)})
        except (json.JSONDecodeError, UnicodeError, RecursionError):
            return self._json(400, {'error': 'Invalid JSON. Check the request and scan again.'})
        except (ValueError, TypeError, AttributeError) as exc:
            return self._json(400, {'error': str(exc)})

    def document(self, route):
        from .documents.document import MAX_FILE, process

        def inspect(paragraphs):
            return scan(paragraphs, self.server.reference_type_fallback, self.server.doi_titles)

        try:
            length = int(self.headers.get('Content-Length', '0'))
            size = int(self.headers.get('Selection-Bytes', '0'))
            if (route == '/document' and size) or (route == '/export' and size <= 0):
                return self.reject_request(400, 'Invalid edit selection length for this operation.')
            if not 0 < length - size <= MAX_FILE or not 0 <= size <= MAX_BODY:
                raise ValueError('Document or selection is too large.')
            if route == '/document':
                return self._json(200, process(self.rfile.read(length), inspect, web=True,
                                               citations=self.headers.get('Check-Citations') == 'yes'))
            selections = json.loads(self.rfile.read(size))
            if not isinstance(selections, list):
                raise ValueError('Choose changes before exporting.')
            data = process(self.rfile.read(length-size), inspect, selections, web=True)
        except (json.JSONDecodeError, UnicodeError, RecursionError):
            return self._json(400, {'error': 'Invalid selection. Scan the document again.'})
        except (ValueError, TypeError, AttributeError, IndexError) as exc:
            return self._json(400, {'error': str(exc)})
        self.send_response(200)
        self.send_header('Content-Type', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        if not self.word_origin():
            return self._json(403, {'error': 'Cross-origin access is disabled.'})
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', self.headers['Origin'])
        self.send_header('Vary', 'Origin')
        self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, Authorization')
        self.end_headers()


class WorkspaceServer(ThreadingHTTPServer):
    # Windows can otherwise deliver requests to an older workspace on the same port.
    allow_reuse_address = os.name != 'nt'

    def server_bind(self):
        if os.name == 'nt':
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main(argv=None, *, launch=False, fallback_port=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cert', type=Path)
    parser.add_argument('--key', type=Path)
    parser.add_argument('--port', type=int, default=int(os.environ.get('PORT', '8765')))
    parser.add_argument('--host', default=os.environ.get('HOST', '127.0.0.1'))
    parser.add_argument('--no-tls', action='store_true', help='Run plain HTTP behind a managed HTTPS proxy')
    parser.add_argument('--web', action='store_true', help='Open the local browser workflow on loopback')
    parser.add_argument('--hosted', action='store_true', help='Require editor authentication for remote scans')
    parser.add_argument('--model', type=Path, default=DEFAULT_MODEL,
                        help='RefLint .npz classifier or trusted, version-matched .joblib file')
    parser.add_argument('--no-ml', action='store_true', help='Scan using rules only')
    parser.add_argument('--doi-cache', type=Path,
                        default=Path(os.environ.get('REFLINT_DOI_CACHE', str(DEFAULT_DOI_CACHE))),
                        help='Local SQLite cache for Crossref metadata')
    args = parser.parse_args(argv)
    if args.hosted and args.web:
        parser.error('Document uploads are local only.')
    if args.hosted and (len(os.environ.get('REFLINT_ACCESS_TOKEN', '').strip()) < 32
                        or not os.environ.get('REFLINT_WORD_ORIGINS', '').strip()):
        parser.error('Hosted mode requires an editor access key and an allowed HTTPS origin.')
    if args.web:
        args.host, args.no_tls = '127.0.0.1', True
    if not 0 <= args.port <= 65535:
        parser.error('Choose a port from 0 to 65535.')
    desktop = (args.web and launch and fallback_port and args.port == quick_launch.DEFAULT_PORT
               and not args.no_ml and args.model == DEFAULT_MODEL)
    preferred = args.port
    if desktop:
        preferred, running = quick_launch.previous_workspace()
        if running:
            address = f'http://localhost:{preferred}'
            print(f'Reopening RefLint: {address}', flush=True)
            open_workspace(address, wait=True)
            return
    try:
        try:
            server = WorkspaceServer((args.host, preferred), Handler)
        except OSError:
            if not (args.web and fallback_port and args.port):
                raise
            for port in range(args.port, min(65536, args.port + 11)):
                if port == preferred:
                    continue
                try:
                    server = WorkspaceServer((args.host, port), Handler)
                    break
                except OSError:
                    continue
            else:
                raise
            print('Preferred port busy. Accounts and saves are separate at each address.', file=sys.stderr)
    except OSError as exc:
        parser.error(f'Cannot start on {args.host}:{args.port}. Check for a running server '
                     f'or choose another port with --port. {exc}')
    server.web = args.web
    server.hosted = args.hosted
    server.access_token = os.environ.get('REFLINT_ACCESS_TOKEN', '').strip()
    server.word_origins = {value.strip() for value in os.environ.get('REFLINT_WORD_ORIGINS', '').split(',')
                           if value.strip().startswith('https://')}
    scheme = 'http'
    if not args.no_tls:
        if not args.cert or not args.key:
            parser.error('--cert and --key are required unless --no-tls is used')
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(args.cert, args.key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        scheme = 'https'
    server.reference_type_fallback = None if args.no_ml else load_fallback(args.model)
    server.doi_titles = load_doi_titles(args.doi_cache)
    server.doi_cache = args.doi_cache
    hostname = 'localhost' if args.web else args.host
    address = f'{scheme}://{hostname}:{server.server_port}'
    print(f'RefLint: {address}', flush=True)
    with server:
        if desktop:
            server.shortcut = quick_launch.install_shortcut()
            quick_launch.remember_workspace(server)
        if args.web and launch:
            open_workspace(address)
        server.serve_forever()


if __name__ == '__main__':
    main()
