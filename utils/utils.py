from __future__ import annotations

import logging
import re
import time
from datetime import datetime
from hashlib import sha256
from html import unescape
from itertools import chain
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from unicodedata import normalize
from urllib.parse import urljoin, urlsplit, urlunsplit

import pdfplumber
from lxml import etree, html as lxml_html
from playwright.async_api import Download
from w3lib.url import canonicalize_url

from classes.const import Const


def file_age_hours(path: str | Path) -> float:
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


def read_url_blacklist() -> set[str]:
    return {
        line.strip()
        for line in Path(Const.BASE_DIR, 'url_blacklist.txt')
        .read_text(encoding = 'utf-8')
        .strip()
        .splitlines()
        if line.strip()
    }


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


def find_inn_text(text: str) -> set[str]:
    """Вернуть кандидаты ИНН из извлечённого текста документа.

    Ищет номера после подписей ИНН, INN, БИН, ИИН, TIN и налогового
    или регистрационного номера, включая иностранные реквизиты.
    Использует только переданный текст. Возвращает все найденные
    подписанные номера, в том числе номера разных организаций.

    Сохраняет ведущие нули и дефисы, убирает пробелы между группами цифр,
    приводит варианты дефисов к "-". Допускает перенос строки после
    подписи и внутри номера с дефисами. Номера должны содержать минимум
    шесть цифр. Контрольные суммы не проверяются, поскольку результат
    содержит кандидаты, включая иностранные регистрационные номера.
    Возвращает пустое множество при отсутствии кандидатов.
    """
    dash_characters = "-‐‑‒–—−"
    text = normalize("NFC", text).translate(
        str.maketrans({character: "-" for character in dash_characters})
    )
    text = text.replace("\u00ad", "").replace("\u200b", "")
    horizontal_space = r"[ \t\u00a0\u202f]"
    label = (
        r"ИНН|INN|БИН|ИИН|TIN|налоговый\s+номер|"
        r"tax\s+(?:identification\s+|payer\s+)?(?:number|ID)|"
        r"регистрационный\s+номер|рег\.\s*номер|reg\.(?:\s*no\.?)?|"
        r"(?:(?:business|company)\s+)?registration\s+(?:number|no\.?)|"
        r"company\s+(?:number|no\.?)|CR\s+No\.?"
    )
    # Пробелы разделяют короткие группы цифр. Произвольные переводы строк
    # допускаются вокруг дефисов, чтобы не склеивать номер с номером страницы.
    digits = rf"(?:[0-9]{{1,3}}(?:{horizontal_space}+[0-9]{{1,3}})+|[0-9]+)"
    number = rf"{digits}(?:\s*-\s*{digits})*"
    pattern = re.compile(
        rf"(?<!\w)(?:{label})(?![^\W\d])"
        rf"(?:\s*(?:/\s*(?:КПП|KPP)|\(\s*(?:КПП|KPP)\s*\)))?"
        rf"[\s:№#=-]*(?P<number>{number})"
        rf"(?!\w|{horizontal_space}*-)",
        re.I,
    )
    found: set[str] = set()
    for match in pattern.finditer(text):
        candidate = re.sub(r"\s+", "", match["number"])
        if sum(character.isdigit() for character in candidate) >= 6:
            found.add(candidate)

    return found


def find_ogrn_text(text: str) -> set[str]:
    """Вернуть кандидаты ОГРН из извлечённого текста документа.

    Ищет номера после ОГРН, ОГРНИП, OGRN, OGRNIP и общих подписей
    регистрационного номера компании. Как и поиск в HTML, включает
    иностранные регистрационные номера в кандидаты: общая подпись
    не позволяет однозначно определить тип реквизита.

    Использует только text. Сохраняет ведущие нули и дефисы, приводит
    разные виды дефисов к "-", удаляет пробелы между группами цифр.
    Учитывает перенос после подписи и вокруг дефиса внутри номера.
    Не объединяет отдельные числовые строки, чтобы номер страницы
    документа не становился частью реквизита.

    Минимум шесть цифр соответствует существующему поиску в HTML.
    Контрольные суммы не проверяются. Возвращает множество строк,
    включая разные найденные номера, или пустое множество.
    """
    dash_characters = "-‐‑‒–—−"
    text = normalize("NFC", text).translate(
        str.maketrans({character: "-" for character in dash_characters})
    )
    text = text.replace("\u00ad", "").replace("\u200b", "")
    horizontal_space = r"[ \t\u00a0\u202f]"
    label = (
        r"ОГРНИП|ОГРН|OGRNIP|OGRN|"
        r"регистрационный\s+номер|рег\.\s*номер|reg\.(?:\s*no\.?)?|"
        r"(?:(?:business|company)\s+)?registration\s+(?:number|no\.?)|"
        r"company\s+(?:number|no\.?)|CR\s+No\.?"
    )
    digits = rf"(?:[0-9]{{1,3}}(?:{horizontal_space}+[0-9]{{1,3}})+|[0-9]+)"
    number = rf"{digits}(?:\s*-\s*{digits})*"
    pattern = re.compile(
        rf"(?<!\w)(?:{label})(?![^\W\d])"
        rf"[\s:№#=-]*(?P<number>{number})"
        rf"(?!\w|{horizontal_space}*-|{horizontal_space}+[0-9])",
        re.I,
    )
    found: set[str] = set()
    for match in pattern.finditer(text):
        candidate = re.sub(r"\s+", "", match["number"])
        if sum(character.isdigit() for character in candidate) >= 6:
            found.add(candidate)
    return found


