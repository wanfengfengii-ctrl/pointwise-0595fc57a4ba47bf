from sqlite3 import Connection

from printing.composite import CompositePrint
from printing.run import require_open_run
from printing.storage import BusinessError
from printing.views import load_composite
from proofs.history import load_proof


def check_closeout_readiness(connection: Connection, run_id: str,
                             proof_id: str) -> CompositePrint:
    run = require_open_run(connection, run_id)
    proof = load_proof(connection, proof_id)
    if proof.run_id != run_id:
        raise BusinessError(409, 'foreign_proof', 'Proof belongs to another print run')
    composite = load_composite(connection, run)
    if proof.grid != composite.grid or proof.cells != composite.cells:
        raise BusinessError(409, 'stale_proof', 'Proof does not match the current print')
    return composite
