from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Literal, NamedTuple

from utils import normalize_number, find_requisite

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
    fields: tuple[tuple[Literal["inn", "ogrn"], str, str], ...] = (
        ("inn", inn_trusted, "Налоговый номер"),
        ("ogrn", ogrn_trusted, "Регистрационный номер"),
    )
    sources: dict[str, dict[Requisite, list[str]]] = {"inn": {}, "ogrn": {}}
    for page in pages:
        response = page.response
        if response is None or response.status_code != 200:
            continue
        html = page.html
        for kind, _, label in fields:
            if number := find_requisite(html, kind):
                item = Requisite(kind, label, number)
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
            if kind == "inn":
                matches = {
                    item: urls for item, urls in sources["ogrn"].items()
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

    return RequisitesCheck(checks["inn"], checks["ogrn"])
