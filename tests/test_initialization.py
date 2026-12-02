from contextlib import closing

from printing.bootstrap import initialize_database, load_demo
from printing.run import create_run
from printing.storage import BusinessError, open_database, write_transaction
from tests.test_trial import TrialCase


class TestInitialization(TrialCase):
    def test_seed_idempotent(self):
        custom = self.publish([[0, 1]], ['gold'])
        original = self.print_ink('gold', custom['stencil_id'])
        proof = self.proof()
        receipt = self.lift('saved-lift', proof, (0, 1))
        self.stop()
        seed = load_demo(self.db)
        self.assertEqual(seed, {
            'run_id': self.run_id, 'rows': 1, 'cols': 2, 'closed': False,
            'stencil_ids': [self.point, self.strip],
        })
        self.start()
        second = self.print_ink('gold', custom['stencil_id'])
        self.assertEqual(second['sequence'], 2)
        self.assertEqual(self.request('GET', '/lifts/saved-lift'), receipt)
        record = self.closeout(self.proof())
        self.assertEqual(record['impressions'], [original, second])
        self.assertEqual(record['colors'], [[None, 'gold']])

        self.stop()
        self.assertTrue(load_demo(self.db)['closed'])
        self.start()
        self.assertEqual(self.count('stencils'), 3)
        self.assertEqual(self.request('GET', f"/proofs/{proof['proof_id']}"), proof)
        self.assertEqual(self.request('GET', f"/closeouts/{record['closeout_id']}"), record)
        self.assertEqual(self.print_ink('gold', custom['stencil_id'], status=409)['error'], 'run_closed')

    def test_seed_conflict_preserves_existing_run(self):
        other_db = self.db.with_name('other.sqlite')
        initialize_database(other_db)
        with closing(open_database(other_db)) as connection, write_transaction(connection):
            create_run(connection, self.run_id, 2, 1)
        with self.assertRaises(BusinessError) as caught:
            load_demo(other_db)
        self.assertEqual(caught.exception.code, 'run_grid_conflict')
        with closing(open_database(other_db)) as connection:
            shape = connection.execute('SELECT rows, cols, closed FROM runs').fetchone()
            self.assertEqual(tuple(shape), (2, 1, 0))
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM stencils').fetchone()[0], 0)


class TestAtomicWrites(TrialCase):
    def test_receipt_write_error_rolls_back_effect(self):
        original = self.print_ink('red')
        proof = self.proof()
        with closing(open_database(self.db)) as connection:
            connection.execute('''
                CREATE TRIGGER block_test_receipt BEFORE INSERT ON lift_receipts
                BEGIN SELECT RAISE(ABORT, 'test receipt write failure'); END
            ''')
        self.assertEqual(self.lift('retry-lift', proof, status=500)['error'], 'storage_error')
        self.assertEqual(self.colors(), [['red', None]])
        self.assertEqual((self.count('removed_cells'), self.count('lift_receipts')), (0, 0))
        with closing(open_database(self.db)) as connection:
            connection.execute('DROP TRIGGER block_test_receipt')
        receipt = self.lift('retry-lift', proof)
        self.assertEqual(receipt['target_impression_id'], original['impression_id'])
        self.assertTrue(receipt['changed'])
        self.assertEqual(self.colors(), [[None, None]])

    def test_seal_write_error_rolls_back_closeout(self):
        self.print_ink('red')
        proof = self.proof()
        with closing(open_database(self.db)) as connection:
            connection.execute('''
                CREATE TRIGGER block_test_seal BEFORE UPDATE OF closed ON runs
                BEGIN SELECT RAISE(ABORT, 'test seal write failure'); END
            ''')
        self.assertEqual(self.closeout(proof, status=500)['error'], 'storage_error')
        self.assertEqual(self.count('closeouts'), 0)
        self.assertEqual(self.proof()['colors'], [['red', None]])
        with closing(open_database(self.db)) as connection:
            connection.execute('DROP TRIGGER block_test_seal')
        self.assertEqual(self.closeout(proof)['proof_id'], proof['proof_id'])
