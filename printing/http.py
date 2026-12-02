import argparse
import json
import logging
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from closeout.freeze import close_run
from closeout.readback import get_closeout
from lifts.execute import lift_cell
from lifts.paired import combined_lift
from lifts.receipts import get_lift
from printing.bootstrap import initialize_database
from printing.impression import print_layer
from printing.storage import BusinessError, StorageInvariantError, open_database
from printing.views import current_print
from proofs.history import get_proof
from proofs.issue import issue_proof
from stencils.edition import publish_stencil
from transfers.execute import transfer_portion
from transfers.pairs import register_pair
from transfers.receipts import get_transfer


_MAX_BODY = 1024 * 1024
_LOG = logging.getLogger(__name__)


def _read_lift(connection: sqlite3.Connection, request_id: str) -> dict:
    from lifts.paired import load_paired_lift
    paired = load_paired_lift(connection, request_id)
    if paired is not None:
        return paired.public()
    return get_lift(connection, request_id)


def _lift_dispatch(connection: sqlite3.Connection, body: dict) -> dict:
    from lifts.paired import load_paired_lift
    from lifts.receipts import load_receipt
    from proofs.paired import is_paired_proof
    if set(body.keys()) == {'request_id', 'selections'}:
        if load_receipt(connection, body['request_id']) is not None:
            raise BusinessError(409, 'request_conflict',
                                'Request id already holds a single-proof lift receipt')
        return combined_lift(connection, body['request_id'], body['selections'])
    if set(body.keys()) == {'request_id', 'proof_id', 'cell'}:
        if load_paired_lift(connection, body['request_id']) is not None:
            raise BusinessError(409, 'request_conflict',
                                'Request id already holds a paired lift receipt')
        if is_paired_proof(connection, body['proof_id']):
            if load_receipt(connection, body['request_id']) is not None:
                raise BusinessError(409, 'request_conflict',
                                    'Request id already holds a single-proof lift receipt')
            selections = [{'proof_id': body['proof_id'], 'cell': body['cell']}]
            return combined_lift(connection, body['request_id'], selections)
        return lift_cell(connection, **body)
    raise BusinessError(400, 'bad_request',
                        'Expected either request_id/proof_id/cell or request_id/selections')


def _reject_constant(token: str):
    raise ValueError(f'Invalid JSON constant: {token}')


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate JSON object field')
    return result


class TrialRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        _LOG.debug(format, *args)

    def _send_json(self, status: int, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=True).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self, *fields: str) -> dict:
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError as error:
            raise BusinessError(400, 'bad_request', 'Invalid Content-Length') from error
        if length > _MAX_BODY:
            raise BusinessError(413, 'body_too_large', 'JSON body exceeds 1 MiB')
        if length <= 0:
            raise BusinessError(400, 'bad_request', 'A JSON object body is required')
        try:
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError('Incomplete body')
            body = json.loads(raw.decode('utf-8'), parse_constant=_reject_constant,
                              object_pairs_hook=_unique_object)
        except (ValueError, RecursionError) as error:
            raise BusinessError(400, 'bad_request', 'Invalid JSON body') from error
        if not isinstance(body, dict) or body.keys() != set(fields):
            names = ', '.join(fields) or 'no fields'
            raise BusinessError(400, 'bad_request', f'Expected a JSON object with {names}')
        return body

    def _get(self, connection: sqlite3.Connection, path: list[str]) -> tuple[int, dict]:
        match path:
            case ['runs', run_id, 'current']:
                return 200, current_print(connection, run_id)
            case ['proofs', proof_id]:
                return 200, get_proof(connection, proof_id)
            case ['lifts', request_id]:
                return 200, _read_lift(connection, request_id)
            case ['transfers', request_id]:
                return 200, get_transfer(connection, request_id)
            case ['closeouts', closeout_id]:
                return 200, get_closeout(connection, closeout_id)
        raise BusinessError(404, 'route_not_found', 'Unknown API path')

    def _post(self, connection: sqlite3.Connection, path: list[str]) -> tuple[int, dict]:
        match path:
            case ['stencils']:
                body = self._body('rows', 'cols', 'mask', 'palette')
                return 201, publish_stencil(connection, **body)
            case ['runs', run_id, 'impressions']:
                body = self._body('stencil_id', 'ink')
                return 201, print_layer(connection, run_id, **body)
            case ['runs', run_id, 'proofs']:
                self._body()
                return 201, issue_proof(connection, run_id)
            case ['transfer-pairs']:
                body = self._body('donor_run_id', 'receiver_run_id')
                return 201, register_pair(connection, **body)
            case ['transfers']:
                body = self._body('request_id', 'pair_id', 'from_cell', 'to_cell')
                return 200, transfer_portion(connection, **body)
            case ['lifts']:
                return 200, _lift_dispatch(connection, self._body_any())
            case ['runs', run_id, 'closeout']:
                body = self._body('proof_id')
                return 200, close_run(connection, run_id, **body)
        raise BusinessError(404, 'route_not_found', 'Unknown API path')

    def _body_any(self) -> dict:
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError as error:
            raise BusinessError(400, 'bad_request', 'Invalid Content-Length') from error
        if length > _MAX_BODY:
            raise BusinessError(413, 'body_too_large', 'JSON body exceeds 1 MiB')
        if length <= 0:
            raise BusinessError(400, 'bad_request', 'A JSON object body is required')
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise BusinessError(400, 'bad_request', 'Incomplete body')
        try:
            body = json.loads(raw.decode('utf-8'), parse_constant=_reject_constant,
                              object_pairs_hook=_unique_object)
        except (ValueError, RecursionError) as error:
            raise BusinessError(400, 'bad_request', 'Invalid JSON body') from error
        if not isinstance(body, dict):
            raise BusinessError(400, 'bad_request', 'Expected a JSON object')
        return body

    def _dispatch(self, route) -> None:
        try:
            path = [unquote(part) for part in urlsplit(self.path).path.strip('/').split('/')]
            with closing(open_database(self.server.database)) as connection:
                status, result = route(connection, path)
        except BusinessError as error:
            status, result = error.status, {'error': error.code, 'message': str(error)}
        except (sqlite3.Error, StorageInvariantError):
            _LOG.debug('Database operation failed', exc_info=True)
            status, result = 500, {'error': 'storage_error', 'message': 'Database operation failed'}
        except (ValueError, OverflowError) as error:
            status, result = 422, {'error': 'invalid_input', 'message': str(error)}
        self._send_json(status, result)

    def do_GET(self) -> None:
        self._dispatch(self._get)

    def do_POST(self) -> None:
        self._dispatch(self._post)


class _TrialServer(ThreadingHTTPServer):
    def __init__(self, database: str | Path, port: int):
        self.database = database
        super().__init__(('127.0.0.1', port), TrialRequestHandler)


def serve(database: str | Path, port: int = 8080) -> ThreadingHTTPServer:
    initialize_database(database)
    return _TrialServer(database, port)


def main() -> None:
    parser = argparse.ArgumentParser(description='Serve the workshop print-run API')
    parser.add_argument('database', type=Path)
    parser.add_argument('--port', type=int, default=8080)
    args = parser.parse_args()
    with serve(args.database, args.port) as server:
        host, port = server.server_address
        print(f'Listening on http://{host}:{port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
