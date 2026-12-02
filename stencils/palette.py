def validate_palette(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError('palette must be a nonempty list of ink names')
    if any(not isinstance(ink, str) or not ink.strip() for ink in value):
        raise ValueError('each palette entry must be a nonblank ink name')
    return tuple(sorted(set(value)))


def require_allowed_ink(palette: tuple[str, ...], ink: object) -> str:
    if not isinstance(ink, str) or ink not in palette:
        raise ValueError('ink is not allowed by the stencil palette')
    return ink