def find_requisite_html(html: str, kind: Literal["inn", "ogrn"]) -> set[str]:
    """Вернуть все номера выбранного типа и номера с общей регистрационной подписью."""
    return _find_requisite_html(html, kind)


def find_company_requisite_html(html: str, kind: Literal["inn", "ogrn"], company_name: str) -> set[str]:
    """Вернуть явно подписанные реквизиты после названия компании в том же блоке."""
    return _find_requisite_html(html, kind, company_name = company_name)


def _find_requisite_html(
        html: str, kind: Literal["inn", "ogrn"], *, company_name: str | None = None
) -> set[str]:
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
    if kind not in {"inn", "ogrn"}:
        raise ValueError(f"Неизвестный тип реквизита: {kind}")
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
        if len(normalize_number(number)) < 6:
            continue
        explicit = (inn and not ogrn) if kind == "inn" else (ogrn and not inn)
        if company_name is None:
            if explicit or REGISTRATION.search(label):
                found.add(number)
        elif explicit:
            block_start = text.rfind("\n", 0, match.start()) + 1
            prefix = text[block_start:match.start()]
            if contains_company_name_html(prefix, company_name):
                found.add(number)

    return found


def contains_user_agreement_text(text: str) -> bool:
    """Определить, содержит ли текст документа пользовательское соглашение.

    Ищет русские и английские заголовки и вводные формулировки соглашения,
    затем проверяет содержание условий: принятие, доступ и аккаунт,
    обязанности пользователя, ответственность. Одного упоминания названия
    или ссылки на соглашение недостаточно. Оферта учитывается, если она
    устанавливает правила доступа и обязанности пользователя сервиса.

    Использует только text. Учитывает переносы строк и слов при извлечении
    из PDF, пробельные и невидимые символы, двуязычные заголовки.
    Может найти соглашение внутри сборника документов. Не восстанавливает
    отсутствующий текст и исходное расположение колонок. Возвращает bool.
    """
    if not text.strip():
        return False

    text = normalize("NFKC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\u00ad[ \t]*\n[ \t]*", "", text)
    text = text.replace("\u00ad", "").replace("\u200b", "").replace("\ufeff", "")
    text = text.replace("\x00", " ")
    # В PDF слово в заголовке может быть перенесено с дефисом.
    text = re.sub(r"(?<=[^\W\d_])-[ \t]*\n[ \t]*(?=[^\W\d_])", "", text)
    text = text.casefold()
    text = "\n".join(" ".join(line.split()) for line in text.splitlines())

    agreement = (
        r"пользовательское\s+соглашение|"
        r"(?:условия|правила)\s+(?:использования|пользования|предоставления услуг)|"
        r"условия\s+обслуживания|лицензионное\s+соглашение\s+конечного\s+пользователя|"
        r"(?:end[- ]?user\s+(?:licen[cs]e\s+)?|user\s+)agreement|"
        r"terms\s+(?:of\s+(?:use|service)|(?:and|&)\s+conditions)|eula"
    )
    heading = re.compile(
        rf"(?m)^[ \t]*(?:\d+(?:\.\d+)*[.)]?[ \t]+)?(?:{agreement})\b"
    )
    introduction = re.compile(
        rf"\b(?:настоящее|настоящие|this|these)\s+(?:{agreement})\b"
        r"[^.!?]{0,240}\b(?:регулиру\w*|определя\w*|устанавлива\w*|"
        r"является\s+публичной\s+офертой|governs?|sets?\s+out|appl(?:y|ies))\b"
    )
    offer = re.compile(
        r"(?m)^[ \t]*(?:\d+(?:\.\d+)*[.)]?[ \t]+)?"
        r"(?:публичная\s+оферта|договор\s+(?:публичной\s+)?оферты|public\s+offer)\b"
    )
    other_document = re.compile(
        r"(?m)^[ \t]*(?:политика\s+(?:конфиденциальности|возврат\w*|оплаты|"
        r"обработки\s+персональных\s+данных)|privacy\s+policy|refund\s+policy|"
        r"cookie\s+policy|согласие\s+на\s+обработку\s+персональных\s+данных)\b"
    )
    clause_patterns = (
        r"\b(?:акцепт\w*|принятие\s+условий|"
        r"принима\w+\s+(?:(?:его|ее|эти|настоящие)\s+)?условия|"
        r"соглас\w+\s+с\s+условиями|вы\s+соглашаетесь|"
        r"you\s+(?:agree|accept)|acceptance\s+of\s+(?:these|the)\s+terms)\b",
        r"\b(?:доступ\s+к\s+(?:сайту|сервису|платформе|функционалу)|"
        r"регистраци\w*[^.!?]{0,60}(?:аккаунт\w*|уч[её]тн\w*\s+запис\w*)|"
        r"использовани\w*\s+личн\w*\s+кабинет\w*|"
        r"access(?:ing)?\s+(?:to\s+)?(?:this|the|our)\s+(?:site|website|service|platform)|"
        r"(?:create|creating|register|registering)\s+(?:an?|your)\s+account|"
        r"account\s+registration)\b",
        r"\b(?:(?:пользователь|клиент)\s+(?:обязан|обязуется|не\s+вправе|вправе)|"
        r"пользователю\s+запрещается|права\s+и\s+обязанности\s+пользователя|"
        r"вы\s+обязаны|you\s+(?:must|may\s+not|agree\s+not\s+to|are\s+responsible\s+for)|"
        r"prohibited\s+(?:activities|conduct|use)|user\s+obligations)\b",
        r"\b(?:ограничение\s+ответственности|нес[её]т\s+ответственности|"
        r"(?:разрешение|урегулирование)\s+споров|прекращение\s+действия\s+соглашения|"
        r"limitation\s+of\s+liability|(?:is|are)\s+not\s+liable|"
        r"dispute\s+resolution|terminate\s+(?:your|the)\s+account)\b",
    )

    def contains_conditions(start: int, *, is_offer: bool, minimum_clauses: int = 2) -> bool:
        """Проверить условия после начала соглашения до следующего документа."""
        end = other_document.search(text, start)
        content = " ".join(text[start:end.start() if end else len(text)].split())
        acceptance, access, obligations, liability = (
            bool(re.search(pattern, content)) for pattern in clause_patterns
        )
        if is_offer:
            return acceptance and access and obligations
        return sum((acceptance, access, obligations, liability)) >= minimum_clauses

    for match in introduction.finditer(text):
        if contains_conditions(match.start(), is_offer=False, minimum_clauses=1):
            return True
    for match in heading.finditer(text):
        # Пропускаем отрицания и ссылки, стоящие сразу после названия.
        following = text[match.end():match.end() + 120]
        if re.match(
            r"\s*(?:отсутствует|не\s+(?:является|предоставлено)|"
            r"(?:доступно|размещено)\s+по\s+ссылке|см\.|"
            r"is\s+(?:not\s+available|available\s+at))(?!\w)",
            following,
        ):
            continue
        if contains_conditions(match.start(), is_offer=False):
            return True
    return any(contains_conditions(match.start(), is_offer=True) for match in offer.finditer(text))


