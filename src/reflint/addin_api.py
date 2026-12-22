"""Local HTTPS server for the Word task pane."""
import argparse
import json
import logging
import sqlite3
import ssl
import os
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .findings import Finding, validate_reference, word_italics_findings
from .crossref_verify import clean_doi
from .reference_parser import parse_reference
from .train_logistic import metadata_tokens
from .proposals import propose
from .pipeline import review
from .autofix import corrections
from .rules import title_separator

ASSETS = Path(__file__).resolve().parents[2] / 'addin'
DEFAULT_MODEL = ASSETS.parent / 'data/reference_type_logistic.joblib'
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
        import joblib

        fallback = ReferenceTypeFallback(joblib.load(model_path))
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


def scan(paragraphs, fallback=None, doi_titles=None):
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
            text_value, supplied_flags = value.get('text'), value.get('italics')
        else:
            text_value, supplied_flags = value, None
        if not isinstance(text_value, str):
            raise ValueError('Every paragraph must be text.')
        text = text_value.strip()
        if not text:
            continue
        if re.match(r'^(?:appendi(?:x|ces)|acknowledg(?:e)?ments?|author biographies|ijvss authors checklist|points to check before submission|s\.\s*no\.?|supplement|declarations|funding|conflict of interest)\b', text, re.I):
            break
        observed = None
        if isinstance(supplied_flags, list) and len(supplied_flags) == len(text_value):
            leading = len(text_value) - len(text_value.lstrip())
            observed = supplied_flags[leading:leading + len(text)]
        flags = [value is True for value in observed] if observed is not None else [False] * len(text)
        parsed = parse_reference(text, flags)
        findings = [f.to_dict() for f in validate_reference(text, flags, doi_titles=doi_titles)
                    if f.rule_id not in ('JOURNAL_ITALICS', 'TITLE_ITALICS')]
        if observed is not None:
            findings.extend(f.to_dict() for f in word_italics_findings(text, observed, parsed))
        reference_type = parsed['reference_type']
        row = {'paragraph_index': index, 'reference_number': len(results) + 1,
               'text': text, 'reference_type': reference_type,
               'reference_type_source': 'rules' if reference_type != 'unknown' else 'unresolved',
               'findings': findings}
        minor = []
        for position, replacement in corrections(text, flags, title_separator()).items():
            lo, hi = position, position + 1
            while lo > 0 and not text[lo - 1].isspace():
                lo -= 1
            while hi < len(text) and not text[hi].isspace():
                hi += 1
            before = text[lo:hi]
            if len(before) > 230 or text.count(before) != 1:
                continue
            minor.append({'before': before,
                          'after': text[lo:position] + replacement + text[position + 1:hi],
                          'reference_text': text, 'paragraph_index': index,
                          'reference_number': len(results) + 1})
        row['minor_corrections'] = minor[:1]
        fields = parsed['fields']
        if locator := fields.get('locator'):
            findings.append(Finding('LOCATOR_REVIEW', 'warning', locator['start'], locator['end'],
                                    'Verify whether this is a page or article number.',
                                    'Check the publication’s metadata', 'blue').to_dict())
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
    def _json(self, code, payload):
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        origin = self.headers.get('Origin')
        if origin:
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        route = urlparse(self.path).path
        assets = {'/': ('taskpane.html', 'text/html; charset=utf-8'),
                  '/taskpane.html': ('taskpane.html', 'text/html; charset=utf-8'),
                  '/taskpane.js': ('taskpane.js', 'text/javascript; charset=utf-8'),
                  '/review.js': ('review.js', 'text/javascript; charset=utf-8'),
                  '/config.js': ('config.js', 'text/javascript; charset=utf-8'),
                  '/style.css': ('style.css', 'text/css; charset=utf-8'),
                  '/icon.svg': ('icon.svg', 'image/svg+xml')}
        if route == '/health':
            return self._json(200, {'status': 'ok',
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
        if route not in ('/scan', '/proposals', '/extract'):
            return self._json(404, {'error': 'Not found'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length <= 0 or length > MAX_BODY:
                return self._json(413, {'error': 'Document payload is empty or too large.'})
            payload = json.loads(self.rfile.read(length))
            if route == '/extract':
                try:
                    rows = review(payload.get('texts'), payload.get('engine'),
                                  self.server.doi_cache, payload.get('online') is True,
                                  payload.get('search_titles') is True)
                except ConnectionError as exc:
                    return self._json(503, {'error': str(exc)})
                return self._json(200, {'results': rows})
            if route == '/scan':
                return self._json(200, scan(payload.get('paragraphs'), self.server.reference_type_fallback,
                                            self.server.doi_titles))
            return self._json(200, {'proposals': propose(payload.get('references'), self.server.doi_cache)})
        except (ValueError, TypeError, AttributeError, json.JSONDecodeError) as exc:
            return self._json(400, {'error': str(exc)})

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', self.headers.get('Origin', '*'))
        self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cert', type=Path)
    parser.add_argument('--key', type=Path)
    parser.add_argument('--port', type=int, default=int(os.environ.get('PORT', '8765')))
    parser.add_argument('--host', default=os.environ.get('HOST', '127.0.0.1'))
    parser.add_argument('--no-tls', action='store_true', help='Run plain HTTP behind a managed HTTPS proxy')
    parser.add_argument('--model', type=Path, default=DEFAULT_MODEL,
                        help='Trusted 10,000-work reference-type model artifact')
    parser.add_argument('--no-ml', action='store_true', help='Scan using rules only')
    parser.add_argument('--doi-cache', type=Path,
                        default=Path(os.environ.get('REFLINT_DOI_CACHE', str(DEFAULT_DOI_CACHE))),
                        help='Read-only Crossref SQLite cache for DOI title checks')
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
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
    print(f'RefLint add-in server: {scheme}://{args.host}:{args.port}', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
