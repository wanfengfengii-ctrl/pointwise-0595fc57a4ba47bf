from sqlite3 import Connection

from stencils.grid import Cell


def ensure_effect_schema(connection: Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS removed_cells (
            impression_id TEXT NOT NULL REFERENCES impressions(impression_id),
            row_num INTEGER NOT NULL CHECK (row_num >= 0),
            col_num INTEGER NOT NULL CHECK (col_num >= 0),
            PRIMARY KEY (impression_id, row_num, col_num)
        )
    ''')


def remove_impression_cell(connection: Connection, impression_id: str, cell: Cell) -> bool:
    inserted = connection.execute('''
        INSERT INTO removed_cells (impression_id, row_num, col_num) VALUES (?, ?, ?)
        ON CONFLICT (impression_id, row_num, col_num) DO NOTHING
    ''', (impression_id, *cell))
    return inserted.rowcount == 1


def list_removed_cells(connection: Connection, run_id: str) -> frozenset[tuple[str, Cell]]:
    rows = connection.execute('''
        SELECT removed.impression_id, removed.row_num, removed.col_num
        FROM removed_cells AS removed
        JOIN impressions AS impression ON impression.impression_id = removed.impression_id
        WHERE impression.run_id = ?
    ''', (run_id,))
    return frozenset((row['impression_id'], (row['row_num'], row['col_num'])) for row in rows)
