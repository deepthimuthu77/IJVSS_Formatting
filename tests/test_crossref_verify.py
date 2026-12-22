import io
import json
import sqlite3
import unittest
from urllib.error import URLError

from reflint.verification.crossref_verify import cached_request, verify
from reflint.parsing.reference_parser import parse_reference


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class CrossrefTests(unittest.TestCase):
    def test_refresh_replaces_existing_cache_key(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        responses = iter([{'DOI': '10.1234/test'}, {'DOI': '10.1234/test', 'volume': '2'}])

        def fetch(request, timeout):
            return Response(json.dumps({'message': next(responses)}).encode())

        args = db, 'doi:10.1234/test', 'https://example.org/test', fetch
        self.assertNotIn('volume', cached_request(*args))
        self.assertEqual(cached_request(*args, refresh=True)['volume'], '2')
        self.assertEqual(cached_request(*args)['volume'], '2')
        self.assertEqual(db.execute('SELECT count(*) FROM crossref_cache').fetchone()[0], 1)

    def test_article_number_and_cache(self):
        text = 'A. Rao. 2024. Road safety, IEEE Access, vol. 16, Art. no. 1234. https://doi.org/10.1234/road.'
        parsed = parse_reference(text, [False]*len(text))
        calls = []
        def fetch(request, timeout):
            calls.append(request.full_url)
            return Response(json.dumps({'message': {
                'DOI': '10.1234/road', 'title': ['Road safety'],
                'published': {'date-parts': [[2024]]},
                'container-title': ['IEEE Access'],
                'article-number': '1234'
            }}).encode())
        db = sqlite3.connect(':memory:')
        try:
            result = verify(parsed, db, fetch)
            self.assertEqual(result['status'], 'verified')
            self.assertEqual(result['locator_type'], 'article_number')
            self.assertEqual(verify(parsed, db, fetch), result)
        finally:
            db.close()
        self.assertEqual(len(calls), 1)

    def test_network_and_metadata_mismatch(self):
        text = 'A. Rao. 2024. Road safety, IEEE Access, 16(2), 10-20.'
        parsed = parse_reference(text, [False]*len(text))
        db = sqlite3.connect(':memory:')
        try:
            unavailable = verify(parsed, db, lambda *args, **kwargs: (_ for _ in ()).throw(URLError('offline')))
            self.assertEqual(unavailable['status'], 'review')
            def fetch(request, timeout):
                return Response(json.dumps({'message': {'items': [{
                    'DOI': '10.1234/unrelated', 'title': ['Unrelated title'],
                    'published': {'date-parts': [[2020]]}
                }]}}).encode())
            self.assertEqual(verify(parsed, db, fetch)['status'], 'review')
        finally:
            db.close()

    def test_unparsed_title_never_sends_the_citation_or_verifies_by_year_alone(self):
        text = 'A. Rao. 2024. Road safety, Unknown Journal, 16, 10-20.'
        parsed = parse_reference(text, [False]*len(text))
        db = sqlite3.connect(':memory:')
        calls = []
        def fetch(request, timeout):
            calls.append(request.full_url)
            return Response(json.dumps({'message': {'items': [{
                'DOI': '10.1234/road', 'title': ['Road safety'],
                'published': {'date-parts': [[2024]]}
            }]}}).encode())
        try:
            result = verify(parsed, db, fetch)
            self.assertFalse(calls)
            self.assertEqual(result['status'], 'review')
            self.assertIsNone(result['doi'])
        finally:
            db.close()

    def test_batch_stats_distinguish_cache_hits_and_new_queries(self):
        text = 'A. Rao. 2024. Road safety, IEEE Access, vol. 16, Art. no. 1234. https://doi.org/10.1234/road.'
        parsed = parse_reference(text, [False]*len(text))
        db = sqlite3.connect(':memory:')
        calls = []
        stats = {'cache_hits': 0, 'new_queries': 0}
        def fetch(request, timeout):
            calls.append(request.full_url)
            return Response(json.dumps({'message': {
                'DOI': '10.1234/road', 'title': ['Road safety'],
                'published': {'date-parts': [[2024]]},
                'container-title': ['IEEE Access'], 'article-number': '1234'
            }}).encode())
        try:
            verify(parsed, db, fetch, stats=stats)
            verify(parsed, db, fetch, stats=stats)
            self.assertEqual(stats['new_queries'], 1)
            self.assertEqual(stats['cache_hits'], 1)
            self.assertEqual(len(calls), 1)
        finally:
            db.close()
