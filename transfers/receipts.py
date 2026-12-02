from dataclasses import dataclass
from sqlite3 import Connection, Row

from printing.storage import BusinessError, read_snapshot, require_id
from stencils.grid import Cell


@dataclass(frozen=True, slots=True)
class TransferReceipt:
    request_id: str
    pair_id: str
    from_cell: Cell
    to_cell: Cell
    impression_id: str
    origin_cell: Cell

    def matches_request(self, pair_id: str, from_cell: Cell, to_cell: Cell) -> bool:
        return (self.pair_id == pair_id and self.from_cell == from_cell
                and self.to_cell == to_cell)

    def public(self) -> dict:
        return {
            'request_id': self.request_id,
            'pair_id': self.pair_id,
            'from_cell': [self.from_cell[0], self.from_cell[1]],
            'to_cell': [self.to_cell[0], self.to_cell[1]],
            'impression_id': self.impression_id,
            'origin_cell': [self.origin_cell[0], self.origin_cell[1]],
        }


def ensure_transfer_schema(connection: Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS transfer_receipts (
            ordinal INTEGER PRIMARY KEY,
            request_id TEXT NOT NULL UNIQUE,
            pair_id TEXT NOT NULL REFERENCES transfer_pairs(pair_id),
            from_row INTEGER NOT NULL CHECK (from_row >= 0),
            from_col INTEGER NOT NULL CHECK (from_col >= 0),
            to_row INTEGER NOT NULL CHECK (to_row >= 0),
            to_col INTEGER NOT NULL CHECK (to_col >= 0),
            impression_id TEXT NOT NULL REFERENCES impressions(impression_id),
            origin_row INTEGER NOT NULL CHECK (origin_row >= 0),
            origin_col INTEGER NOT NULL CHECK (origin_col >= 0)
        )
    ''')


def _from_row(row: Row) -> TransferReceipt:
    return TransferReceipt(
        row['request_id'], row['pair_id'],
        (row['from_row'], row['from_col']), (row['to_row'], row['to_col']),
        row['impression_id'], (row['origin_row'], row['origin_col']))


def load_transfer(connection: Connection, request_id: str) -> TransferReceipt | None:
    row = connection.execute('SELECT * FROM transfer_receipts WHERE request_id = ?',
                             (request_id,)).fetchone()
    return _from_row(row) if row is not None else None


def save_transfer(connection: Connection, receipt: TransferReceipt) -> None:
    connection.execute('''
        INSERT INTO transfer_receipts
            (request_id, pair_id, from_row, from_col, to_row, to_col,
             impression_id, origin_row, origin_col)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (receipt.request_id, receipt.pair_id, receipt.from_cell[0], receipt.from_cell[1],
          receipt.to_cell[0], receipt.to_cell[1], receipt.impression_id,
          receipt.origin_cell[0], receipt.origin_cell[1]))


def get_transfer(connection: Connection, request_id: str) -> dict:
    require_id(request_id, 'request_id')
    with read_snapshot(connection):
        receipt = load_transfer(connection, request_id)
        if receipt is None:
            raise BusinessError(404, 'transfer_not_found', 'Unknown transfer request')
        return receipt.public()


def list_pair_transfers(connection: Connection, pair_id: str) -> tuple[TransferReceipt, ...]:
    rows = connection.execute(
        'SELECT * FROM transfer_receipts WHERE pair_id = ? ORDER BY ordinal', (pair_id,))
    return tuple(_from_row(row) for row in rows)
