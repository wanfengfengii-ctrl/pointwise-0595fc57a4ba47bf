from collections.abc import Iterable, Set
from dataclasses import dataclass

from printing.impression import Impression
from stencils.grid import Cell, Grid


@dataclass(frozen=True, slots=True)
class CompositeCell:
    ink: str | None
    impression_id: str | None


@dataclass(frozen=True, slots=True)
class CompositePrint:
    grid: Grid
    cells: tuple[tuple[CompositeCell, ...], ...]

    def color_rows(self) -> list[list[str | None]]:
        return [[cell.ink for cell in row] for row in self.cells]


def compose_print(grid: Grid, impressions: Iterable[Impression],
                  removed: Set[tuple[str, Cell]]) -> CompositePrint:
    visible = {}
    for impression in sorted(impressions, key=lambda item: item.sequence):
        layer = CompositeCell(impression.ink, impression.impression_id)
        for cell in impression.cells:
            if (impression.impression_id, cell) not in removed:
                visible[cell] = layer
    blank = CompositeCell(None, None)
    rows: list[list[CompositeCell]] = [[] for _ in range(grid.rows)]
    for row, col in grid.cells():
        rows[row].append(visible.get((row, col), blank))
    return CompositePrint(grid, tuple(tuple(row) for row in rows))
