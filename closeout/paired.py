import json
from sqlite3 import Connection

from lifts.paired import list_run_paired_lifts
from printing.impression import list_impressions
from printing.run import load_run, mark_run_closed
from printing.storage import BusinessError, new_id
from proofs.history import load_proof
from stencils.grid import Cell
from transfers.pairs import pair_for_run
from transfers.receipts import list_pair_transfers
from transfers.units import active_patch, cell_sources


def check_paired_readiness(connection: Connection, run_id: str, proof_id: str) -> dict:
    run = load_run(connection, run_id)
    if run.closed:
        raise BusinessError(409, 'run_closed', 'Print run is already closed')
    proof = load_proof(connection, proof_id)
    if proof.run_id != run_id:
        raise BusinessError(409, 'foreign_proof', 'Proof belongs to another print run')
    from proofs.paired import proof_patch_units
    colors: list[list[str | None]] = []
    sources: list[list[list[dict]]] = []
    for row in range(run.grid.rows):
        color_line: list[str | None] = []
        source_line: list[list[dict]] = []
        for col in range(run.grid.cols):
            cell: Cell = (row, col)
            frozen_ids = frozenset(proof_patch_units(connection, proof_id, cell))
            current_patch = active_patch(connection, run_id, cell)
            current_ids = frozenset(unit.unit_id for unit in current_patch)
            if frozen_ids != current_ids:
                raise BusinessError(409, 'stale_proof',
                                    'Proof does not match the current physical ink portions')
            if current_patch:
                color_line.append(current_patch[0].ink)
                source_line.append(cell_sources(current_patch))
            else:
                color_line.append(None)
                source_line.append([])
        colors.append(color_line)
        sources.append(source_line)
    return {'colors': colors, 'sources': sources}


def close_paired_run(connection: Connection, run_id: str, proof_id: str) -> dict:
    pair = pair_for_run(connection, run_id)
    if pair is None:
        raise BusinessError(409, 'not_paired', 'Run does not belong to a transfer pair')
    view = check_paired_readiness(connection, run_id, proof_id)
    impressions = [item.public() for item in list_impressions(connection, run_id)]
    transfers = [receipt.public() for receipt in list_pair_transfers(connection, pair.pair_id)]
    lifts = [receipt.public() for receipt in list_run_paired_lifts(connection, pair.pair_id)
             if _receipt_touches_run(connection, receipt, run_id)]
    document = {
        'colors': view['colors'],
        'sources': view['sources'],
        'impressions': impressions,
        'transfers': transfers,
        'lifts': lifts,
    }
    closeout_id = new_id('closeout')
    connection.execute('''
        INSERT INTO closeouts (closeout_id, run_id, proof_id, document) VALUES (?, ?, ?, ?)
    ''', (closeout_id, run_id, proof_id, json.dumps(document)))
    mark_run_closed(connection, run_id)
    return {
        'closeout_id': closeout_id,
        'run_id': run_id,
        'proof_id': proof_id,
        **document,
    }


def _receipt_touches_run(connection: Connection, receipt, run_id: str) -> bool:
    if any(load_proof(connection, proof_id).run_id == run_id
           for proof_id, _ in receipt.selections):
        return True
    for item in receipt.removed:
        if item['run_id'] == run_id:
            return True
    return False
