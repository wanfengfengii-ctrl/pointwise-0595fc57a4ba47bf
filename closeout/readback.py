import json
from dataclasses import dataclass
from sqlite3 import Connection, Row

from closeout.reconcile import RunFacts
from printing.storage import BusinessError, read_snapshot, require_id


@dataclass(frozen=True, slots=True)
class CloseoutRecord:
    closeout_id: str
    run_id: str
    proof_id: str
    document: str

    def public(self) -> dict:
        return {
            'closeout_id': self.closeout_id,
            'run_id': self.run_id,
            'proof_id': self.proof_id,
            **json.loads(self.document),
        }


def ensure_closeout_schema(connection: Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS closeouts (
            closeout_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL UNIQUE REFERENCES runs(run_id),
            proof_id TEXT NOT NULL REFERENCES proofs(proof_id),
            document TEXT NOT NULL
        )
    ''')


def store_closeout(connection: Connection, closeout_id: str, run_id: str, proof_id: str,
                   colors: list[list[str | None]], facts: RunFacts) -> CloseoutRecord:
    document = json.dumps({'colors': colors, **facts.public()})
    connection.execute('''
        INSERT INTO closeouts (closeout_id, run_id, proof_id, document) VALUES (?, ?, ?, ?)
    ''', (closeout_id, run_id, proof_id, document))
    return CloseoutRecord(closeout_id, run_id, proof_id, document)


def _from_row(row: Row) -> CloseoutRecord:
    return CloseoutRecord(row['closeout_id'], row['run_id'], row['proof_id'], row['document'])


def find_run_closeout(connection: Connection, run_id: str) -> CloseoutRecord | None:
    row = connection.execute('SELECT * FROM closeouts WHERE run_id = ?', (run_id,)).fetchone()
    return _from_row(row) if row is not None else None


def get_closeout(connection: Connection, closeout_id: str) -> dict:
    require_id(closeout_id, 'closeout_id')
    with read_snapshot(connection):
        row = connection.execute('SELECT * FROM closeouts WHERE closeout_id = ?',
                                 (closeout_id,)).fetchone()
        if row is None:
            raise BusinessError(404, 'closeout_not_found', 'Unknown closeout')
        return _from_row(row).public()
