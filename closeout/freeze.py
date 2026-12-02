from sqlite3 import Connection

from closeout.readback import find_run_closeout, store_closeout
from closeout.readiness import check_closeout_readiness
from closeout.reconcile import reconcile_run_facts
from printing.run import mark_run_closed
from printing.storage import BusinessError, new_id, require_id, write_transaction


def close_run(connection: Connection, run_id: str, proof_id: str) -> dict:
    require_id(run_id, 'run_id')
    require_id(proof_id, 'proof_id')
    with write_transaction(connection):
        previous = find_run_closeout(connection, run_id)
        if previous is not None:
            if previous.proof_id != proof_id:
                raise BusinessError(409, 'run_closed', 'Run was closed with a different proof')
            return previous.public()
        from transfers.pairs import pair_for_run
        if pair_for_run(connection, run_id) is not None:
            from closeout.paired import close_paired_run
            return close_paired_run(connection, run_id, proof_id)
        composite = check_closeout_readiness(connection, run_id, proof_id)
        facts = reconcile_run_facts(connection, run_id)
        closeout = store_closeout(connection, new_id('closeout'), run_id, proof_id,
                                  composite.color_rows(), facts)
        mark_run_closed(connection, run_id)
        return closeout.public()
