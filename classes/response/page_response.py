from typing import NamedTuple


class PageResponse(NamedTuple):
    status_code: int
    ok: bool
    base_url: str
    initial_url: str
    final_url: str
    html: str
    headers: dict[str, str] = ''
