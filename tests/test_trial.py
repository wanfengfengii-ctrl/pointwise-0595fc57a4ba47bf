import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from printing.bootstrap import load_demo
from printing.http import serve
from printing.run import create_run
from printing.storage import open_database, write_transaction


class TrialCase(unittest.TestCase):
    run_id = 'demo-run'
    point = 'demo-point'
    strip = 'demo-strip'

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / 'workshop.sqlite'
        self.server = None
        self.addCleanup(self.stop)
        load_demo(self.db)
        self.start()

    def start(self):
        self.server = serve(self.db, 0)
        self.worker = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.01})
        self.worker.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.worker.join()
            self.server.server_close()
            self.server = None

    def reopen(self):
        self.stop()
        self.start()

    def add_run(self, run_id):
        with closing(open_database(self.db)) as connection, write_transaction(connection):
            create_run(connection, run_id, 1, 2)

    def count(self, table):
        with closing(sqlite3.connect(self.db)) as connection:
            return connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]

    def request(self, method, path, body=None, status=200):
        headers = {'Content-Type': 'application/json'} if body is not None else {}
        data = json.dumps(body).encode('utf-8') if body is not None else None
        request = Request(self.url + path, data=data, headers=headers, method=method)
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            output = json.load(response)
            self.assertEqual(response.status, status, output)
            return output

    def publish(self, mask, palette=None, rows=1, cols=2, status=201):
        if palette is None:
            palette = ['red', 'blue']
        return self.request('POST', '/stencils', {
            'rows': rows, 'cols': cols, 'mask': mask, 'palette': palette,
        }, status)

    def print_ink(self, ink, stencil=None, status=201, run=None):
        return self.request('POST', f'/runs/{run or self.run_id}/impressions', {
            'ink': ink, 'stencil_id': self.point if stencil is None else stencil,
        }, status)

    def colors(self, run=None):
        return self.request('GET', f'/runs/{run or self.run_id}/current')['colors']

    def proof(self, run=None, status=201):
        return self.request('POST', f'/runs/{run or self.run_id}/proofs', {}, status)

    def lift(self, request_id, proof, cell=(0, 0), status=200):
        return self.request('POST', '/lifts', {
            'request_id': request_id, 'proof_id': proof['proof_id'], 'cell': cell,
        }, status)

    def closeout(self, proof, status=200):
        return self.request('POST', f'/runs/{self.run_id}/closeout', {
            'proof_id': proof['proof_id'],
        }, status)


class TestTrial(TrialCase):
    def test_print_two_layers(self):
        bottom = self.print_ink('red', self.strip)
        top = self.print_ink('blue')
        self.assertNotEqual(bottom['impression_id'], top['impression_id'])
        self.assertEqual((bottom['sequence'], top['sequence']), (1, 2))
        self.assertEqual(self.colors(), [['blue', 'red']])

    def test_same_ink_two_impressions(self):
        first = self.print_ink('red')
        second = self.print_ink('red')
        self.assertNotEqual(first['impression_id'], second['impression_id'])
        self.assertEqual((first['sequence'], second['sequence']), (1, 2))
        self.assertEqual(self.count('impressions'), 2)
        self.assertEqual(self.colors(), [['red', None]])

    def test_blank_cell(self):
        self.assertEqual(self.colors(), [[None, None]])
        self.print_ink('blue')
        self.assertEqual(self.colors(), [['blue', None]])

    def test_unknown_run(self):
        result = self.request('GET', '/runs/missing/current', status=404)
        self.assertEqual(result['error'], 'run_not_found')
        self.assertEqual(self.print_ink('red', status=404, run='missing')['error'], 'run_not_found')
        self.assertEqual(self.proof(run='missing', status=404)['error'], 'run_not_found')
        self.assertEqual((self.count('impressions'), self.count('proofs')), (0, 0))

    def test_reject_outside_mask(self):
        initial = self.count('stencils')
        result = self.publish([[0, 0], [0, 2]], status=422)
        self.assertEqual(result['error'], 'invalid_input')
        self.assertEqual(self.count('stencils'), initial)
        self.assertEqual(self.count('impressions'), 0)
        self.assertEqual(self.colors(), [[None, None]])

    def test_edge_cells(self):
        stencil = self.publish([[0, 1], [0, 1]])
        self.assertEqual(stencil['mask'], [[0, 1]])
        self.print_ink('blue', stencil['stencil_id'])
        self.assertEqual(self.colors(), [[None, 'blue']])
        for invalid in ([0, 2], [1, 0], [0, -1], [-1, 0], [False, 0], [0, 1.0]):
            with self.subTest(invalid=invalid):
                self.publish([invalid], status=422)
        self.assertEqual(self.colors(), [[None, 'blue']])

    def test_invalid_palette(self):
        initial = self.count('stencils')
        for palette in ([], [''], ['  '], ['red', 9], 'red'):
            with self.subTest(palette=palette):
                self.publish([[0, 0]], palette, status=422)
        self.assertEqual(self.count('stencils'), initial)

    def test_incompatible_grid(self):
        stencil = self.publish([[0, 0]], rows=2, cols=1)
        self.print_ink('red')
        self.print_ink('blue', stencil['stencil_id'], status=422)
        self.assertEqual(self.count('impressions'), 1)
        self.assertEqual(self.colors(), [['red', None]])

    def test_invalid_ink(self):
        self.print_ink('red')
        for ink in ('RED', 'green', True):
            with self.subTest(ink=ink):
                self.print_ink(ink, status=422)
        self.assertEqual(self.count('impressions'), 1)
        self.assertEqual(self.colors(), [['red', None]])

    def test_concurrent_impressions_have_distinct_order(self):
        with ThreadPoolExecutor(max_workers=2) as workers:
            impressions = list(workers.map(self.print_ink, ['red', 'blue']))
        by_order = sorted(impressions, key=lambda impression: impression['sequence'])
        self.assertEqual([item['sequence'] for item in by_order], [1, 2])
        self.assertNotEqual(by_order[0]['impression_id'], by_order[1]['impression_id'])
        self.assertEqual(self.colors(), [[by_order[-1]['ink'], None]])
