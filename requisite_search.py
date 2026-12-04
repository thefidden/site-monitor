import re
from itertools import chain
from typing import Literal

from lxml import etree, html as lxml_html

__all__ = ["find_requisite"]

_INN_LABEL = r"ИНН|INN|БИН|ИИН|TIN|налоговый\s+номер|tax\s+(?:identification\s+)?(?:number|ID)"
_OGRN_LABEL = r"ОГРНИП|ОГРН|OGRNIP|OGRN"
_REGISTRATION_LABEL = (
    r"регистрационный\s+номер|рег\.\s*номер|reg\.(?:\s*no\.?)?"
    r"|(?:(?:business|company)\s+)?registration\s+(?:number|no\.?)"
    r"|company\s+(?:number|no\.?)"
)
_INN = re.compile(_INN_LABEL, re.I)
_OGRN = re.compile(_OGRN_LABEL, re.I)
_LABEL = rf"(?:{_INN_LABEL}|{_OGRN_LABEL}|{_REGISTRATION_LABEL})"
_SPACE = r"[ \t\u00a0\u202f]"
_DASH = r"[-‑–—]"
_NUMBER = (
    rf"(?:[0-9]{{1,3}}(?:{_SPACE}+[0-9]{{3}})+"
    rf"|[0-9]+(?:{_SPACE}*{_DASH}{_SPACE}*[0-9]+)*)"
)
_REQUISITE = re.compile(
    rf"(?<!\w)(?P<label>{_LABEL}(?:\s*(?:/\s*(?:{_LABEL}|КПП)|\(\s*{_LABEL}\s*\)))*)"
    rf"(?![^\W\d])(?:\s*[:№#–—-])*\s*(?P<number>{_NUMBER})(?!\w|{_DASH}[0-9])",
    re.I,
)


def find_requisite(html: str, kind: Literal["INN", "OGRN"]) -> str:
    """Вернуть первый реквизит выбранного типа или пустую строку.

    ИНН включает БИН и TIN. Для ОГРН берётся регистрационный номер,
    если явного ОГРН нет. Ведущие нули и дефисы сохраняются.
    """
    if kind not in {"INN", "OGRN"}:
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
    for match in _REQUISITE.finditer(body.text_content()):
        label = match["label"]
        inn = _INN.search(label) is not None
        ogrn = _OGRN.search(label) is not None
        number = "".join(match["number"].split())
        if sum(digit.isdecimal() for digit in number) < 6 or (inn and ogrn):
            continue
        if kind == "INN" and inn:
            return number
        if kind == "OGRN" and not inn:
            if ogrn:
                return number
            registration = registration or number

    return registration
