import argparse
import json
from contextlib import closing
from pathlib import Path
from sqlite3 import Connection

from closeout.readback import ensure_closeout_schema
from lifts.effects import ensure_effect_schema
from lifts.paired import ensure_paired_lift_schema
from lifts.receipts import ensure_receipt_schema
from printing.impression import ensure_impression_schema
from printing.run import create_run, ensure_run_schema
from printing.storage import open_database, write_transaction
from proofs.history import ensure_proof_schema
from proofs.paired import ensure_paired_proof_schema
from stencils.edition import ensure_stencil_schema, store_stencil
from transfers.pairs import ensure_pair_schema
from transfers.receipts import ensure_transfer_schema
from transfers.units import ensure_unit_schema


_DEMO_PATH = Path(__file__).resolve().parents[1] / 'fixtures' / 'demo.json'


def _ensure_schema(connection: Connection) -> None:
    ensure_run_schema(connection)
    ensure_stencil_schema(connection)
    ensure_impression_schema(connection)
    ensure_proof_schema(connection)
    ensure_effect_schema(connection)
    ensure_receipt_schema(connection)
    ensure_closeout_schema(connection)
    ensure_pair_schema(connection)
    ensure_unit_schema(connection)
    ensure_transfer_schema(connection)
    ensure_paired_proof_schema(connection)
    ensure_paired_lift_schema(connection)


def initialize_database(database: str | Path) -> None:
    with closing(open_database(database)) as connection, write_transaction(connection):
        _ensure_schema(connection)


def load_demo(database: str | Path) -> dict:
    fixture = json.loads(_DEMO_PATH.read_text(encoding='utf-8'))
    with closing(open_database(database)) as connection, write_transaction(connection):
        _ensure_schema(connection)
        run = create_run(connection, **fixture['run'])
        editions = [store_stencil(connection, **stencil) for stencil in fixture['stencils']]
        return {
            'run_id': run.run_id,
            'rows': run.grid.rows,
            'cols': run.grid.cols,
            'closed': run.closed,
            'stencil_ids': [edition.stencil_id for edition in editions],
        }


def main() -> None:
    parser = argparse.ArgumentParser(description='Load the workshop sample print run')
    parser.add_argument('database', type=Path)
    args = parser.parse_args()
    print(json.dumps(load_demo(args.database), ensure_ascii=False))


if __name__ == '__main__':
    main()
