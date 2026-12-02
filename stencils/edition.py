import json
from dataclasses import dataclass
from sqlite3 import Connection

from printing.storage import BusinessError, new_id, require_id, write_transaction
from stencils.grid import Cell, Grid, parse_cell
from stencils.mask import validate_mask
from stencils.palette import validate_palette


@dataclass(frozen=True, slots=True)
class StencilEdition:
    stencil_id: str
    grid: Grid
    mask: tuple[Cell, ...]
    palette: tuple[str, ...]

    def public(self) -> dict:
        return {
            'stencil_id': self.stencil_id,
            'rows': self.grid.rows,
            'cols': self.grid.cols,
            'mask': [list(cell) for cell in self.mask],
            'palette': list(self.palette),
        }


def ensure_stencil_schema(connection: Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS stencils (
            stencil_id TEXT PRIMARY KEY,
            rows INTEGER NOT NULL CHECK (rows > 0),
            cols INTEGER NOT NULL CHECK (cols > 0),
            mask TEXT NOT NULL,
            palette TEXT NOT NULL
        )
    ''')


def load_stencil(connection: Connection, stencil_id: str) -> StencilEdition:
    row = connection.execute('SELECT * FROM stencils WHERE stencil_id = ?',
                             (stencil_id,)).fetchone()
    if row is None:
        raise BusinessError(404, 'stencil_not_found', 'Unknown stencil edition')
    return StencilEdition(
        row['stencil_id'], Grid(row['rows'], row['cols']),
        tuple(parse_cell(cell) for cell in json.loads(row['mask'])),
        tuple(json.loads(row['palette'])),
    )


def store_stencil(connection: Connection, stencil_id: str, rows: int, cols: int,
                  mask: list, palette: list) -> StencilEdition:
    require_id(stencil_id, 'stencil_id')
    grid = Grid(rows, cols)
    edition = StencilEdition(stencil_id, grid, validate_mask(grid, mask),
                             validate_palette(palette))
    inserted = connection.execute('''
        INSERT INTO stencils (stencil_id, rows, cols, mask, palette)
        VALUES (?, ?, ?, ?, ?) ON CONFLICT(stencil_id) DO NOTHING
    ''', (stencil_id, rows, cols, json.dumps(edition.mask), json.dumps(edition.palette)))
    if inserted.rowcount == 0 and load_stencil(connection, stencil_id) != edition:
        raise BusinessError(409, 'stencil_conflict', 'Stencil edition is already fixed')
    return edition


def publish_stencil(connection: Connection, rows: int, cols: int,
                    mask: list, palette: list) -> dict:
    with write_transaction(connection):
        edition = store_stencil(connection, new_id('stencil'), rows, cols, mask, palette)
        return edition.public()
