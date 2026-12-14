from __future__ import annotations

import re
import time
from playwright.async_api import async_playwright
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
    """Проверить наличие названия компании в коде или тексте HTML.

    Регистр, двойные кавычки, пробельные символы и варианты дефиса не влияют
    на совпадение. Известные юридические формы по краям названия необязательны.
    Остальные слова должны совпадать целиком и в том же порядке.

    :param html: HTML-код страницы
    :param company_name: Название компании
    :return: Логическое значение, отражающее присутствие названия компании в HTML-коде
    """

    separator = Const.COMPANY_NAME_SEPARATOR
    dash = Const.COMPANY_NAME_DASH
    name = re.sub(separator, " ", normalize("NFC", company_name).casefold()).strip()
    name = Const.COMPANY_LEGAL_FORM_EDGES.sub("", name)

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


def find_requisite(html: str, kind: Literal["inn", "ogrn"]) -> set[str]:
    """Вернуть все номера выбранного типа и номера с общей регистрационной подписью."""
    return _find_requisite(html, kind)


def find_company_requisite(html: str, kind: Literal["inn", "ogrn"], company_name: str) -> set[str]:
    """Вернуть явно подписанные реквизиты после названия компании в том же блоке."""
    return _find_requisite(html, kind, company_name=company_name)


def _find_requisite(
        html: str, kind: Literal["inn", "ogrn"], *, company_name: str | None = None
) -> set[str]:
    if kind not in {"inn", "ogrn"}:
        raise ValueError(f"Неизвестный тип реквизита: {kind}")
    if not html.strip():
        return set()

    try:
        # Строка уже декодирована, поэтому кодировку задаём поверх деклараций HTML.
        parser = lxml_html.HTMLParser(encoding="utf-8")
        body = lxml_html.document_fromstring(html.encode("utf-8"), parser=parser).find("body")
    except etree.ParserError:
        return set()
    if body is None:
        return set()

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

    found: set[str] = set()
    text = body.text_content()
    for match in Const.REQUISITE.finditer(text):
        label = match["label"]
        inn = Const.INN.search(label) is not None
        ogrn = Const.OGRN.search(label) is not None
        number = "".join(match["number"].split())
        if len(normalize_number(number)) < 6:
            continue
        explicit = (inn and not ogrn) if kind == "inn" else (ogrn and not inn)
        if company_name is None:
            if explicit or Const.REGISTRATION.search(label):
                found.add(number)
        elif explicit:
            block_start = text.rfind("\n", 0, match.start()) + 1
            prefix = text[block_start:match.start()]
            if contains_company_name(prefix, company_name):
                found.add(number)

    return found


def contains_payment_rules(html: str) -> bool:
    """Проверить, описаны ли в HTML способы, порядок или условия оплаты.

    Учитываются, например, способы расчётов, предоплата и сроки платежа.
    Одна ссылка, заголовок раздела или кнопка оплаты сами по себе не считаются
    правилами. Содержимое внешних документов и скриптов не загружается.
    """
    if not html.strip():
        return False

    try:
        parser = lxml_html.HTMLParser(encoding="utf-8")
        body = lxml_html.document_fromstring(
            html.encode("utf-8", errors="replace"), parser=parser
        ).find("body")
    except etree.ParserError:
        return False
    if body is None:
        return False

    parts: list[str] = []
    walk = etree.iterwalk(body, events=("start", "end", "comment", "pi"))
    skipped = False

    for event, node in walk:
        tag = node.tag
        if event == "start":
            role = node.get("role")
            skipped = (
                    tag in Const.PAYMENT_IGNORED
                    or role == "navigation"
                    or node.get("itemprop") in {"review", "reviewBody"}
            )
            if not skipped and (tag in {"a", "button"} or role == "button"):
                label = " ".join(node.text_content().split())
                # Сохраняем названия способов оплаты в ссылках внутри фразы
                # и вопросы FAQ, разметка которых использует кнопку.
                if tag == "a":
                    skipped = re.fullmatch(Const.PAYMENT_METHOD, label, re.IGNORECASE) is None
                else:
                    skipped = Const.PAYMENT_HEADING.fullmatch(label) is None
            if skipped:
                walk.skip_subtree()
                continue
            if tag in Const.PAYMENT_SECTION_BREAKS:
                parts.extend((Const.PAYMENT_BOUNDARY, Const.PAYMENT_SECTION_MARK))
            elif tag in Const.PAYMENT_TITLES:
                parts.extend((Const.PAYMENT_BOUNDARY, Const.PAYMENT_TITLE_MARK))
            elif tag in Const.PAYMENT_BLOCKS:
                parts.append(Const.PAYMENT_BOUNDARY)
            if node.text:
                parts.append(node.text)
        else:
            if event == "end" and not skipped:
                if tag in Const.PAYMENT_SECTION_BREAKS:
                    parts.extend((Const.PAYMENT_BOUNDARY, Const.PAYMENT_SECTION_MARK, Const.PAYMENT_BOUNDARY))
                elif tag in Const.PAYMENT_BLOCKS or tag in Const.PAYMENT_TITLES:
                    parts.append(Const.PAYMENT_BOUNDARY)
            skipped = False
            if node.tail:
                parts.append(node.tail)

    remaining = 0
    for fragment in "".join(parts).split(Const.PAYMENT_BOUNDARY):
        if fragment.startswith(Const.PAYMENT_SECTION_MARK):
            remaining = 0
        block = " ".join(fragment.split())
        if not block:
            continue
        if fragment.startswith(Const.PAYMENT_TITLE_MARK):
            if remaining and re.fullmatch(Const.PAYMENT_METHOD, block, re.IGNORECASE):
                return True
            remaining = 0
        # Номер пункта оферты внутри предложения не завершает фразу.
        block = Const.PAYMENT_CLAUSE_NUMBER.sub("", block)
        if Const.PAYMENT_HEADING.fullmatch(block):
            remaining = 3
            continue
        title, colon, detail = block.partition(":")
        if colon and Const.PAYMENT_HEADING.fullmatch(title) and Const.PAYMENT_DETAIL.search(detail):
            return True
        if Const.PAYMENT_RULE.search(block):
            return True
        if remaining:
            remaining -= 1
            # Вопрос о способах оплаты без ответа не является правилом.
            if not block.endswith("?") and Const.PAYMENT_DETAIL.search(block):
                return True
    return False
