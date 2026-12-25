from __future__ import annotations

import logging
import re
import time
import pdfplumber
import tldextract
from typing import Union
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urljoin, urlsplit, urlunsplit
from playwright.async_api import Download
from w3lib.url import canonicalize_url


def file_age_hours(path: Union[str, Path]) -> float:
    """Вернуть число часов с последнего изменения файла."""
    return (time.time() - Path(path).stat().st_mtime) / 3600


def normalize_number(value: str) -> str:
    dash = r"[-???]"
    number = re.sub(rf"\s|{dash}", "", value)
    return number if number.isascii() and number.isdecimal() else ""


def normalize_url(url: str, hostname: str) -> str:
    if url.startswith("/"):
        url = urljoin(hostname, url)

    parts = urlsplit(canonicalize_url(url))

    if parts.scheme == "http" or not parts.scheme:
        parts = parts._replace(scheme = "https")

    return str(urlunsplit(parts))


def extract_document_text(path: str) -> str:
    logging.getLogger('pdfminer.pdffont').setLevel(logging.ERROR)

    pages: list[str] = []

    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            pages.append(page.extract_text())

    return '\n'.join(pages)


async def process_document_download(download: Download) -> str:
    """Предполагается, что документы всегда принадлежат формату PDF"""

    time_now = datetime.now().timestamp()
    filename: str = sha256(str(time_now).encode('utf-8')).hexdigest()

    with TemporaryDirectory(prefix = 'site-monitor') as temp_dir:
        file_path = str(Path(temp_dir, filename).resolve())
        await download.save_as(file_path)
        text = extract_document_text(file_path)

    return text


def host_owns_url(url: str, host: str) -> bool:
    url_host = urlsplit(url).hostname or ""

    def normalize(value: str) -> str:
        return (
            value.encode("idna")
            .decode("ascii")
            .lower()
            .removeprefix("www.")
        )

    return normalize(url_host) == normalize(host)


def top_level_domain(domain: str) -> str:
    domain = domain.encode('idna').decode('ascii').lower().removeprefix('www.')
    extracted = tldextract.extract(domain)
    return extracted.domain + '.' + extracted.suffix
