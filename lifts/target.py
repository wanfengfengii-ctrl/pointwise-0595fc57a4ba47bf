from dataclasses import dataclass
from sqlite3 import Connection

from printing.impression import find_impression
from printing.storage import StorageInvariantError
from proofs.selection import select_proof_cell
from proofs.snapshot import ProofSnapshot
from stencils.grid import Cell


@dataclass(frozen=True, slots=True)
class LiftTarget:
    run_id: str
    impression_id: str | None
    cell: Cell


def resolve_target(connection: Connection, proof: ProofSnapshot, cell: Cell) -> LiftTarget:
    visible = select_proof_cell(proof, cell)
    if visible.ink is None and visible.impression_id is None:
        return LiftTarget(proof.run_id, None, cell)
    if visible.ink is None or visible.impression_id is None:
        raise StorageInvariantError('Proof cell color and source differ')
    impression = find_impression(connection, visible.impression_id)
    if (impression is None or impression.run_id != proof.run_id
            or impression.ink != visible.ink or cell not in impression.cells):
        raise StorageInvariantError('Proof cell refers to an invalid impression')
    return LiftTarget(proof.run_id, impression.impression_id, cell)
