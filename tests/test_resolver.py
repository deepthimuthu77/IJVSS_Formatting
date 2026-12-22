import sqlite3
import unittest
from reflint.parsing.reference_parser import parse_reference
from reflint.verification.resolver import Resolver


class ResolverTests(unittest.TestCase):
    def test_unresolved_has_explicit_low_confidence(self):
        text = 'A. Rao. 2024. Incomplete reference.'
        parsed = parse_reference(text, [False] * len(text))
        result = Resolver().resolve(parsed, sqlite3.connect(':memory:'))
        self.assertEqual(result.confidence, 'low')
        self.assertEqual(result.status, 'unresolved')
