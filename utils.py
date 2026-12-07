from __future__ import annotations

import re
import time
from html import unescape
from itertools import chain
from pathlib import Path
from typing import Literal
from unicodedata import normalize
from urllib.parse import urljoin, urlsplit, urlunsplit

from lxml import etree, html as lxml_html
from w3lib.url import canonicalize_url

from classes.const import Const


def file_age_hours(path: str | Path) -> float:
    """Вернуть число часов с последнего изменения файла."""
    return (time.time() - Path(path).stat().st_mtime) / 3600


def normalize_number(value: str) -> str:
    number = re.sub(rf"\s|{Const.DASH}", "", value)
    return number if number.isascii() and number.isdecimal() else ""


def normalize_url(url: str, hostname: str) -> str:
    if url.startswith("/"):
        url = urljoin(hostname, url)

    parts = urlsplit(canonicalize_url(url))

    if parts.scheme == "http" or not parts.scheme:
        parts = parts._replace(scheme="https")

    return str(urlunsplit(parts))


def contains_company_name(html: str, company_name: str) -> bool:
    """Проверить наличие полного названия компании в коде или тексте HTML.

    Регистр, двойные кавычки, пробельные символы и варианты дефиса не влияют
    на совпадение. Все слова названия, включая правовую форму, обязательны.

    :param html: HTML-код страницы
    :param company_name: Название компании
    :return: Логическое значение, отражающее присутствие названия компании в HTML-коде
    """

    separator = r'[\s"«»„“”‟]+'
    dash = r"[-‐‑‒–—−]"
    name = re.sub(separator, " ", normalize("NFC", company_name).casefold()).strip()

    if not name or not html.strip():
        return False

    parts = re.split(rf"( *{dash} *| )", name)
    pattern_parts: list[str] = []
    anchor = ""

    for part in parts:
        if part == " ":
            pattern_parts.append(separator)
        elif re.fullmatch(rf" *{dash} *", part):
            pattern_parts.append(rf"\s*{dash}\s*")
        else:
            pattern_parts.append(re.escape(part))
            if len(part) > len(anchor):
                anchor = part

    pattern = re.compile(rf"(?<!\w){''.join(pattern_parts)}(?!\w)")

    source = normalize("NFC", unescape(html)).casefold()
    if anchor in source and pattern.search(source):
        return True

    # Название может быть разбито встроенными тегами, например <strong>.
    if "<" not in html:
        return False
    try:
        parser = lxml_html.HTMLParser(encoding="utf-8")
        document = lxml_html.fromstring(html.encode("utf-8"), parser=parser)
    except etree.ParserError:
        return False

    for node in document.xpath(".//script | .//style | .//template"):
        node.drop_tree()

    # Сохраняем разрыв между блоками, чтобы не склеивать разные фразы.
    for node in document.iter(
            "address", "article", "aside", "blockquote", "dd", "div", "dl", "dt",
            "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "li", "main",
            "nav", "ol", "p", "section", "table", "td", "th", "title", "ul",
    ):
        node.text = "\ufffc" + (node.text or "")
        node.tail = "\ufffc" + (node.tail or "")
    for node in document.iter("br"):
        node.tail = " " + (node.tail or "")

    content = normalize("NFC", document.text_content()).casefold()
    return anchor in content and pattern.search(content) is not None


def find_requisite(html: str, kind: Literal["inn", "ogrn"]) -> str:
    """Вернуть первый реквизит выбранного типа или пустую строку.

    ИНН включает БИН и TIN. Для ОГРН берётся регистрационный номер,
    если явного ОГРН нет. Ведущие нули и дефисы сохраняются.
    """

    if kind not in {"inn", "ogrn"}:
        raise ValueError(f"Неизвестный тип реквизита: {kind}")
    if not html.strip():
        return ""

    try:
        # Строка уже декодирована, поэтому кодировку задаём поверх деклараций HTML.
        parser = lxml_html.HTMLParser(encoding="utf-8")
        body = lxml_html.document_fromstring(html.encode("utf-8"), parser=parser).find("body")
    except etree.ParserError:
        return ""
    if body is None:
        return ""

    for node in body.xpath(".//script | .//style | .//template | .//noscript | .//svg"):
        node.drop_tree()

    blocks = body.iter(
        "address", "article", "br", "dd", "div", "dt", "footer", "header",
        "h1", "h2", "h3", "h4", "h5", "h6", "li", "p", "section", "td", "th", "tr",
    )
    # В колонке flex-col соседние span могут содержать ИНН и почтовый индекс.
    column_items = body.xpath(
        ".//*[@class and contains(concat(' ', normalize-space(@class), ' '), ' flex-col ')]/*"
    )
    for node in chain(blocks, column_items):
        node.text = "\n" + (node.text or "")
        node.tail = "\n" + (node.tail or "")

    registration = ""
    for match in Const._REQUISITE.finditer(body.text_content()):
        label = match["label"]
        inn = Const._INN.search(label) is not None
        ogrn = Const._OGRN.search(label) is not None
        number = "".join(match["number"].split())
        if sum(digit.isdecimal() for digit in number) < 6 or (inn and ogrn):
            continue
        if kind == "inn" and inn:
            return number
        if kind == "ogrn" and not inn:
            if ogrn:
                return number
            registration = registration or number

    return registration