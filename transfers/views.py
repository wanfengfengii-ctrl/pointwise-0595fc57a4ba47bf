from sqlite3 import Connection

from printing.run import load_run
from stencils.grid import Cell
from transfers.units import active_patch, cell_sources


def paired_current(connection: Connection, run_id: str) -> dict:
    return build_view(connection, run_id)


def build_view(connection: Connection, run_id: str) -> dict:
    run = load_run(connection, run_id)
    colors: list[list[str | None]] = []
    sources: list[list[list[dict]]] = []
    for row in range(run.grid.rows):
        color_line: list[str | None] = []
        source_line: list[list[dict]] = []
        for col in range(run.grid.cols):
            cell: Cell = (row, col)
            patch = active_patch(connection, run_id, cell)
            if patch:
                color_line.append(patch[0].ink)
                source_line.append(cell_sources(patch))
            else:
                color_line.append(None)
                source_line.append([])
        colors.append(color_line)
        sources.append(source_line)
    return {'run_id': run_id, 'colors': colors, 'sources': sources}
