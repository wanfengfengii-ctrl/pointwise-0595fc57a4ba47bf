from sqlite3 import Connection

from lifts.effects import remove_impression_cell
from lifts.receipts import LiftReceipt, load_receipt, save_receipt
from lifts.target import resolve_target
from printing.run import require_open_run
from printing.storage import BusinessError, require_id, write_transaction
from proofs.history import load_proof
from stencils.grid import parse_cell


def lift_cell(connection: Connection, request_id: str, proof_id: str, cell: object) -> dict:
    require_id(request_id, 'request_id')
    require_id(proof_id, 'proof_id')
    selected = parse_cell(cell)
    with write_transaction(connection):
        previous = load_receipt(connection, request_id)
        if previous is not None:
            if not previous.matches_request(proof_id, selected):
                raise BusinessError(409, 'request_conflict', 'Lift request parameters differ')
            return previous.public()

        proof = load_proof(connection, proof_id)
        require_open_run(connection, proof.run_id)
        target = resolve_target(connection, proof, selected)
        changed = False
        if target.impression_id is not None:
            changed = remove_impression_cell(connection, target.impression_id, target.cell)
        receipt = LiftReceipt(request_id, proof_id, target.run_id, target.cell,
                              target.impression_id, changed)
        save_receipt(connection, receipt)
        return receipt.public()
