from dataclasses import dataclass

from printing.composite import CompositeCell, CompositePrint
from stencils.grid import Grid


@dataclass(frozen=True, slots=True)
class ProofSnapshot:
    proof_id: str
    run_id: str
    grid: Grid
    cells: tuple[tuple[CompositeCell, ...], ...]

    def color_rows(self) -> list[list[str | None]]:
        return CompositePrint(self.grid, self.cells).color_rows()

    def public(self) -> dict:
        return {'proof_id': self.proof_id, 'run_id': self.run_id, 'colors': self.color_rows()}


def freeze_snapshot(proof_id: str, run_id: str, composite: CompositePrint) -> ProofSnapshot:
    return ProofSnapshot(proof_id, run_id, composite.grid, composite.cells)
