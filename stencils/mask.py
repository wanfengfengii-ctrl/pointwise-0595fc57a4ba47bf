from stencils.grid import Cell, Grid, parse_cell


def validate_mask(grid: Grid, value: object) -> tuple[Cell, ...]:
    if not isinstance(value, list):
        raise ValueError('mask must be a list of cells')
    cells = set()
    for raw_cell in value:
        cell = parse_cell(raw_cell)
        if not grid.contains(cell):
            raise ValueError(f'mask cell {cell} is outside the stencil grid')
        cells.add(cell)
    return tuple(sorted(cells))
