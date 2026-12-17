from __future__ import annotations

import re
from html import unescape
from unicodedata import normalize

from lxml import html as lxml_html


def contains_company_name_html(html: str, company_name: str) -> bool:
    """Проверить наличие названия компании в коде или тексте HTML.

    Регистр, двойные кавычки, пробельные символы и варианты дефиса не влияют
    на совпадение. Известные юридические формы по краям названия необязательны.
    Остальные слова должны совпадать целиком и в том же порядке.

    :param html: HTML-код страницы
    :param company_name: Название компании
    :return: Логическое значение, отражающее присутствие названия компании в HTML-коде
    """

    COMPANY_NAME_SEPARATOR = r'[\s"«»„“”‟]+'
    COMPANY_NAME_DASH = r"[-‐‑‒–—−]"
    _COMPANY_FORM_SEPARATOR = rf"(?: *[,:] *| *{COMPANY_NAME_DASH} *| +)"
    _COMPANY_FORM = (
        r"(?:общество|товарищество) с (?:ограниченной|дополнительной) ответственностью|"
        r"(?:(?:публичное|непубличное|открытое|закрытое) )?акционерное общество|"
        r"индивидуальный предприниматель|автономная некоммерческая организация|"
        r"limited liability (?:company|partnership)|joint[ -]stock company|"
        r"тоо|ооо|осоо|ип|оао|зао|пао|нао|ао|одо|чп|нко|ано|кфх|гуп|муп|фгуп|"
        r"l\.?l\.?c|l\.?l\.?p"
    )
    _COMPANY_SUFFIX_FORM = (
        r"company limited|(?:private |public )?limited(?: company)?|ltd|plc|"
        r"inc(?:orporated)?|corp(?:oration)?|co|gmbh|"
        r"f\.?z\.?[ec]|ф\.?з\.?е"
    )
    _COMPANY_PREFIX_LABEL = rf"(?:{_COMPANY_FORM})\.?"
    _COMPANY_SUFFIX_LABEL = rf"(?:{_COMPANY_FORM}|{_COMPANY_SUFFIX_FORM})\.?"
    COMPANY_LEGAL_FORM_EDGES = re.compile(
        rf"^(?:(?:{_COMPANY_PREFIX_LABEL}|\({_COMPANY_PREFIX_LABEL}\))"
        rf"(?:{_COMPANY_FORM_SEPARATOR}|$))+"
        rf"|(?:(?:{_COMPANY_FORM_SEPARATOR}|^)"
        rf"(?:{_COMPANY_SUFFIX_LABEL}|\({_COMPANY_SUFFIX_LABEL}\)))+$"
    )

    separator = COMPANY_NAME_SEPARATOR
    dash = COMPANY_NAME_DASH
    name = re.sub(separator, " ", normalize("NFC", company_name).casefold()).strip()
    name = COMPANY_LEGAL_FORM_EDGES.sub("", name)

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
        parser = lxml_html.HTMLParser(encoding = "utf-8")
        document = lxml_html.fromstring(html.encode("utf-8"), parser = parser)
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
