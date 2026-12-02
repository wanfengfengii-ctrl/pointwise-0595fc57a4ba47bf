from sqlite3 import Connection

from lifts.effects import list_removed_cells
from printing.composite import CompositePrint, compose_print
from printing.impression import list_impressions
from printing.run import PrintRun, load_run
from printing.storage import read_snapshot


def load_composite(connection: Connection, run: PrintRun) -> CompositePrint:
    impressions = list_impressions(connection, run.run_id)
    removed = list_removed_cells(connection, run.run_id)
    return compose_print(run.grid, impressions, removed)


def current_print(connection: Connection, run_id: str) -> dict:
    with read_snapshot(connection):
        run = load_run(connection, run_id)
        from transfers.pairs import pair_for_run
        if pair_for_run(connection, run_id) is not None:
            from transfers.views import build_view
            return build_view(connection, run_id)
        composite = load_composite(connection, run)
        return {'run_id': run.run_id, 'colors': composite.color_rows()}
