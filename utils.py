from __future__ import annotations

import re
from typing import TYPE_CHECKING
from urllib.parse import urljoin, urlsplit, urlunsplit

from w3lib.url import canonicalize_url

if TYPE_CHECKING:
    from classes.requisite import RequisitesCheck


DASH = r"[-‑–—]"


def normalize_number(value: str) -> str:
    number = re.sub(rf"\s|{DASH}", "", value)
    return number if number.isascii() and number.isdecimal() else ""


def normalize_url(url: str, hostname: str) -> str:
    if url.startswith("/"):
        url = urljoin(hostname, url)

    parts = urlsplit(canonicalize_url(url))

    if parts.scheme == "http" or not parts.scheme:
        parts = parts._replace(scheme="https")

    return str(urlunsplit(parts))


def print_requisites(hostname: str, check: RequisitesCheck) -> None:
    print(hostname)

    for label, field in (("ИНН", check.inn), ("ОГРН", check.ogrn)):
        print(f"  {label} [{field.expected or '—'}]: {field.status}")
        evidence = field.found if field.status == "Не совпадает" else field.matches

        for item, pages in evidence.items():
            print(f"    {item.label} {item.number} — {pages[0]}")

    if check.inn.status == check.ogrn.status == "Совпадает":
        inn_pages = {page for pages in check.inn.matches.values() for page in pages}
        ogrn_pages = {page for pages in check.ogrn.matches.values() for page in pages}

        if common := inn_pages & ogrn_pages:
            print(f"  Оба номера на одной странице: {min(common)}")
        else:
            print("  Оба номера найдены только на разных страницах")
