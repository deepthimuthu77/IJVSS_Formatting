import unittest

from reflint.research.review_regression import compare


def result(title, held, operations=None):
    return {'fields': {'title': title, 'authors': ['Ray', 'Wu']},
            'glassbox': {'needs_review': held, 'operations': operations or []}}


class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.labels = {'a': {'fields': {'title': 'Road safety', 'authors': ['Ray', 'Wu']}},
                       'b': {'must_review': True}}
        self.before = {'a': result('Road safety', True), 'b': result('Other', True)}

    def test_correct_release_with_reordered_records(self):
        after = {'b': self.before['b'], 'a': result('Road SAFETY.', False)}
        report = compare(self.labels, self.before, after)
        self.assertTrue(report['passed'])
        self.assertEqual(report['released'], ['a'])
        self.assertEqual(report['field_matches'], 2)

    def test_held_regression_or_wrong_clear_fails_even_if_score_is_flat(self):
        self.labels['b']['fields'] = {'title': 'Fixed'}
        after = {'a': result('Changed', True), 'b': result('Fixed', False)}
        report = compare(self.labels, self.before, after)
        self.assertFalse(report['passed'])
        self.assertEqual(report['regressions'], {'a': ['title']})
        self.assertEqual(report['false_clears'], ['b'])
        after['a']['glassbox']['needs_review'] = False
        self.assertIn('a', compare(self.labels, self.before, after)['false_clears'])

    def test_unlabelled_release_and_new_automatic_edits_are_not_evidence(self):
        after = dict(self.before, a=result('Road safety', False))
        op = {'rule': 'FINAL_STOP', 'action': 'auto', 'change': {'replacement': '.'}}
        after['a']['glassbox']['operations'].append(op)
        report = compare({'b': self.labels['b']}, self.before, after)
        self.assertEqual(report['unlabelled_releases'], ['a'])
        self.assertEqual(report['changed_auto_edits'], ['a'])
        self.assertFalse(report['passed'])

    def test_missing_records_and_empty_evidence_fail(self):
        for labels, after in [({}, self.before), (self.labels, {'a': self.before['a']}),
                              ({'missing': {'must_review': True}}, self.before)]:
            with self.assertRaises(ValueError):
                compare(labels, self.before, after)
