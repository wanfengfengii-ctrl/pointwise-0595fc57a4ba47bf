from sqlite3 import Connection

from printing.run import require_open_run
from printing.storage import new_id, write_transaction
from printing.views import load_composite
from proofs.history import save_proof
from proofs.snapshot import freeze_snapshot


def issue_proof(connection: Connection, run_id: str) -> dict:
    from transfers.pairs import pair_for_run
    with write_transaction(connection):
        run = require_open_run(connection, run_id)
        if pair_for_run(connection, run_id) is not None:
            from proofs.paired import _build_paired_proof
            return _build_paired_proof(connection, run_id, run.grid.rows, run.grid.cols)
        composite = load_composite(connection, run)
        snapshot = freeze_snapshot(new_id('proof'), run.run_id, composite)
        save_proof(connection, snapshot)
        return snapshot.public()
