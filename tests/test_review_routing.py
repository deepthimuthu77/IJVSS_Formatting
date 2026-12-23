import unittest

from reflint.pipeline import review
from reflint.verification.routing import route_review


class ReviewRoutingTests(unittest.TestCase):
    def route(self, *tasks, ops=(), **extra):
        box = dict(needs_review=True, verification=list(tasks), operations=list(ops))
        route_review(dict(glassbox=box, **extra))
        self.assertTrue(box['needs_review'])
        return box

    def test_unavailable_is_pending_until_verified(self):
        box = self.route('DOI metadata unavailable', 'Unconfirmed author boundary')
        self.assertEqual(box['review_route'], 'verify-only')
        self.assertEqual(box['verification_uncertainty'], box['verification'])
        self.assertFalse(box['editorial_reasons'])

    def test_conflicts_and_unknown_holds_take_priority(self):
        for reason in ('Check pages', 'Check author list', 'Unfamiliar problem'):
            box = self.route(reason, 'Check publication type or locator')
            self.assertEqual(box['review_route'], 'editorial')
            self.assertEqual(box['editorial_reasons'], [reason])
            self.assertEqual(box['verification_uncertainty'], ['Check publication type or locator'])

    def test_approval_and_generic_hold_differ(self):
        for action in ('review', 'approve'):
            op = dict(action=action, reason='Review a separator')
            self.assertEqual(self.route('Check title', ops=[op])['review_route'], 'editorial')
        hold = dict(action='review', reason='Check source', evidence_only=True)
        self.assertEqual(self.route(ops=[hold])['review_route'], 'verify-only')

    def test_route_does_not_change_permissions(self):
        rows = review(['Rao (2020) Vehicle motion.', 'Invalid\x00text.'], 'local', None)
        for row in rows:
            self.assertEqual(row['glassbox']['review_route'], 'editorial')
            self.assertTrue(row['plan']['requires_review'])
        self.assertFalse(rows[1]['plan']['changes'])
        box = dict(needs_review=False, verification=[], operations=[dict(action='preview')])
        route_review(dict(glassbox=box))
        self.assertIsNone(box['review_route'])
