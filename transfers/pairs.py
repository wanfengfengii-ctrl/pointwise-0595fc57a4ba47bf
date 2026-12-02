from dataclasses import dataclass
from sqlite3 import Connection, Row

from printing.run import load_run
from printing.storage import BusinessError, new_id, require_id
from stencils.grid import Grid


@dataclass(frozen=True, slots=True)
class TransferPair:
    pair_id: str
    donor_run_id: str
    receiver_run_id: str
    grid: Grid


def ensure_pair_schema(connection: Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS transfer_pairs (
            pair_id TEXT PRIMARY KEY,
            donor_run_id TEXT NOT NULL UNIQUE,
            receiver_run_id TEXT NOT NULL UNIQUE
        )
    ''')


def _from_row(connection: Connection, row: Row) -> TransferPair:
    donor = load_run(connection, row['donor_run_id'])
    return TransferPair(row['pair_id'], row['donor_run_id'], row['receiver_run_id'], donor.grid)


def load_pair(connection: Connection, pair_id: str) -> TransferPair:
    require_id(pair_id, 'pair_id')
    row = connection.execute('SELECT * FROM transfer_pairs WHERE pair_id = ?',
                             (pair_id,)).fetchone()
    if row is None:
        raise BusinessError(404, 'pair_not_found', 'Unknown transfer pair')
    return _from_row(connection, row)


def pair_for_run(connection: Connection, run_id: str) -> TransferPair | None:
    row = connection.execute(
        'SELECT * FROM transfer_pairs WHERE donor_run_id = ? OR receiver_run_id = ?',
        (run_id, run_id)).fetchone()
    if row is None:
        return None
    return _from_row(connection, row)


def register_pair(connection: Connection, donor_run_id: str, receiver_run_id: str) -> dict:
    require_id(donor_run_id, 'donor_run_id')
    require_id(receiver_run_id, 'receiver_run_id')
    if donor_run_id == receiver_run_id:
        raise BusinessError(409, 'pair_not_allowed', 'A transfer pair needs two distinct runs')
    donor = load_run(connection, donor_run_id)
    receiver = load_run(connection, receiver_run_id)
    if donor.grid != receiver.grid:
        raise BusinessError(409, 'pair_not_allowed', 'Paired runs must share one grid size')
    if donor.closed or receiver.closed:
        raise BusinessError(409, 'run_closed', 'Paired runs must both be open')
    for run_id in (donor_run_id, receiver_run_id):
        if connection.execute('SELECT 1 FROM impressions WHERE run_id = ? LIMIT 1',
                              (run_id,)).fetchone() is not None:
            raise BusinessError(409, 'pair_not_allowed', 'Paired runs must have no impressions')
        if connection.execute('SELECT 1 FROM proofs WHERE run_id = ? LIMIT 1',
                              (run_id,)).fetchone() is not None:
            raise BusinessError(409, 'pair_not_allowed', 'Paired runs must have no proofs')
        if pair_for_run(connection, run_id) is not None:
            raise BusinessError(409, 'pair_not_allowed', 'Run already belongs to a transfer pair')
    pair_id = new_id('pair')
    connection.execute('''
        INSERT INTO transfer_pairs (pair_id, donor_run_id, receiver_run_id) VALUES (?, ?, ?)
    ''', (pair_id, donor_run_id, receiver_run_id))
    return {'pair_id': pair_id}
