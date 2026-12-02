import json
from dataclasses import dataclass
from sqlite3 import Connection

from printing.run import require_open_run
from printing.storage import BusinessError, new_id, write_transaction
from stencils.grid import Cell
from transfers.pairs import pair_for_run
from transfers.units import active_patch, cell_sources


@dataclass(frozen=True, slots=True)
class ProofPatch:
    cell: Cell
    ink: str
    unit_ids: tuple[int, ...]
    sources: tuple[dict, ...]


def ensure_paired_proof_schema(connection: Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS proof_patches (
            proof_id TEXT NOT NULL REFERENCES proofs(proof_id),
            row_num INTEGER NOT NULL CHECK (row_num >= 0),
            col_num INTEGER NOT NULL CHECK (col_num >= 0),
            ink TEXT NOT NULL,
            unit_ids TEXT NOT NULL,
            sources TEXT NOT NULL,
            PRIMARY KEY (proof_id, row_num, col_num)
        )
    ''')
    columns = {row['name'] for row in connection.execute('PRAGMA table_info(proofs)')}
    if 'paired' not in columns:
        connection.execute('ALTER TABLE proofs ADD COLUMN paired INTEGER NOT NULL DEFAULT 0')


def issue_paired_proof(connection: Connection, run_id: str) -> dict:
    with write_transaction(connection):
        run = require_open_run(connection, run_id)
        pair = pair_for_run(connection, run_id)
        if pair is None:
            raise BusinessError(409, 'not_paired', 'Run does not belong to a transfer pair')
        return _build_paired_proof(connection, run_id, run.grid.rows, run.grid.cols)


def _build_paired_proof(connection: Connection, run_id: str, rows: int, cols: int) -> dict:
    proof_id = new_id('proof')
    colors: list[list[str | None]] = []
    sources: list[list[list[dict]]] = []
    patches: list[ProofPatch] = []
    for row in range(rows):
        color_line: list[str | None] = []
        source_line: list[list[dict]] = []
        for col in range(cols):
            cell: Cell = (row, col)
            patch = active_patch(connection, run_id, cell)
            if patch:
                patch_sources = cell_sources(patch)
                color_line.append(patch[0].ink)
                source_line.append(patch_sources)
                patches.append(ProofPatch(
                    cell, patch[0].ink, tuple(unit.unit_id for unit in patch),
                    tuple(patch_sources)))
            else:
                color_line.append(None)
                source_line.append([])
        colors.append(color_line)
        sources.append(source_line)

    cells = [[(ink, None) for ink in line] for line in colors]
    connection.execute('''
        INSERT INTO proofs (proof_id, run_id, rows, cols, cells, paired)
        VALUES (?, ?, ?, ?, ?, 1)
    ''', (proof_id, run_id, rows, cols, json.dumps(cells)))
    for patch in patches:
        connection.execute('''
            INSERT INTO proof_patches (proof_id, row_num, col_num, ink, unit_ids, sources)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (proof_id, patch.cell[0], patch.cell[1], patch.ink,
              json.dumps(list(patch.unit_ids)), json.dumps(list(patch.sources))))
    return {'proof_id': proof_id, 'run_id': run_id, 'colors': colors, 'sources': sources}


def load_paired_proof(connection: Connection, proof_id: str) -> dict:
    row = connection.execute('SELECT * FROM proofs WHERE proof_id = ?',
                             (proof_id,)).fetchone()
    if row is None:
        raise BusinessError(404, 'proof_not_found', 'Unknown proof')
    patch_rows = connection.execute(
        'SELECT * FROM proof_patches WHERE proof_id = ? ORDER BY row_num, col_num',
        (proof_id,)).fetchall()
    by_cell = {(item['row_num'], item['col_num']): item for item in patch_rows}
    colors: list[list[str | None]] = []
    sources: list[list[list[dict]]] = []
    for r in range(row['rows']):
        color_line: list[str | None] = []
        source_line: list[list[dict]] = []
        for c in range(row['cols']):
            patch = by_cell.get((r, c))
            if patch is None:
                color_line.append(None)
                source_line.append([])
            else:
                color_line.append(patch['ink'])
                source_line.append(json.loads(patch['sources']))
        colors.append(color_line)
        sources.append(source_line)
    return {'proof_id': proof_id, 'run_id': row['run_id'], 'colors': colors, 'sources': sources}


def proof_patch_units(connection: Connection, proof_id: str, cell: Cell) -> tuple[int, ...]:
    row = connection.execute('''
        SELECT unit_ids FROM proof_patches
        WHERE proof_id = ? AND row_num = ? AND col_num = ?
    ''', (proof_id, cell[0], cell[1])).fetchone()
    if row is None:
        return ()
    return tuple(json.loads(row['unit_ids']))


def is_paired_proof(connection: Connection, proof_id: str) -> bool:
    row = connection.execute('SELECT paired FROM proofs WHERE proof_id = ?',
                             (proof_id,)).fetchone()
    return row is not None and bool(row['paired'])
