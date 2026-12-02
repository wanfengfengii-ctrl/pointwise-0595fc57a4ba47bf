from tests.test_trial import TrialCase


class TestCloseout(TrialCase):
    def test_close_and_read(self):
        bottom = self.print_ink('red', self.strip)
        top = self.print_ink('blue')
        target = self.proof()
        changed = self.lift('top-out', target)
        unchanged = self.lift('top-again', target)
        final = self.proof()
        record = self.closeout(final)
        self.assertEqual(record['run_id'], self.run_id)
        self.assertEqual(record['proof_id'], final['proof_id'])
        self.assertEqual(record['colors'], [['red', 'red']])
        self.assertEqual(record['impressions'], [bottom, top])
        self.assertEqual(record['lifts'], [changed, unchanged])
        self.assertEqual(record['removed_cells'], [{'impression_id': top['impression_id'], 'cell': [0, 0]}])
        self.reopen()
        self.assertEqual(self.request('GET', f"/closeouts/{record['closeout_id']}"), record)
        self.assertEqual(self.print_ink('blue', status=409)['error'], 'run_closed')

    def test_hidden_impression_facts(self):
        bottom = self.print_ink('red')
        top = self.print_ink('blue')
        record = self.closeout(self.proof())
        self.assertEqual(record['colors'], [['blue', None]])
        self.assertEqual(record['impressions'], [bottom, top])
        self.assertEqual(record['lifts'], [])
        self.reopen()
        again = self.request('GET', f"/closeouts/{record['closeout_id']}")
        self.assertEqual(again['impressions'], [bottom, top])

    def test_closed_writes(self):
        self.print_ink('red', self.strip)
        final = self.proof()
        self.closeout(final)
        self.assertEqual(self.print_ink('blue', status=409)['error'], 'run_closed')
        self.assertEqual(self.proof(status=409)['error'], 'run_closed')
        self.assertEqual(self.lift('closed-new', final, status=409)['error'], 'run_closed')
        self.assertEqual(self.count('impressions'), 1)
        self.assertEqual(self.count('proofs'), 1)
        self.assertEqual(self.count('lift_receipts'), 0)
        self.assertEqual(self.colors(), [['red', 'red']])

    def test_closed_replay(self):
        self.print_ink('red')
        proof = self.proof()
        receipt = self.lift('before-close', proof)
        final = self.proof()
        record = self.closeout(final)
        self.reopen()
        self.assertEqual(self.lift('before-close', proof), receipt)
        self.assertEqual(self.closeout(final), record)
        self.assertEqual(self.closeout(proof, status=409)['error'], 'run_closed')
        self.assertEqual(self.lift('before-close', final, status=409)['error'], 'request_conflict')
        self.assertEqual((self.count('closeouts'), self.count('lift_receipts')), (1, 1))

    def test_closeout_readback(self):
        self.assertEqual(self.request('GET', '/closeouts/missing', status=404)['error'], 'closeout_not_found')
        proof = self.proof()
        record = self.closeout(proof)
        self.reopen()
        self.assertEqual(self.request('GET', f"/closeouts/{record['closeout_id']}"), {
            'closeout_id': record['closeout_id'], 'run_id': self.run_id,
            'proof_id': proof['proof_id'], 'colors': [[None, None]],
            'impressions': [], 'lifts': [], 'removed_cells': [],
        })

    def test_reject_stale_proof(self):
        self.print_ink('red')
        stale = self.proof()
        self.print_ink('blue')
        self.assertEqual(self.closeout(stale, status=409)['error'], 'stale_proof')
        self.assertEqual(self.count('closeouts'), 0)
        self.assertEqual(self.proof()['colors'], [['blue', None]])

    def test_same_ink_reprint(self):
        self.print_ink('red')
        old = self.proof()
        self.print_ink('red')
        self.assertEqual(old['colors'], self.colors())
        self.assertEqual(self.closeout(old, status=409)['error'], 'stale_proof')
        self.assertEqual(self.count('closeouts'), 0)
        new = self.proof()
        self.assertEqual(self.closeout(new)['proof_id'], new['proof_id'])

    def test_foreign_proof(self):
        self.add_run('foreign-run')
        foreign = self.proof(run='foreign-run')
        self.assertEqual(self.colors(), foreign['colors'])
        self.assertEqual(self.closeout(foreign, status=409)['error'], 'foreign_proof')
        self.assertEqual(self.count('closeouts'), 0)
        self.assertEqual(self.closeout(self.proof())['run_id'], self.run_id)

    def test_restored_composite(self):
        first = self.print_ink('red')
        old = self.proof()
        cover = self.print_ink('red')
        self.assertEqual(self.closeout(old, status=409)['error'], 'stale_proof')
        self.lift('restore', self.proof())
        record = self.closeout(old)
        self.assertEqual(record['colors'], old['colors'])
        self.assertEqual(record['impressions'], [first, cover])
        self.assertEqual(record['removed_cells'], [{'impression_id': cover['impression_id'], 'cell': [0, 0]}])
