from dataclasses import dataclass
from sqlite3 import Connection

from printing.storage import BusinessError, StorageInvariantError, require_id
from stencils.grid import Grid


@dataclass(frozen=True, slots=True)
class PrintRun:
    run_id: str
    grid: Grid
    closed: bool


def ensure_run_schema(connection: Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY,
            rows INTEGER NOT NULL CHECK (rows > 0),
            cols INTEGER NOT NULL CHECK (cols > 0),
            closed INTEGER NOT NULL DEFAULT 0 CHECK (closed IN (0, 1))
        )
    ''')


def load_run(connection: Connection, run_id: str) -> PrintRun:
    require_id(run_id, 'run_id')
    row = connection.execute('SELECT * FROM runs WHERE run_id = ?', (run_id,)).fetchone()
    if row is None:
        raise BusinessError(404, 'run_not_found', 'Unknown print run')
    return PrintRun(row['run_id'], Grid(row['rows'], row['cols']), bool(row['closed']))


def require_open_run(connection: Connection, run_id: str) -> PrintRun:
    run = load_run(connection, run_id)
    if run.closed:
        raise BusinessError(409, 'run_closed', 'Print run is already closed')
    return run


def create_run(connection: Connection, run_id: str, rows: int, cols: int) -> PrintRun:
    require_id(run_id, 'run_id')
    grid = Grid(rows, cols)
    connection.execute('''
        INSERT INTO runs (run_id, rows, cols) VALUES (?, ?, ?)
        ON CONFLICT(run_id) DO NOTHING
    ''', (run_id, grid.rows, grid.cols))
    run = load_run(connection, run_id)
    if run.grid != grid:
        raise BusinessError(409, 'run_grid_conflict', 'Print run grid is already fixed')
    return run


def mark_run_closed(connection: Connection, run_id: str) -> None:
    updated = connection.execute('UPDATE runs SET closed = 1 WHERE run_id = ? AND closed = 0',
                                 (run_id,))
    if updated.rowcount != 1:
        raise StorageInvariantError('Expected one open run during closeout')
