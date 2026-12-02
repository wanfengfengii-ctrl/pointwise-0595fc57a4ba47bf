import json
from dataclasses import dataclass
from sqlite3 import Connection, Row

from printing.placement import place_stencil
from printing.run import require_open_run
from printing.storage import new_id, require_id, write_transaction
from stencils.edition import load_stencil
from stencils.grid import Cell, parse_cell


@dataclass(frozen=True, slots=True)
class Impression:
    impression_id: str
    run_id: str
    stencil_id: str
    ink: str
    cells: tuple[Cell, ...]
    sequence: int

    def public(self) -> dict:
        return {
            'impression_id': self.impression_id,
            'run_id': self.run_id,
            'stencil_id': self.stencil_id,
            'ink': self.ink,
            'cells': [list(cell) for cell in self.cells],
            'sequence': self.sequence,
        }


def ensure_impression_schema(connection: Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS impressions (
            impression_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            stencil_id TEXT NOT NULL REFERENCES stencils(stencil_id),
            ink TEXT NOT NULL,
            cells TEXT NOT NULL,
            sequence INTEGER NOT NULL CHECK (sequence > 0),
            UNIQUE (run_id, sequence)
        )
    ''')


def _from_row(row: Row) -> Impression:
    return Impression(row['impression_id'], row['run_id'], row['stencil_id'],
                      row['ink'], tuple(parse_cell(cell) for cell in json.loads(row['cells'])),
                      row['sequence'])


def find_impression(connection: Connection, impression_id: str) -> Impression | None:
    row = connection.execute('SELECT * FROM impressions WHERE impression_id = ?',
                             (impression_id,)).fetchone()
    return _from_row(row) if row is not None else None


def list_impressions(connection: Connection, run_id: str) -> tuple[Impression, ...]:
    rows = connection.execute('SELECT * FROM impressions WHERE run_id = ? ORDER BY sequence',
                              (run_id,))
    return tuple(_from_row(row) for row in rows)


def print_layer(connection: Connection, run_id: str, stencil_id: str, ink: str) -> dict:
    require_id(stencil_id, 'stencil_id')
    with write_transaction(connection):
        run = require_open_run(connection, run_id)
        stencil = load_stencil(connection, stencil_id)
        cells = place_stencil(run.grid, stencil, ink)
        sequence = connection.execute('''
            SELECT COALESCE(MAX(sequence), 0) + 1 FROM impressions WHERE run_id = ?
        ''', (run_id,)).fetchone()[0]
        impression = Impression(new_id('impression'), run_id, stencil_id, ink, cells, sequence)
        connection.execute('''
            INSERT INTO impressions (impression_id, run_id, stencil_id, ink, cells, sequence)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (impression.impression_id, run_id, stencil_id, ink, json.dumps(cells), sequence))
        if _is_paired_run(connection, run_id):
            from transfers.units import add_units, next_layer
            add_units(connection, run_id, cells, next_layer(connection, run_id), ink,
                      impression.impression_id, units_per_cell=2)
        return impression.public()


def _is_paired_run(connection, run_id: str) -> bool:
    from transfers.pairs import pair_for_run
    return pair_for_run(connection, run_id) is not None
