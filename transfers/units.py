from dataclasses import dataclass
from sqlite3 import Connection, Row

from stencils.grid import Cell


@dataclass(frozen=True, slots=True)
class InkUnit:
    unit_id: int
    run_id: str
    row_num: int
    col_num: int
    layer_seq: int
    ink: str
    origin_impression_id: str
    origin_row: int
    origin_col: int
    lifted: bool

    @property
    def cell(self) -> Cell:
        return self.row_num, self.col_num

    @property
    def origin_cell(self) -> Cell:
        return self.origin_row, self.origin_col

    def source(self) -> dict:
        return {
            'impression_id': self.origin_impression_id,
            'cell': [self.origin_row, self.origin_col],
            'units': 1,
        }


def ensure_unit_schema(connection: Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS ink_units (
            unit_id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            row_num INTEGER NOT NULL CHECK (row_num >= 0),
            col_num INTEGER NOT NULL CHECK (col_num >= 0),
            layer_seq INTEGER NOT NULL CHECK (layer_seq > 0),
            ink TEXT NOT NULL,
            origin_impression_id TEXT NOT NULL REFERENCES impressions(impression_id),
            origin_row INTEGER NOT NULL CHECK (origin_row >= 0),
            origin_col INTEGER NOT NULL CHECK (origin_col >= 0),
            lifted INTEGER NOT NULL DEFAULT 0 CHECK (lifted IN (0, 1))
        )
    ''')
    connection.execute('''
        CREATE INDEX IF NOT EXISTS ink_units_cell ON ink_units (run_id, row_num, col_num, layer_seq)
    ''')
    connection.execute('''
        CREATE INDEX IF NOT EXISTS ink_units_origin ON ink_units (origin_impression_id)
    ''')


def _from_row(row: Row) -> InkUnit:
    return InkUnit(row['unit_id'], row['run_id'], row['row_num'], row['col_num'],
                   row['layer_seq'], row['ink'], row['origin_impression_id'],
                   row['origin_row'], row['origin_col'], bool(row['lifted']))


def next_layer(connection: Connection, run_id: str) -> int:
    return connection.execute(
        'SELECT COALESCE(MAX(layer_seq), 0) + 1 FROM ink_units WHERE run_id = ?',
        (run_id,)).fetchone()[0]


def add_units(connection: Connection, run_id: str, cells: tuple[Cell, ...], layer_seq: int,
              ink: str, impression_id: str, units_per_cell: int) -> None:
    for cell in cells:
        for _ in range(units_per_cell):
            connection.execute('''
                INSERT INTO ink_units
                    (run_id, row_num, col_num, layer_seq, ink,
                     origin_impression_id, origin_row, origin_col, lifted)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
            ''', (run_id, cell[0], cell[1], layer_seq, ink, impression_id, cell[0], cell[1]))


def list_run_units(connection: Connection, run_id: str) -> tuple[InkUnit, ...]:
    rows = connection.execute('SELECT * FROM ink_units WHERE run_id = ? ORDER BY unit_id',
                              (run_id,))
    return tuple(_from_row(row) for row in rows)


def get_unit(connection: Connection, unit_id: int) -> InkUnit:
    row = connection.execute('SELECT * FROM ink_units WHERE unit_id = ?', (unit_id,)).fetchone()
    return _from_row(row)


def active_patch(connection: Connection, run_id: str, cell: Cell) -> tuple[InkUnit, ...]:
    """Active units of the surface (highest-layer non-empty) patch at a cell."""
    rows = connection.execute('''
        SELECT * FROM ink_units
        WHERE run_id = ? AND row_num = ? AND col_num = ? AND lifted = 0
        ORDER BY layer_seq DESC, unit_id
    ''', (run_id, cell[0], cell[1])).fetchall()
    if not rows:
        return ()
    top_layer = rows[0]['layer_seq']
    return tuple(_from_row(row) for row in rows if row['layer_seq'] == top_layer)


def active_layer_patch(connection: Connection, run_id: str, cell: Cell,
                       layer_seq: int) -> tuple[InkUnit, ...]:
    """Active units of one specific physical patch (run, cell, layer)."""
    rows = connection.execute('''
        SELECT * FROM ink_units
        WHERE run_id = ? AND row_num = ? AND col_num = ? AND layer_seq = ? AND lifted = 0
        ORDER BY unit_id
    ''', (run_id, cell[0], cell[1], layer_seq)).fetchall()
    return tuple(_from_row(row) for row in rows)


def units_by_id(connection: Connection, unit_ids) -> tuple[InkUnit, ...]:
    ids = list(unit_ids)
    if not ids:
        return ()
    placeholders = ', '.join('?' for _ in ids)
    rows = connection.execute(
        f'SELECT * FROM ink_units WHERE unit_id IN ({placeholders}) ORDER BY unit_id', ids)
    return tuple(_from_row(row) for row in rows)


def move_unit(connection: Connection, unit: InkUnit, run_id: str, cell: Cell,
              layer_seq: int) -> None:
    connection.execute('''
        UPDATE ink_units SET run_id = ?, row_num = ?, col_num = ?, layer_seq = ?
        WHERE unit_id = ?
    ''', (run_id, cell[0], cell[1], layer_seq, unit.unit_id))


def mark_lifted(connection: Connection, unit_ids) -> int:
    ids = list(unit_ids)
    if not ids:
        return 0
    placeholders = ', '.join('?' for _ in ids)
    cursor = connection.execute(
        f'UPDATE ink_units SET lifted = 1 WHERE unit_id IN ({placeholders}) AND lifted = 0', ids)
    return cursor.rowcount


def cell_sources(units) -> list[dict]:
    """Aggregate same impression+origin units into one source entry with summed units."""
    totals: dict[tuple[str, Cell], int] = {}
    for unit in units:
        key = (unit.origin_impression_id, unit.origin_cell)
        totals[key] = totals.get(key, 0) + 1
    sources = [
        {'impression_id': impression_id, 'cell': [cell[0], cell[1]], 'units': amount}
        for (impression_id, cell), amount in totals.items()
    ]
    sources.sort(key=lambda item: (item['impression_id'], item['cell']))
    return sources
