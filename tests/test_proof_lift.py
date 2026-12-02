from concurrent.futures import ThreadPoolExecutor

from tests.test_trial import TrialCase


class TestProofLift(TrialCase):
    def test_frozen_proof(self):
        self.print_ink('red')
        proof = self.proof()
        self.print_ink('blue', self.strip)
        self.assertEqual(self.colors(), [['blue', 'blue']])
        self.reopen()
        self.assertEqual(self.request('GET', f"/proofs/{proof['proof_id']}"), proof)
        self.assertEqual(proof['colors'], [['red', None]])

    def test_unknown_proof(self):
        self.assertEqual(self.request('GET', '/proofs/missing', status=404)['error'], 'proof_not_found')
        self.assertEqual(self.lift('missing-proof', {'proof_id': 'missing'},
                                   status=404)['error'], 'proof_not_found')
        self.assertEqual(self.count('lift_receipts'), 0)

    def test_lift_hidden_cell(self):
        self.print_ink('blue')
        middle = self.print_ink('red', self.strip)
        old = self.proof()
        top = self.print_ink('blue')
        newer = self.proof()
        receipt = self.lift('middle-left', old)
        self.assertEqual(receipt['target_impression_id'], middle['impression_id'])
        self.assertTrue(receipt['changed'])
        self.assertEqual(self.colors(), [['blue', 'red']])
        receipt = self.lift('top-left', newer)
        self.assertEqual(receipt['target_impression_id'], top['impression_id'])
        self.assertTrue(receipt['changed'])
        self.assertEqual(self.colors(), [['blue', 'red']])
        self.assertEqual(self.request('GET', f"/proofs/{old['proof_id']}"), old)
        close = self.closeout(self.proof())
        self.assertEqual(close['removed_cells'], [
            {'impression_id': item['impression_id'], 'cell': [0, 0]} for item in (middle, top)
        ])

    def test_same_ink_source(self):
        self.add_run('reversed-run')
        bottom = self.print_ink('red')
        middle = self.print_ink('red', self.strip)
        old = self.proof()
        self.print_ink('red', self.strip, run='reversed-run')
        reverse_top = self.print_ink('red', run='reversed-run')
        reverse = self.proof(run='reversed-run')
        self.assertEqual(old['colors'], [['red', 'red']])
        self.assertEqual(reverse['colors'], old['colors'])
        cover = self.print_ink('red')
        cover_proof = self.proof()
        self.print_ink('red', run='reversed-run')
        self.assertEqual(self.lift('old-middle', old)['target_impression_id'], middle['impression_id'])
        self.assertEqual(self.lift('reverse-top', reverse)['target_impression_id'],
                         reverse_top['impression_id'])
        self.assertEqual(self.lift('new-cover', cover_proof)['target_impression_id'],
                         cover['impression_id'])
        self.assertEqual(self.colors(), [['red', 'red']])
        restored = self.proof()
        self.assertEqual(self.lift('restored-bottom', restored)['target_impression_id'],
                         bottom['impression_id'])
        self.assertEqual(self.colors(), [[None, 'red']])

    def test_post_lift_source(self):
        bottom = self.print_ink('red')
        self.print_ink('red')
        self.assertTrue(self.lift('earlier-top', self.proof())['changed'])
        after_lift = self.proof()
        self.print_ink('blue')
        self.reopen()
        receipt = self.lift('covered-bottom', after_lift)
        self.assertEqual(receipt['target_impression_id'], bottom['impression_id'])
        self.assertTrue(receipt['changed'])
        self.assertEqual(self.colors(), [['blue', None]])
        self.lift('later-cover', self.proof())
        self.assertEqual(self.colors(), [[None, None]])

    def test_out_of_bounds(self):
        self.print_ink('red', self.strip)
        proof = self.proof()
        for cell in ((0, 2), (-1, 0), (1, 0)):
            with self.subTest(cell=cell):
                result = self.lift('outside', proof, cell, status=422)
                self.assertEqual(result['error'], 'cell_out_of_bounds')
        self.assertEqual(self.count('lift_receipts'), 0)
        self.assertEqual(self.count('removed_cells'), 0)
        self.assertEqual(self.colors(), [['red', 'red']])
        self.assertTrue(self.lift('outside', proof, (0, 1))['changed'])

    def test_already_removed(self):
        middle = self.print_ink('red', self.strip)
        proof = self.proof()
        self.print_ink('blue')
        first = self.lift('remove-middle', proof)
        repeat = self.lift('remove-middle-again', proof)
        self.assertTrue(first['changed'])
        self.assertFalse(repeat['changed'])
        self.assertEqual(repeat['target_impression_id'], middle['impression_id'])
        self.assertEqual(self.colors(), [['blue', 'red']])
        self.assertEqual((self.count('lift_receipts'), self.count('removed_cells')), (2, 1))

    def test_empty_proof_cell(self):
        self.print_ink('red')
        proof = self.proof()
        self.print_ink('blue', self.strip)
        result = self.lift('old-blank', proof, (0, 1))
        self.assertIsNone(result['target_impression_id'])
        self.assertFalse(result['changed'])
        self.assertEqual(self.request('GET', '/lifts/old-blank'), result)
        self.assertEqual(self.request('GET', f"/proofs/{proof['proof_id']}")['colors'], [['red', None]])
        self.assertEqual(self.colors(), [['blue', 'blue']])
        self.assertEqual(self.count('removed_cells'), 0)

    def test_reopen_and_replay(self):
        self.print_ink('red', self.strip)
        proof = self.proof()
        first = self.lift('reload', proof)
        self.reopen()
        self.assertEqual(self.lift('reload', proof), first)
        self.assertEqual(self.lift('reload', proof, (0, 1), status=409)['error'], 'request_conflict')
        self.assertEqual(self.request('GET', '/lifts/reload'), first)
        self.assertEqual((self.count('lift_receipts'), self.count('removed_cells')), (1, 1))
        self.assertEqual(self.colors(), [[None, 'red']])

    def test_changed_proof(self):
        self.print_ink('red')
        proof = self.proof()
        other = self.proof()
        original = self.lift('stable', proof)
        self.assertEqual(self.lift('stable', other, status=409)['error'], 'request_conflict')
        self.assertEqual(self.request('GET', '/lifts/stable'), original)
        self.assertEqual(self.colors(), [[None, None]])

    def test_unknown_receipt(self):
        result = self.request('GET', '/lifts/never-sent', status=404)
        self.assertEqual(result['error'], 'lift_not_found')

    def test_concurrent_replay_commits_once(self):
        self.print_ink('red')
        proof = self.proof()
        with ThreadPoolExecutor(max_workers=2) as workers:
            futures = [workers.submit(self.lift, 'same-request', proof) for _ in range(2)]
            first, second = (future.result() for future in futures)
        self.assertTrue(first['changed'])
        self.assertEqual(first, second)
        self.assertEqual((self.count('lift_receipts'), self.count('removed_cells')), (1, 1))