def contains_user_agreement_html(html: str) -> bool:
    """Определить, есть ли в HTML текст условий использования сайта или сервиса.

    Ищет заголовок или вводный абзац соглашения и проверяет наличие самих
    условий. Распознаёт русские и английские формулировки, в том числе раздел
    соглашения внутри другой страницы и оферту, регулирующую использование
    сервиса. Ссылки, упоминания и политики конфиденциальности сами по себе
    не считаются соглашением. Функция не загружает внешнее содержимое.
    """
    if not html.strip():
        return False

    agreement = (
        r"пользовательское соглашение|лицензионное соглашение конечного пользователя|"
        r"(?:условия|правила) (?:использования|пользования|предоставления услуг)|"
        r"условия обслуживания|(?:(?:end[- ]user|user) (?:licen[cs]e )?|licen[cs]e )agreement|"
        r"terms (?:of (?:use|service)|(?:and|&) conditions)"
    )
    numbering = r"(?:\d+(?:\.\d+)*[.)]?\s+)?"
    agreement_heading = re.compile(rf"^{numbering}(?:{agreement})\b", re.I)
    offer_heading = re.compile(
        rf"^{numbering}(?:публичная оферта|договор (?:публичной )?оферты|public offer)\b", re.I
    )
    introduction = re.compile(
        rf"^{numbering}(?:настоящее|настоящие|this|these) (?:{agreement})\b"
        r"[^.!?]{0,160}\b(?:регулиру\w+|определя\w+|устанавлива\w+|"
        r"является публичной офертой|governs?|sets? out|appl(?:y|ies))\b",
        re.I,
    )
    clause_patterns = (
        # Принятие условий.
        r"\b(?:принима\w+ (?:его |эти |настоящие )?условия|соглас\w+ с условиями|"
        r"акцепт\w* (?:настоящ\w+ )?(?:оферт\w+|соглашени\w+)|"
        r"вы соглашаетесь|you agree to|you accept|acceptance of (?:these|the) terms)\b",
        # Доступ к сервису, регистрация и использование учётной записи.
        r"\b(?:доступ к (?:сайту|сервису|платформе|функционалу)|"
        r"регистраци\w+ (?:и |уч[её]тн\w* )?(?:аккаунт\w*|запис\w*)|"
        r"использование (?:сайта|сервиса|платформы) не требует|"
        r"access(?:ing)? (?:to )?(?:this|the|our) (?:site|website|service|platform)|"
        r"creat(?:e|ing) an account|account registration)\b",
        # Правила поведения, обязанности и ограничения для пользователя.
        r"\b(?:пользователь (?:обязан|обязуется|не вправе|вправе)|"
        r"пользователю запрещается|вы обязаны|права и обязанности (?:пользователя|сторон)|"
        r"you (?:must|may not|agree not to|are responsible for)|"
        r"prohibited (?:activities|conduct|use)|user obligations)\b",
        # Ответственность, споры и прекращение обслуживания.
        r"\b(?:ограничение ответственности|нес[её]т ответственности|"
        r"(?:разрешение|урегулирование) споров|прекращение действия соглашения|"
        r"limitation of liability|(?:is|are) not liable|dispute resolution|"
        r"terminate (?:your|the) account)\b",
    )
    parser = lxml_html.HTMLParser(encoding = "utf-8")
    try:
        document = lxml_html.document_fromstring(
            html.encode("utf-8", errors = "replace"), parser = parser
        )
    except etree.ParserError:
        return False
    body = document.find("body")
    if body is None:
        return False

    # Исключаем меню и ссылки из поиска заголовка. Текст открываемых
    # разделов и диалогов учитывается, если он присутствует в HTML.
    for node in body.xpath(
            ".//script | .//style | .//template | .//noscript | .//svg |"
            " .//nav | .//*[@role='navigation'] | .//button"
    ):
        node.drop_tree()

    blocks = (
        "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt",
        "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "li", "main",
        "p", "section", "summary", "td", "th", "tr",
    )
    boundary = "\u2029"
    for node in body.iter(*blocks):
        node.text = boundary + (node.text or "")
        node.tail = boundary + (node.tail or "")

    text = body.text_content()
    # Удаляем ссылки только для поиска начала соглашения, чтобы сохранить
    # слова и фразы из ссылок внутри самих условий.
    for node in body.xpath(".//a[@href]"):
        node.drop_tree()
    candidates = (" ".join(block.split()) for block in body.text_content().split(boundary))
    title = " ".join(document.findtext("head/title", "").split())
    has_agreement = bool(agreement_heading.match(title))
    has_offer = bool(offer_heading.match(title))
    has_introduction = False
    for candidate in candidates:
        # Заголовок может находиться в обычном div или p.
        if introduction.match(candidate):
            has_introduction = True
            break
        if len(candidate) <= 120:
            has_agreement = has_agreement or bool(agreement_heading.match(candidate))
            has_offer = has_offer or bool(offer_heading.match(candidate))

    if not (has_agreement or has_introduction or has_offer):
        return False

    content = " ".join(text.split())
    acceptance, service_access, user_conduct, liability = (
        bool(re.search(pattern, content, re.I)) for pattern in clause_patterns
    )
    if has_agreement or has_introduction:
        return sum((has_introduction, acceptance, service_access, user_conduct, liability)) >= 2

    # Оферта может одновременно устанавливать правила пользования
    # платформой. Описания продажи или оплаты для этого недостаточно.
    return service_access and user_conduct


