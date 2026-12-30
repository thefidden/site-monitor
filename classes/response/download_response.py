from typing import NamedTuple


class DownloadResponse(NamedTuple):
    initial_url: str
    final_url: str
    text: str
