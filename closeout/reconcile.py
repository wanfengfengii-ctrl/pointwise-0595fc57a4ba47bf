from dataclasses import dataclass
from sqlite3 import Connection

from lifts.effects import list_removed_cells
from lifts.receipts import LiftReceipt, list_run_receipts
from printing.impression import Impression, list_impressions
from printing.storage import StorageInvariantError
from stencils.grid import Cell


@dataclass(frozen=True, slots=True)
class RunFacts:
    impressions: tuple[Impression, ...]
    receipts: tuple[LiftReceipt, ...]
    removed: tuple[tuple[str, Cell], ...]

    def public(self) -> dict:
        return {
            'impressions': [impression.public() for impression in self.impressions],
            'lifts': [receipt.public() for receipt in self.receipts],
            'removed_cells': [{'impression_id': impression_id, 'cell': list(cell)}
                              for impression_id, cell in self.removed],
        }


def reconcile_run_facts(connection: Connection, run_id: str) -> RunFacts:
    impressions = list_impressions(connection, run_id)
    receipts = list_run_receipts(connection, run_id)
    removed = list_removed_cells(connection, run_id)
    changed = []
    for receipt in receipts:
        if receipt.changed:
            if receipt.target_impression_id is None:
                raise StorageInvariantError('Changed lift lacks an impression')
            changed.append((receipt.target_impression_id, receipt.cell))
    if len(changed) != len(removed) or set(changed) != removed:
        raise StorageInvariantError('Lift receipts and removal facts disagree')
    return RunFacts(impressions, receipts, tuple(changed))
