from dataclasses import dataclass
from sqlite3 import Connection, Row

from printing.storage import BusinessError, read_snapshot, require_id
from stencils.grid import Cell


@dataclass(frozen=True, slots=True)
class LiftReceipt:
    request_id: str
    proof_id: str
    run_id: str
    cell: Cell
    target_impression_id: str | None
    changed: bool

    def matches_request(self, proof_id: str, cell: Cell) -> bool:
        return self.proof_id == proof_id and self.cell == cell

    def public(self) -> dict:
        return {
            'request_id': self.request_id,
            'proof_id': self.proof_id,
            'run_id': self.run_id,
            'cell': list(self.cell),
            'target_impression_id': self.target_impression_id,
            'changed': self.changed,
        }


def ensure_receipt_schema(connection: Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS lift_receipts (
            ordinal INTEGER PRIMARY KEY,
            request_id TEXT NOT NULL UNIQUE,
            proof_id TEXT NOT NULL REFERENCES proofs(proof_id),
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            row_num INTEGER NOT NULL CHECK (row_num >= 0),
            col_num INTEGER NOT NULL CHECK (col_num >= 0),
            target_impression_id TEXT REFERENCES impressions(impression_id),
            changed INTEGER NOT NULL CHECK (changed IN (0, 1)),
            CHECK (changed = 0 OR target_impression_id IS NOT NULL)
        )
    ''')
    connection.execute('''
        CREATE INDEX IF NOT EXISTS lifts_by_run ON lift_receipts (run_id, ordinal)
    ''')


def _from_row(row: Row) -> LiftReceipt:
    return LiftReceipt(row['request_id'], row['proof_id'], row['run_id'],
                       (row['row_num'], row['col_num']), row['target_impression_id'],
                       bool(row['changed']))


def load_receipt(connection: Connection, request_id: str) -> LiftReceipt | None:
    row = connection.execute('SELECT * FROM lift_receipts WHERE request_id = ?',
                             (request_id,)).fetchone()
    return _from_row(row) if row is not None else None


def save_receipt(connection: Connection, receipt: LiftReceipt) -> None:
    connection.execute('''
        INSERT INTO lift_receipts
            (request_id, proof_id, run_id, row_num, col_num, target_impression_id, changed)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (receipt.request_id, receipt.proof_id, receipt.run_id, *receipt.cell,
          receipt.target_impression_id, int(receipt.changed)))


def get_lift(connection: Connection, request_id: str) -> dict:
    require_id(request_id, 'request_id')
    with read_snapshot(connection):
        receipt = load_receipt(connection, request_id)
        if receipt is None:
            raise BusinessError(404, 'lift_not_found', 'Unknown lift request')
        return receipt.public()


def list_run_receipts(connection: Connection, run_id: str) -> tuple[LiftReceipt, ...]:
    rows = connection.execute('SELECT * FROM lift_receipts WHERE run_id = ? ORDER BY ordinal',
                              (run_id,))
    return tuple(_from_row(row) for row in rows)
