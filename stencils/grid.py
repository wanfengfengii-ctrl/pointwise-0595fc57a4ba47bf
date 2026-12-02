from collections.abc import Iterator
from dataclasses import dataclass


Cell = tuple[int, int]


def parse_cell(value: object) -> Cell:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError('cell must be a pair of integers')
    row, col = value
    if type(row) is not int or type(col) is not int:
        raise ValueError('cell must be a pair of integers')
    return row, col


@dataclass(frozen=True, slots=True)
class Grid:
    rows: int
    cols: int

    def __post_init__(self) -> None:
        if any(type(size) is not int or not 0 < size < 2**63
               for size in (self.rows, self.cols)):
            raise ValueError('rows and cols must be positive SQLite integers')

    def contains(self, cell: Cell) -> bool:
        row, col = cell
        return (type(row) is int and type(col) is int
                and 0 <= row < self.rows and 0 <= col < self.cols)

    def cells(self) -> Iterator[Cell]:
        for row in range(self.rows):
            for col in range(self.cols):
                yield row, col
