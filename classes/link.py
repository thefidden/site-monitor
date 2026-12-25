from __future__ import annotations

from typing import Optional, Union
from functools import cached_property
from hashlib import sha256
from typing import TYPE_CHECKING, Literal
from urllib.parse import urljoin, urlsplit, urlunsplit
from w3lib.url import canonicalize_url

from classes.response.download_response import DownloadResponse
from classes.response.invalid_response import InvalidResponse
from classes.response.page_response import PageResponse
from const import *
from utils.get_page import get
from utils.read_page import read
from utils.url_blacklist import is_blacklisted

if TYPE_CHECKING:
    from classes.host import Host
    from classes.page import Page
    from classes.download import Download


class Link:
    """
    Класс `Link` создается на этапе обнаружения ссылки на странице, когда
    еще неизвестно, чем является данная ссылка: страницей или документом, который
    скачивается автоматически при переходе по ссылке
    """

    def __init__(self, url: str, host: Host) -> None:
        self.url = url
        self.host = host

    async def get(self) -> tuple[
        'Link',
        Union[PageResponse, DownloadResponse, InvalidResponse],
        Literal['Success', 'Failure']
    ]:
        from classes.download import Download
        from classes.page import Page

        if self.is_external:
            return self, InvalidResponse(reason = 'external'), 'Failure'

        response: \
            Union[PageResponse, DownloadResponse, InvalidResponse] \
            = await get(self.url, self.host.hostname)

        if isinstance(response, InvalidResponse):
            return self, response, 'Failure'

        descendant = \
            Page(self.url, self.host) if isinstance(response, PageResponse) \
                else Download(self.url, self.host)

        descendant.save(response)
        return descendant, response, 'Success'

    def read(self) -> tuple[
        'Link',
        Optional[Union[PageResponse, DownloadResponse, InvalidResponse]],
        Literal['Success', 'Failure']
    ]:
        from classes.download import Download
        from classes.page import Page

        if self.is_external:
            return self, InvalidResponse(reason = 'external'), 'Failure'

        response: \
            Optional[Union[PageResponse, DownloadResponse, InvalidResponse]] \
            = read(self.url, self.host.hostname)

        if response is None or isinstance(response, InvalidResponse):
            return self, response, 'Failure'

        descendant = \
            Page(self.url, self.host) if isinstance(response, PageResponse) \
                else Download(self.url, self.host)

        return descendant, response, 'Success'

    @cached_property
    def is_external(self) -> bool:
        return not self.host.owns_url(self.url)

    @cached_property
    def is_internal(self) -> bool:
        return not self.is_external

    @property
    def is_page(self) -> bool:
        from classes.page import Page

        page_or_download, _, _ = self.read()
        return isinstance(page_or_download, Page)

    @property
    def is_download(self) -> bool:
        from classes.download import Download

        page_or_download, _, _ = self.read()
        return isinstance(page_or_download, Download)

    @property
    def is_blacklisted(self) -> bool:
        return is_blacklisted(self.url)

    def _normalize_url(self) -> None:
        if self.url.startswith("/"):
            self.url = urljoin(f"https://{self.host.hostname}/", self.url)

        parts = urlsplit(canonicalize_url(self.url))

        if parts.scheme == "http":
            parts = parts._replace(scheme = "https")

        self.url = str(urlunsplit(parts))

    @property
    def _response_path(self) -> str:
        url_hash = sha256(self.url.encode("utf-8")).hexdigest()
        path = Path("response", self.host.hostname, f"{url_hash}.json")
        return str(path.resolve())

    def __eq__(self, other: object) -> bool:
        return (
                isinstance(other, Link)
                and self.url == other.url
                and self.host == other.host
        )

    def __str__(self) -> str:
        return self.url

    def __hash__(self) -> int:
        return hash(self.url)