def contains_payment_rules_text(text: str) -> bool:
    """Определить, содержит ли текст документа правила оплаты.

    Ищет способы, сроки и валюту оплаты, предоплату, списание кредитов,
    условия платежей и комиссий. Заголовок, ссылка на правила, упоминание
    обработки платёжных данных или одного возврата сами по себе не считаются
    правилами оплаты. Поддерживает русский и английский текст, переносы
    строк и распространённые артефакты извлечения текста из PDF.
    """
    if not text.strip():
        return False

    text = normalize("NFKC", text).casefold()
    text = re.sub(r"\u00ad[ \t]*\r?\n[ \t]*", "", text)
    text = text.replace("\u00ad", "").replace("\u200b", "").replace("\ufeff", "").replace("\x00", " ")
    text = re.sub(r"(?<=[^\W\d_])-[ \t]*\r?\n[ \t]*(?=[^\W\d_])", "", text)
    text = " ".join(text.split())

    # Ограничиваем контекст одним предложением, чтобы случайные упоминания
    # оплаты и карты в разных частях документа не превращались в правило.
    sentence = r"[^.!?;]{0,100}"
    method = (
        r"(?:банковск\w*\s+карт\w*|карт(?:ой|ою|ами|е|ы)|перевод\w*|"
        r"безналичн\w*|наличн\w*|кошель\w*|криптовалют\w*|кредит\w*|"
        r"сбп|систем\w*\s+быстр\w*\s+платеж\w*|плат[её]жн\w*\s+систем\w*|"
        r"visa|mastercard|мир|usdt|bank\s+transfer|(?:credit|debit)\s+cards?|"
        r"cards?|cash|crypto(?:currency)?|digital\s+wallets?)"
    )
    rules = (
        # Способ оплаты или источник средств.
        rf"\b(?:оплат\w*|плат[её]ж\w*|пополнени\w*)[^.!?;,]{{0,100}}"
        rf"(?:осуществля\w*|производ\w*|принима\w*|возможн\w*|доступн\w*|"
        rf"оплачива\w*|списани\w*){sentence}{method}\b",
        rf"\b(?:оплатить|оплатите|оплат\w*|платить|платите|пополнить)"
        rf"{sentence}(?:через|с\s+помощью|с\s+использованием|посредством|"
        rf"за\s+сч[её]т|списани\w*|картой|переводом){sentence}{method}\b",
        rf"\b(?:пополня\w*|оплачива\w*|оплатить|пополнить){sentence}{method}\b",
        rf"\b(?:we\s+accept|you\s+can\s+pay|pay\s+(?:by|with|via)|"
        rf"payments?\s+(?:are|is|can\s+be|must\s+be)\s+(?:made|accepted|processed))"
        rf"{sentence}{method}\b",
        # Предоплата, оплата при получении и срок внесения платежа.
        r"\b(?:\d{1,3}\s*%\s*(?:предоплат\w*|аванс\w*)|"
        r"предоплат\w*\s+(?:составля\w*|внос\w*|обязательн\w*|требуется|не\s+требуется)|"
        r"оплат\w*\s+(?:при\s+получении|до\s+доставки|после\s+доставки|в\s+рассрочку|по\s+сч[её]ту)|"
        r"payment\s+(?:is\s+)?(?:due|required)\s+(?:within|before|on|upon)|"
        r"pay(?:ment)?\s+in\s+advance)\b",
        r"\b(?:оплат\w*|плат[её]ж\w*)\s+(?:должн\w*\s+быть\s+)?"
        r"(?:производ\w*|осуществля\w*|внос\w*|должн\w*\s+поступить)"
        r"[^.!?;]{0,80}"
        r"(?:в\s+течение\s+\d+|не\s+позднее|до\s+начала\s+работ|"
        r"до\s+оказания\s+услуг|после\s+оказания\s+услуг)\b",
        # Момент исполнения платежа и валюты.
        r"\b(?:обязательств\w*[^.!?;]{0,40}по\s+оплате|плат[её]ж)"
        r"[^.!?;]{0,35}счита\w*\s+(?:исполненн\w*|соверш[её]нн\w*|полученн\w*)\b",
        r"\b(?:оплат\w*|плат[её]ж\w*)[^.!?;]{0,40}"
        r"(?:производ\w*|принима\w*|осуществля\w*)[^.!?;]{0,30}"
        r"(?:в\s+(?:(?:российских|американских)\s+)?(?:рубл\w*|доллар\w*|евро|тенге)|в\s+валют\w*)\b",
        r"\bpayment\s+(?:is|are)\s+made\s+in\s+(?:one\s+of\s+the\s+)?(?:following\s+)?currenc\w*\b",
        # При построчном извлечении двуязычных колонок между словами
        # одной фразы может оказаться текст второй колонки.
        r"\bpayment\s+is\s+made\s+in\b.{0,100}\b(?:rubles|roubles|currencies|рубл\w*|валют\w*)\b",
        r"\b(?:способ\w*|methods?)\s+(?:оплаты|of\s+payment)?"
        r".{0,120}(?:отобража\w*|указыва\w*|is\s+displayed|are\s+displayed)"
        r".{0,100}(?:страниц\w*\s+оплаты|payment\s+page|checkout\s+page)\b",
        r"\bpayment\s+methods?\s+(?:is|are)\s+(?:displayed|shown|listed)"
        r"\s+(?:on|at)\s+the\s+(?:payment|checkout|event)\s+page\b",
        # Комиссия за проведение платежа, но не удержание из возврата.
        r"\b(?:комисси\w*|сбор\w*|плат\w*)[^.!?;]{0,80}"
        r"(?:взима\w*|составля\w*|удержива\w*|применя\w*)[^.!?;]{0,80}"
        r"(?:при\s+оплате|при\s+пополнении|за\s+перевод|за\s+обработк\w*\s+платеж\w*|"
        r"\d+(?:[.,]\d+)?\s*(?:%|руб\w*|usd|евро))",
        r"\b(?:взима\w*|удержива\w*)\s+(?:комисси\w*|плат\w*|сбор\w*)"
        r"[^.!?;]{0,70}(?:при\s+оплате|при\s+пополнении|за\s+перевод|"
        r"в\s+размере\s+\d+(?:[.,]\d+)?\s*(?:%|руб\w*|usd|евро))",
        # Использование оплаченных единиц для расчёта за услуги.
        r"\b(?:цифровые\s+)?кредиты\s+(?:списываются|используются)"
        r"[^.!?;]{0,60}(?:для\s+оплаты|за\s+использование|при\s+(?:генерации|покупке|скачивании))\b",
    )
    return any(re.search(rule, text, re.I) for rule in rules)


