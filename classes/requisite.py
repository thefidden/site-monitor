from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Literal, NamedTuple

from requisite_search import find_requisite
from utils import normalize_number

if TYPE_CHECKING:
    from classes.page import Page


class Requisite(NamedTuple):
    kind: str
    label: str
    number: str


class RequisiteCheck(NamedTuple):
    expected: str
    status: str
    found: dict[Requisite, list[str]]
    matches: dict[Requisite, list[str]]


class RequisitesCheck(NamedTuple):
    inn: RequisiteCheck
    ogrn: RequisiteCheck


def check_requisites(pages: Iterable[Page], inn_trusted: str, ogrn_trusted: str) -> RequisitesCheck:
    """Сверить реквизиты загруженных страниц с данными CSV."""
    fields: tuple[tuple[Literal["INN", "OGRN"], str, str], ...] = (
        ("INN", inn_trusted, "Налоговый номер"),
        ("OGRN", ogrn_trusted, "Регистрационный номер"),
    )
    sources: dict[str, dict[Requisite, list[str]]] = {"INN": {}, "OGRN": {}}
    for page in pages:
        response = page.response
        if response is None or response.status_code != 200:
            continue
        html = page.html
        for kind, _, label in fields:
            if number := find_requisite(html, kind):
                item = Requisite(kind.lower(), label, number)
                sources[kind].setdefault(item, []).append(response.url)

    checks: dict[str, RequisiteCheck] = {}
    for kind, trusted, _ in fields:
        expected = normalize_number(trusted)
        found = sources[kind].copy()
        matches = {
            item: urls for item, urls in found.items()
            if expected and normalize_number(item.number) == expected
        }
        if not expected:
            status = "Нет номера в CSV"
        elif matches:
            status = "Совпадает"
        else:
            if kind == "INN":
                matches = {
                    item: urls for item, urls in sources["OGRN"].items()
                    if normalize_number(item.number) == expected
                }
                found.update(matches)
            if matches:
                status = "Совпадает только как регистрационный номер"
            elif found:
                status = "Не совпадает"
            else:
                status = "Не найдено в проверенных страницах"

        checks[kind] = RequisiteCheck(trusted, status, found, matches)

    return RequisitesCheck(checks["INN"], checks["OGRN"])
