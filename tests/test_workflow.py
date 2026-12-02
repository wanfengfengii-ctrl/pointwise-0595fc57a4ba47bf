import json
import unittest
from pathlib import Path

from printing.bootstrap import load_demo
from tests.test_trial import TrialCase


_REQUESTS = Path(__file__).resolve().parents[1] / 'fixtures' / 'workday.json'


def _resolve(value, results):
    if isinstance(value, str) and value.startswith('$'):
        name, field = value[1:].split('.', 1)
        return results[name][field]
    if isinstance(value, list):
        return [_resolve(item, results) for item in value]
    if isinstance(value, dict):
        return {key: _resolve(item, results) for key, item in value.items()}
    return value


class TestWorkflow(TrialCase):
    def test_full_day(self):
        steps = json.loads(_REQUESTS.read_text(encoding='utf-8'))
        results = {}
        for step in steps:
            with self.subTest(step=step['name']):
                if step.get('reopen'):
                    self.stop()
                    self.assertTrue(load_demo(self.db)['closed'])
                    self.start()
                path = step['path'].format_map(results)
                body = _resolve(step.get('body'), results)
                results[step['name']] = self.request(step['method'], path, body, step['status'])
        self.assertEqual(results['blank']['colors'], [[None, None]])
        a, b, c = (results[name] for name in ('a', 'b', 'c'))
        self.assertEqual([item['sequence'] for item in (a, b, c)], [1, 2, 3])
        self.assertEqual(len({item['impression_id'] for item in (a, b, c)}), 3)
        self.assertEqual(a['cells'], [[0, 0]])
        self.assertEqual(b['cells'], [[0, 0], [0, 1]])
        self.assertEqual(c['cells'], [[0, 0]])
        red = [['red', 'red']]
        for name in ('p', 'q', 'covered', 'revealed', 'final'):
            self.assertEqual(results[name]['colors'], red)
        expected = [[b['impression_id'], True], [b['impression_id'], False], [c['impression_id'], True]]
        lifts = [results[name] for name in ('first', 'again', 'cover_lift')]
        actual = [[receipt['target_impression_id'], receipt['changed']] for receipt in lifts]
        self.assertEqual(actual, expected)
        self.assertEqual(results['old_proof'], results['p'])
        self.assertEqual(results['old_lift'], results['first'])
        self.assertEqual(results['replay'], results['first'])
        self.assertEqual(results['new_lift']['error'], 'run_closed')
        close = results['old_close']
        self.assertEqual(close, results['close'])
        self.assertEqual(close['proof_id'], results['final']['proof_id'])
        self.assertEqual(close['impressions'], [a, b, c])
        self.assertEqual(close['lifts'], lifts)
        removed = [{'impression_id': item['impression_id'], 'cell': [0, 0]} for item in (b, c)]
        self.assertEqual(close['removed_cells'], removed)
        self.assertEqual(close['colors'], red)
        evidence = {
            'case_id': 'v4.same_ink_source',
            'input': {'impressions': [a, b, c], 'proofs': [results['p'], results['q']], 'cell': [0, 0]},
            'expected': expected,
            'actual': actual,
            'downstream_expected': {'colors': red, 'removed_cells': removed},
            'downstream_actual': {'colors': close['colors'], 'removed_cells': close['removed_cells']},
            'code_paths': ['printing/composite.py', 'proofs/issue.py', 'proofs/history.py',
                           'lifts/execute.py', 'lifts/effects.py', 'closeout/reconcile.py'],
            'oracle': 'At the left cell the original top at P is B and at Q is C. Removing B, B again, then C leaves A on the left and B on the right. Compare issued IDs and literal expected changes against HTTP receipts and the reopened closeout.',
        }
        print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    unittest.main()
