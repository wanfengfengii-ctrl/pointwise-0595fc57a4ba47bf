from printing.composite import CompositeCell
from printing.storage import BusinessError
from proofs.snapshot import ProofSnapshot
from stencils.grid import Cell


def select_proof_cell(proof: ProofSnapshot, cell: Cell) -> CompositeCell:
    if not proof.grid.contains(cell):
        raise BusinessError(422, 'cell_out_of_bounds', 'Cell is outside the proof grid')
    row, col = cell
    return proof.cells[row][col]
