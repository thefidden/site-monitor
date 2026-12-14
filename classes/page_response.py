from typing import NamedTuple


class GetResponse(NamedTuple):
    status_code: int
    base_url: str
    initial_url: str
    final_url: str
    html: str


class HeadResponse(NamedTuple):
    status_code: int
    base_url: str
    initial_url: str
    final_url: str
