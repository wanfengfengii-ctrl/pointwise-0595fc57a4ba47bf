import json
from sqlite3 import Connection

from printing.composite import CompositeCell
from printing.storage import BusinessError, read_snapshot, require_id
from proofs.snapshot import ProofSnapshot
from stencils.grid import Grid


def ensure_proof_schema(connection: Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS proofs (
            proof_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            rows INTEGER NOT NULL CHECK (rows > 0),
            cols INTEGER NOT NULL CHECK (cols > 0),
            cells TEXT NOT NULL
        )
    ''')


def save_proof(connection: Connection, proof: ProofSnapshot) -> None:
    cells = [[(cell.ink, cell.impression_id) for cell in row] for row in proof.cells]
    connection.execute('''
        INSERT INTO proofs (proof_id, run_id, rows, cols, cells) VALUES (?, ?, ?, ?, ?)
    ''', (proof.proof_id, proof.run_id, proof.grid.rows, proof.grid.cols, json.dumps(cells)))


def load_proof(connection: Connection, proof_id: str) -> ProofSnapshot:
    require_id(proof_id, 'proof_id')
    row = connection.execute('SELECT * FROM proofs WHERE proof_id = ?', (proof_id,)).fetchone()
    if row is None:
        raise BusinessError(404, 'proof_not_found', 'Unknown proof')
    cells = tuple(tuple(CompositeCell(ink, impression_id) for ink, impression_id in line)
                  for line in json.loads(row['cells']))
    return ProofSnapshot(row['proof_id'], row['run_id'], Grid(row['rows'], row['cols']), cells)


def get_proof(connection: Connection, proof_id: str) -> dict:
    with read_snapshot(connection):
        from proofs.paired import is_paired_proof, load_paired_proof
        if is_paired_proof(connection, proof_id):
            return load_paired_proof(connection, proof_id)
        return load_proof(connection, proof_id).public()
