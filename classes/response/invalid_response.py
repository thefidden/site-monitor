from typing import Literal, NamedTuple


class InvalidResponse(NamedTuple):
    reason: Literal['error', 'timeout', 'external', 'blacklisted']
    final_url: str = ''
    detail: str = ''
