from __future__ import annotations

import re
from itertools import chain

from lxml import html as lxml_html


def find_ogrn_html(html: str) -> set[str]:
    """Вернуть кандидаты OGRN из текста HTML, включая общие регистрационные номера."""
    _INN_LABEL = r"ИНН|INN|БИН|ИИН|TIN|налоговый\s+номер|tax\s+(?:identification\s+)?(?:number|ID)"
    _OGRN_LABEL = r"ОГРНИП|ОГРН|OGRNIP|OGRN"
    _REGISTRATION_LABEL = (
        r"регистрационный\s+номер|рег\.\s*номер|reg\.(?:\s*no\.?)?"
        r"|(?:(?:business|company)\s+)?registration\s+(?:number|no\.?)"
        r"|company\s+(?:number|no\.?)"
    )
    INN = re.compile(_INN_LABEL, re.I)
    OGRN = re.compile(_OGRN_LABEL, re.I)
    REGISTRATION = re.compile(_REGISTRATION_LABEL, re.I)
    _LABEL = rf"(?:{_INN_LABEL}|{_OGRN_LABEL}|{_REGISTRATION_LABEL})"
    _SPACE = r"[ \t\u00a0\u202f]"
    _DASH = r"[-‑–—]"
    _NUMBER = (
        rf"(?:[0-9]{{1,3}}(?:{_SPACE}+[0-9]{{3}})+"
        rf"|[0-9]+(?:{_SPACE}*{_DASH}{_SPACE}*[0-9]+)*)"
    )
    REQUISITE = re.compile(
        rf"(?<!\w)(?P<label>{_LABEL}(?:\s*(?:/\s*(?:{_LABEL}|КПП)|\(\s*{_LABEL}\s*\)))*)"
        rf"(?![^\W\d])(?:\s*[:№#–—-])*\s*(?P<number>{_NUMBER})(?!\w|{_DASH}[0-9])",
        re.I,
    )
    if not html.strip():
        return set()

    try:
        # Строка уже декодирована, поэтому кодировку задаём поверх деклараций HTML.
        parser = lxml_html.HTMLParser(encoding = "utf-8")
        body = lxml_html.document_fromstring(html.encode("utf-8"), parser = parser).find("body")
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
    for match in REQUISITE.finditer(text):
        label = match["label"]
        inn = INN.search(label) is not None
        ogrn = OGRN.search(label) is not None
        number = "".join(match["number"].split())
        normalized = re.sub(r"\s|[-???]", "", number)
        if not normalized.isascii() or not normalized.isdecimal() or len(normalized) < 6:
            continue
        explicit = ogrn and not inn
        if explicit or REGISTRATION.search(label):
            found.add(number)

    return found
