from sqlite3 import Connection

from printing.run import require_open_run
from printing.storage import BusinessError, require_id, write_transaction
from stencils.grid import parse_cell
from transfers.pairs import load_pair
from transfers.receipts import TransferReceipt, load_transfer, save_transfer
from transfers.units import active_patch, move_unit, next_layer


def transfer_portion(connection: Connection, request_id: str, pair_id: str,
                     from_cell: object, to_cell: object) -> dict:
    require_id(request_id, 'request_id')
    source_cell = parse_cell(from_cell)
    target_cell = parse_cell(to_cell)
    with write_transaction(connection):
        previous = load_transfer(connection, request_id)
        if previous is not None:
            if not previous.matches_request(pair_id, source_cell, target_cell):
                raise BusinessError(409, 'request_conflict', 'Transfer parameters differ')
            return previous.public()

        pair = load_pair(connection, pair_id)
        if not pair.grid.contains(source_cell) or not pair.grid.contains(target_cell):
            raise BusinessError(422, 'cell_out_of_bounds', 'Cell is outside the paired grid')
        donor = require_open_run(connection, pair.donor_run_id)
        receiver = require_open_run(connection, pair.receiver_run_id)
        if donor.grid != pair.grid or receiver.grid != pair.grid:
            raise BusinessError(422, 'cell_out_of_bounds', 'Cell is outside the paired grid')

        donor_patch = active_patch(connection, pair.donor_run_id, source_cell)
        if not donor_patch:
            raise BusinessError(409, 'transfer_rejected', 'Donor cell has no surface ink to transfer')
        moved = donor_patch[0]
        receiver_patch = active_patch(connection, pair.receiver_run_id, target_cell)
        if receiver_patch and receiver_patch[0].ink != moved.ink:
            raise BusinessError(409, 'transfer_rejected',
                                'Receiver cell already holds a different ink color')

        if receiver_patch:
            target_layer = receiver_patch[0].layer_seq
        else:
            target_layer = next_layer(connection, pair.receiver_run_id)
        move_unit(connection, moved, pair.receiver_run_id, target_cell, target_layer)

        receipt = TransferReceipt(request_id, pair_id, source_cell, target_cell,
                                  moved.origin_impression_id, moved.origin_cell)
        save_transfer(connection, receipt)
        return receipt.public()
