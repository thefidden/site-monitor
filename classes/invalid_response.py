from typing import NamedTuple


class InvalidResponse(NamedTuple):
    error: bool = False
    timeout: bool = False
    external: bool = False
