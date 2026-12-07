from typing import NamedTuple


class PageResponse(NamedTuple):
    status_code: int
    base_url: str
    url: str
    html: str
