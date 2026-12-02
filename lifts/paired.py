import json
from dataclasses import dataclass
from sqlite3 import Connection, Row

from printing.run import load_run
from printing.storage import BusinessError, read_snapshot, require_id, write_transaction
from proofs.paired import is_paired_proof, load_paired_proof, proof_patch_units
from stencils.grid import parse_cell
from transfers.pairs import pair_for_run
from transfers.units import active_layer_patch, cell_sources, mark_lifted, units_by_id


@dataclass(frozen=True, slots=True)
class PairedLiftReceipt:
    request_id: str
    pair_id: str
    selections: tuple[tuple[str, tuple[int, int]], ...]
    changed: bool
    removed: tuple[dict, ...]

    def public(self) -> dict:
        return {
            'request_id': self.request_id,
            'pair_id': self.pair_id,
            'selections': [
                {'proof_id': proof_id, 'cell': list(cell)}
                for proof_id, cell in self.selections
            ],
            'changed': self.changed,
            'removed': list(self.removed),
        }


def ensure_paired_lift_schema(connection: Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS paired_lift_receipts (
            ordinal INTEGER PRIMARY KEY,
            request_id TEXT NOT NULL UNIQUE,
            pair_id TEXT NOT NULL REFERENCES transfer_pairs(pair_id),
            selections TEXT NOT NULL,
            changed INTEGER NOT NULL CHECK (changed IN (0, 1)),
            removed TEXT NOT NULL
        )
    ''')


def _from_row(row: Row) -> PairedLiftReceipt:
    selections = tuple(
        (item['proof_id'], tuple(item['cell'])) for item in json.loads(row['selections']))
    return PairedLiftReceipt(row['request_id'], row['pair_id'], selections,
                             bool(row['changed']), tuple(json.loads(row['removed'])))


def load_paired_lift(connection: Connection, request_id: str) -> PairedLiftReceipt | None:
    row = connection.execute('SELECT * FROM paired_lift_receipts WHERE request_id = ?',
                             (request_id,)).fetchone()
    return _from_row(row) if row is not None else None


def save_paired_lift(connection: Connection, receipt: PairedLiftReceipt) -> None:
    selections = [
        {'proof_id': proof_id, 'cell': list(cell)}
        for proof_id, cell in receipt.selections
    ]
    connection.execute('''
        INSERT INTO paired_lift_receipts (request_id, pair_id, selections, changed, removed)
        VALUES (?, ?, ?, ?, ?)
    ''', (receipt.request_id, receipt.pair_id, json.dumps(selections),
          int(receipt.changed), json.dumps(list(receipt.removed))))


def get_paired_lift(connection: Connection, request_id: str) -> dict:
    require_id(request_id, 'request_id')
    with read_snapshot(connection):
        receipt = load_paired_lift(connection, request_id)
        if receipt is None:
            raise BusinessError(404, 'lift_not_found', 'Unknown lift request')
        return receipt.public()


def list_run_paired_lifts(connection: Connection, pair_id: str) -> tuple[PairedLiftReceipt, ...]:
    rows = connection.execute(
        'SELECT * FROM paired_lift_receipts WHERE pair_id = ? ORDER BY ordinal', (pair_id,))
    return tuple(_from_row(row) for row in rows)


def _validate_selections(raw: object) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise ValueError('selections must be a nonempty array')
    normalized: list[dict] = []
    for item in raw:
        if not isinstance(item, dict) or set(item.keys()) != {'proof_id', 'cell'}:
            raise ValueError('each selection needs proof_id and cell')
        proof_id = item['proof_id']
        require_id(proof_id, 'proof_id')
        cell = parse_cell(item['cell'])
        normalized.append({'proof_id': proof_id, 'cell': cell})
    return normalized


def combined_lift(connection: Connection, request_id: str, selections_raw: object) -> dict:
    require_id(request_id, 'request_id')
    selections = _validate_selections(selections_raw)
    ordered = tuple((item['proof_id'], item['cell']) for item in selections)
    with write_transaction(connection):
        from lifts.receipts import load_receipt
        if load_receipt(connection, request_id) is not None:
            raise BusinessError(409, 'request_conflict',
                                'Request id already holds a single-proof lift receipt')
        previous = load_paired_lift(connection, request_id)
        if previous is not None:
            if previous.selections != ordered:
                raise BusinessError(409, 'request_conflict', 'Lift request parameters differ')
            return previous.public()

        pair = None
        referenced_units: set[int] = set()
        proof_runs: set[str] = set()
        for item in selections:
            proof_id, cell = item['proof_id'], item['cell']
            if not is_paired_proof(connection, proof_id):
                from proofs.history import load_proof
                load_proof(connection, proof_id)
                raise BusinessError(409, 'proof_not_paired',
                                    'Proof does not belong to a transfer pair')
            proof = load_paired_proof(connection, proof_id)
            proof_pair = pair_for_run(connection, proof['run_id'])
            if proof_pair is None:
                raise BusinessError(409, 'proof_not_paired',
                                    'Proof does not belong to a transfer pair')
            if pair is None:
                pair = proof_pair
            elif proof_pair.pair_id != pair.pair_id:
                raise BusinessError(409, 'proof_pair_conflict',
                                    'All proofs must belong to the same transfer pair')
            run = load_run(connection, proof['run_id'])
            if not run.grid.contains(cell):
                raise BusinessError(422, 'cell_out_of_bounds', 'Cell is outside the proof grid')
            proof_runs.add(proof['run_id'])
            referenced_units.update(proof_patch_units(connection, proof_id, cell))

        assert pair is not None
        touched: dict[tuple[str, tuple[int, int], int], set[int]] = {}
        for unit in units_by_id(connection, referenced_units):
            if unit.lifted:
                continue
            touched.setdefault((unit.run_id, unit.cell, unit.layer_seq), set()).add(unit.unit_id)

        affected_runs = set(proof_runs) | {key[0] for key in touched}
        for run_id in affected_runs:
            if load_run(connection, run_id).closed:
                raise BusinessError(409, 'run_closed',
                                    'First-time lift needs every affected run to stay open')

        for (run_id, cell, layer_seq), unit_ids in touched.items():
            patch = active_layer_patch(connection, run_id, cell, layer_seq)
            patch_ids = {unit.unit_id for unit in patch}
            if not unit_ids or unit_ids != patch_ids:
                raise BusinessError(409, 'lift_not_authorized',
                                    'A touched patch is not fully authorized by the proofs')

        lifted_ids: set[int] = set()
        for unit_ids in touched.values():
            lifted_ids.update(unit.unit_id for unit in units_by_id(connection, unit_ids)
                              if not unit.lifted)
        changed = mark_lifted(connection, lifted_ids) > 0

        removed_map: dict[tuple[str, tuple[int, int]], list] = {}
        for unit in units_by_id(connection, lifted_ids):
            removed_map.setdefault((unit.run_id, unit.cell), []).append(unit)
        removed = []
        for (run_id, cell), units in sorted(removed_map.items()):
            removed.append({
                'run_id': run_id,
                'cell': list(cell),
                'sources': cell_sources(units),
            })

        receipt = PairedLiftReceipt(request_id, pair.pair_id, ordered, changed, tuple(removed))
        save_paired_lift(connection, receipt)
        return receipt.public()