def contains_payment_rules_html(html: str) -> bool:
    """Проверить, описаны ли в HTML способы, порядок или условия оплаты.

    Учитываются, например, способы расчётов, предоплата и сроки платежа.
    Одна ссылка, заголовок раздела или кнопка оплаты сами по себе не считаются
    правилами. Содержимое внешних документов и скриптов не загружается.
    """
    PAYMENT_METHOD = (
        r"(?:наличн\w*|безналичн\w*|наложенн\w+ плат[её]ж\w*|банковск\w+ (?:карт\w*|перевод\w*)|"
        r"карт(?:ой|ою|ами)|по карт[еы]|расч[её]тн\w+ сч[её]т\w*|"
        r"электронн\w+ кошель\w*|криптовалют\w*|плат[её]жн\w+ (?:систем\w*|сервис\w*|шлюз\w*)|"
        r"сбп|систем\w* быстр\w+ платеж\w*|qr[- ]код\w*|visa|mastercard|мир|unionpay|"
        r"paypal|apple pay|google pay|sberpay|usdt|btc|sepa|swift|ach|"
        r"cash|(?:bank|wire) transfer|(?:(?:credit|debit|bank) )?cards?|"
        r"digital wallets?|crypto(?:currenc\w*)?)"
    )

    # Сигналы внутри одной фразы, без склейки соседних предложений и блоков.
    PAYMENT_RULE = re.compile(
        rf"\b(?:"
        rf"(?:оплат(?:а|у|е|ить|ите)|плат[её]жи|расч[её]ты|пополн(?:ение баланса|ить баланс))"
        rf"[^.!?;:]{{0,80}}? (?<! не )(?:принима\w*|производ\w*|осуществля\w*|проход\w*|"
        rf"возможн\w*|доступн\w*|можно|только)\b[^.!?;]{{0,72}}?\b{PAYMENT_METHOD}|"
        rf"(?:принимаем(?: оплату)?|принимаются|к оплате принима\w*|доступна оплата|поддерживаем оплату|"
        rf"оплатите(?: заказ| покупку)?(?: удобным способом [—–-])?|платите|"
        rf"пополни(?:те)?(?: баланс)?|пополнение(?: счета| баланса)?|оплата(?: заказа)?)"
        rf" (?:только )?(?:через |с помощью |по |посредством |с использованием )?{PAYMENT_METHOD}|"
        rf"(?:способы|методы) оплаты(?:[^.!?;:]{{0,36}}?(?:включая|например|[:(]))"
        rf"[ ,:]{{0,4}}{PAYMENT_METHOD}|"
        rf"(?:выберите|укажите) [^.!?;:]{{0,45}}(?:способ|метод) оплаты \({PAYMENT_METHOD}|"
        rf"(?:перейдите|перейд[её]те) на страницу оплаты[.!]? (?:на ней )?(?:ещ[её] раз )?"
        rf"(?:перепроверьте|проверьте|укажите|подтвердите) (?:сумм\w*|данн\w*|реквизит\w*|плат[её]ж\w*)|"
        rf"(?:оплачива\w*|оплатите (?:заказ|покупку)) (?:в личном кабинете|на странице оформления заказа)|"
        rf"(?:оплат(?:а|ить|ите|у)|плат[её]ж)[^.!?;:]{{0,60}}? "
        rf"(?:в рублях|в долларах|в евро|в тенге|при получении|при оформлении|"
        rf"до (?:доставки|отгрузки|начала работ)|по сч[её]ту|в рассрочку|"
        rf"в течение \d+|не позднее|ежемесячно|ежегодно)|"
        rf"(?:\d{{1,3}}\s*%\s*предоплат\w*|(?:система|работаем по системе|на условиях) предоплат\w*)|"
        rf"(?:предварительн\w+ оплат\w+ \(предоплат\w*|отражает предоплату услуг)|"
        rf"предоплат\w* (?:составля\w*|внос\w*|обязательн\w*|требуется|не требуется)|"
        rf"комисси\w*[^.!?;:]{{0,36}}(?:\d|не взимается)[^.!?;:]{{0,22}}"
        rf"(?:при пополнении|при оплате|за перевод)|"
        rf"плат[её]ж счита\w* (?:исполненн\w*|соверш[её]нн\w*|полученн\w*)|"
        rf"payments? (?:(?:is|are|must be) )?(?:accepted|made|processed) (?:by |via |through |in )?{PAYMENT_METHOD}|"
        rf"(?:we accept(?: payments? (?:by|via|in))?|you can pay (?:by|with|via)|pay by) {PAYMENT_METHOD}|"
        rf"payment (?:is )?(?:due|required|charged) (?:on |within |before |at |in )"
        rf"[^.!?;:]{{2,48}}"
        rf")\b",
        re.IGNORECASE,
    )

    PAYMENT_HEADING = re.compile(
        r"(?:(?:\d+[.)]\s*)+)?"
        r"(?:оплата(?: (?:заказа|услуг|и (?:доставка|возврат)))?|доставка и оплата|"
        r"(?:(?:правила|условия|порядок|(?:(?:доступные|быстрые) )?способы|варианты|методы|процесс) "
        r"(?:оплаты|расч[её]тов)|"
        r"(?:правила|порядок) (?:при[её]ма|обработки) платежей|осуществление платежей)"
        r"(?: (?:заказа|услуг|на сайте|и (?:доставки|возврата)))?|"
        r"(?:принимаем|принимается) к оплате|как оплатить(?: (?:заказ|покупку|услугу))?|"
        r"пополните (?:баланс |счет )?удобным способом|"
        r"когда (?:нужно|необходимо) оплатить(?: заказ)?|"
        r"каки(?:е|ми) (?:способы|способами) (?:оплаты\b.{0,32}|можно оплатить)|"
        r"(?:цена|стоимость)(?: услуг)?[,]? (?:и )?порядок оплаты.{0,45}|"
        r"(?:accepted )?payment(?: and delivery| (?:methods|terms|policy|options|instructions))?|delivery and payment|"
        r"how (?:to|(?:do|can) i) pay(?: for (?:my|an|the) order)?)"
        r"[\s:?.!]*",
        re.IGNORECASE,
    )

    PAYMENT_DETAIL = re.compile(
        rf"^(?:[-–—•] )?(?:(?:только |через |с помощью |по )?{PAYMENT_METHOD}|"
        r"предоплат\w*|рассрочк\w*|по (?:выставленному )?сч[её]ту|"
        r"(?:комисси\w*|лимит\w*|минимальн\w+ сумм\w*)[^.!?;:]{0,40}\d|"
        r"(?:перейдите|выберите|укажите|подтвердите)[^.!?;:]{0,60}"
        r"(?:страниц\w+ оплаты|плат[её]ж\w*|банковск\w+ реквизит\w*|плат[её]жн\w+ форм\w*)|"
        r"(?:не позднее|в течение \d+|до (?:доставки|начала работ|выдачи)|при получении|"
        r"на странице оформления|в личном кабинете|"
        r"due|upfront|in advance|within \d+|on delivery|in instal+ments))\b",
        re.IGNORECASE,
    )

    PAYMENT_BLOCKS = frozenset({
        "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt",
        "fieldset", "figcaption", "footer", "header", "hr", "li", "main", "ol",
        "p", "section", "summary", "table", "td", "th", "tr", "ul",
    })
    PAYMENT_SECTION_BREAKS = frozenset({"article", "aside", "footer", "header", "main", "section", "hr"})
    PAYMENT_TITLES = frozenset({"h1", "h2", "h3", "h4", "h5", "h6", "summary"})
    PAYMENT_IGNORED = frozenset({
        "script", "style", "template", "noscript", "svg", "nav", "iframe", "object", "embed", "select"
    })
    PAYMENT_CLAUSE_NUMBER = re.compile(r"\b(?:пп?|ст)\.(?= \d)", re.IGNORECASE)
    PAYMENT_BOUNDARY, PAYMENT_TITLE_MARK = "\u2029", "\u2028"
    PAYMENT_SECTION_MARK = PAYMENT_TITLE_MARK * 2

    if not html.strip():
        return False

    try:
        parser = lxml_html.HTMLParser(encoding = "utf-8")
        body = lxml_html.document_fromstring(
            html.encode("utf-8", errors = "replace"), parser = parser
        ).find("body")
    except etree.ParserError:
        return False
    if body is None:
        return False

    parts: list[str] = []
    walk = etree.iterwalk(body, events = ("start", "end", "comment", "pi"))
    skipped = False

    for event, node in walk:
        tag = node.tag
        if event == "start":
            role = node.get("role")
            skipped = (
                    tag in PAYMENT_IGNORED
                    or role == "navigation"
                    or node.get("itemprop") in {"review", "reviewBody"}
            )
            if not skipped and (tag in {"a", "button"} or role == "button"):
                label = " ".join(node.text_content().split())
                # Сохраняем названия способов оплаты в ссылках внутри фразы
                # и вопросы FAQ, разметка которых использует кнопку.
                if tag == "a":
                    skipped = re.fullmatch(PAYMENT_METHOD, label, re.IGNORECASE) is None
                else:
                    skipped = PAYMENT_HEADING.fullmatch(label) is None
            if skipped:
                walk.skip_subtree()
                continue
            if tag in PAYMENT_SECTION_BREAKS:
                parts.extend((PAYMENT_BOUNDARY, PAYMENT_SECTION_MARK))
            elif tag in PAYMENT_TITLES:
                parts.extend((PAYMENT_BOUNDARY, PAYMENT_TITLE_MARK))
            elif tag in PAYMENT_BLOCKS:
                parts.append(PAYMENT_BOUNDARY)
            if node.text:
                parts.append(node.text)
        else:
            if event == "end" and not skipped:
                if tag in PAYMENT_SECTION_BREAKS:
                    parts.extend((PAYMENT_BOUNDARY, PAYMENT_SECTION_MARK, PAYMENT_BOUNDARY))
                elif tag in PAYMENT_BLOCKS or tag in PAYMENT_TITLES:
                    parts.append(PAYMENT_BOUNDARY)
            skipped = False
            if node.tail:
                parts.append(node.tail)

    remaining = 0
    for fragment in "".join(parts).split(PAYMENT_BOUNDARY):
        if fragment.startswith(PAYMENT_SECTION_MARK):
            remaining = 0
        block = " ".join(fragment.split())
        if not block:
            continue
        if fragment.startswith(PAYMENT_TITLE_MARK):
            if remaining and re.fullmatch(PAYMENT_METHOD, block, re.IGNORECASE):
                return True
            remaining = 0
        # Номер пункта оферты внутри предложения не завершает фразу.
        block = PAYMENT_CLAUSE_NUMBER.sub("", block)
        if PAYMENT_HEADING.fullmatch(block):
            remaining = 3
            continue
        title, colon, detail = block.partition(":")
        if colon and PAYMENT_HEADING.fullmatch(title) and PAYMENT_DETAIL.search(detail):
            return True
        if PAYMENT_RULE.search(block):
            return True
        if remaining:
            remaining -= 1
            # Вопрос о способах оплаты без ответа не является правилом.
            if not block.endswith("?") and PAYMENT_DETAIL.search(block):
                return True
    return False
