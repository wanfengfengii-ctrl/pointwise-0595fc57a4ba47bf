from stencils.edition import StencilEdition
from stencils.grid import Cell, Grid
from stencils.palette import require_allowed_ink


def place_stencil(grid: Grid, stencil: StencilEdition, ink: object) -> tuple[Cell, ...]:
    if stencil.grid != grid:
        raise ValueError('stencil rows and columns must match the print run')
    require_allowed_ink(stencil.palette, ink)
    return stencil.mask
