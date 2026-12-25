from __future__ import annotations

import re
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

from lxml import etree
from lxml import html as lxml_html


__all__ = ['contains_user_agreement_html', 'contains_user_agreement_text']



# Разные аспекты условий использования. Повторы одного аспекта не увеличивают балл.
_AGREEMENT_TOPICS = tuple(re.compile(pattern, re.I) for pattern in (
    r"\b(?:акцепт\w*|принятие условий|соглас\w+ с условиями|you agree|acceptance of)\b",
    r"\b(?:регистраци\w*|уч[её]тн\w* запис\w*|аккаунт\w*|account registration)\b",
    r"\b(?:предоставлени\w* доступа|порядок (?:доступа|использования)|правил\w* использования|access to the service)\b",
    r"\b(?:права и обязанности|пользователь (?:обязан|обязуется|не вправе)|user obligations)\b",
    r"\b(?:запрещ[её]нн\w+ действия|пользователю запрещается|you may not|prohibited use)\b",
    r"\b(?:ограничение ответственности|нес[её]т ответственности|limitation of liability)\b",
    r"\b(?:урегулирование споров|разрешение споров|применимое право|governing law|dispute resolution)\b",
    r"\b(?:расторжени\w* соглашения|прекращение действия|блокировк\w* аккаунта|terminate (?:your|the) account)\b",
    r"\b(?:изменени\w* (?:соглашения|условий)|новая редакция|amend (?:these|the) terms)\b",
    r"\b(?:интеллектуальн\w+ собственност\w*|лицензи\w+ на|intellectual property)\b",
))
_URL_WORDS = re.compile(
    r"(?<![^\W\d_])(?:terms|agreement|rules|eula|tos|offer|oferta|"
    r"оферт[аы]|соглашени[ея]|условия|правила|privacy|person)(?![^\W\d_])", re.I
)
_AGREEMENT_SENTENCE = re.compile(r"(?<=[.!?;])\s+|\n+")


def _agreement_score(
        content: str, url: str, *, named: bool, offer: bool, introduction: bool
) -> int:
    clauses = {
        " ".join(clause.casefold().split())
        for clause in _AGREEMENT_SENTENCE.split(content)
        if len(clause) >= 30
    }
    relevant = {clause for clause in clauses if any(topic.search(clause) for topic in _AGREEMENT_TOPICS)}
    topics = sum(bool(topic.search(content)) for topic in _AGREEMENT_TOPICS)

    parts = urlsplit(url)
    url_words = {word.group().casefold() for word in _URL_WORDS.finditer(unquote(parts.path + " " + parts.fragment))}
    url_score = 3 if url_words - {"privacy", "person"} else 1 if url_words else 0
    identity_score = (10 if named else 5 if offer else 0) + (4 if introduction else 0)
    return 1 + identity_score + 2 * topics + min(len(relevant), 8) + url_score


def contains_user_agreement_html(html: str, url: str = "") -> tuple[bool, int]:
    """Определить, есть ли в HTML текст условий использования сайта или сервиса.

    Ищет заголовок или вводный абзац соглашения и проверяет наличие самих
    условий. Распознаёт русские и английские формулировки, в том числе раздел
    соглашения внутри другой страницы и оферту, регулирующую использование
    сервиса. Ссылки, упоминания и политики конфиденциальности сами по себе
    не считаются соглашением. Функция не загружает внешнее содержимое.
    Возвращает пару (наличие соглашения, баллы подробности).
    """
    if not html.strip():
        return False, 0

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
        r"использовани\w*\s+личн\w*\s+кабинет\w*|"
        # Обязанность пользоваться сервисом также задаёт условия его использования.
        r"пользователь\s+(?:обязан|обязуется)\s+использовать\s+(?:сайт|сервис|платформу)\b|"
        r"access(?:ing)? (?:to )?(?:this|the|our) (?:site|website|service|platform)|"
        r"creat(?:e|ing) an account|account registration)\b",
        # Правила поведения, обязанности и ограничения для пользователя.
        r"\b(?:пользователь (?:обязан|обязуется|не вправе|вправе)|"
        r"пользователю запрещается|вы обязаны|права и обязанности (?:пользователя|сторон)|"
        # Условная обязанность может быть адресована заказчику и продолжена местоимением.
        r"если\s+(?:пользователь|клиент|заказчик)\s+не\s+согласен\s+с\s+условиями,\s+"
        r"(?:он\s+)?(?:должен|обязан)\s+прекратить\s+использование\s+(?:сайта|сервиса|платформы)|"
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
        return False, 0
    body = document.find("body")
    if body is None:
        return False, 0

    # Исключаем меню и ссылки из поиска заголовка. Текст открываемых
    # разделов и диалогов учитывается, если он присутствует в HTML.
    page_url, fragment = urldefrag(url)
    has_fragment_link = bool(fragment) and any(
        urldefrag(urljoin(url, node.get("href")))[0] == page_url
        and urldefrag(urljoin(url, node.get("href")))[1] == fragment
        and agreement_heading.fullmatch(" ".join(node.text_content().split()))
        for node in body.xpath(".//a[@href]")
    )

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
            continue
        if len(candidate) <= 120:
            has_agreement = has_agreement or bool(agreement_heading.match(candidate))
            has_offer = has_offer or bool(offer_heading.match(candidate))

    if not (has_agreement or has_introduction or has_offer):
        if has_fragment_link:
            return True, 1
        return False, 0

    content = " ".join(text.split())
    acceptance, service_access, user_conduct, liability = (
        bool(re.search(pattern, content, re.I)) for pattern in clause_patterns
    )
    if has_agreement or has_introduction:
        found = sum((has_introduction, acceptance, service_access, user_conduct, liability)) >= 2
    else:
        # Оферта должна устанавливать правила пользования платформой.
        found = service_access and user_conduct

    if not found:
        return False, 0
    return True, _agreement_score(
        text, url, named=has_agreement, offer=has_offer, introduction=has_introduction,
    )


import re
from urllib.parse import unquote, urlsplit
from unicodedata import normalize





# Разные аспекты условий использования. Повторы одного аспекта не увеличивают балл.
_text_AGREEMENT_TOPICS = tuple(re.compile(pattern, re.I) for pattern in (
    r"\b(?:акцепт\w*|принятие условий|соглас\w+ с условиями|you agree|acceptance of)\b",
    r"\b(?:регистраци\w*|уч[её]тн\w* запис\w*|аккаунт\w*|account registration)\b",
    r"\b(?:предоставлени\w* доступа|порядок (?:доступа|использования)|правил\w* использования|access to the service)\b",
    r"\b(?:права и обязанности|пользователь (?:обязан|обязуется|не вправе)|user obligations)\b",
    r"\b(?:запрещ[её]нн\w+ действия|пользователю запрещается|you may not|prohibited use)\b",
    r"\b(?:ограничение ответственности|нес[её]т ответственности|limitation of liability)\b",
    r"\b(?:урегулирование споров|разрешение споров|применимое право|governing law|dispute resolution)\b",
    r"\b(?:расторжени\w* соглашения|прекращение действия|блокировк\w* аккаунта|terminate (?:your|the) account)\b",
    r"\b(?:изменени\w* (?:соглашения|условий)|новая редакция|amend (?:these|the) terms)\b",
    r"\b(?:интеллектуальн\w+ собственност\w*|лицензи\w+ на|intellectual property)\b",
))
_text_URL_WORDS = re.compile(
    r"(?<![^\W\d_])(?:terms|agreement|rules|eula|tos|offer|oferta|"
    r"оферт[аы]|соглашени[ея]|условия|правила|privacy|person)(?![^\W\d_])", re.I
)
_text_AGREEMENT_SENTENCE = re.compile(r"(?<=[.!?;])\s+|\n+")


def _text_agreement_score(
        content: str, url: str, *, named: bool, offer: bool, introduction: bool
) -> int:
    clauses = {
        " ".join(clause.casefold().split())
        for clause in _text_AGREEMENT_SENTENCE.split(content)
        if len(clause) >= 30
    }
    relevant = {clause for clause in clauses if any(topic.search(clause) for topic in _text_AGREEMENT_TOPICS)}
    topics = sum(bool(topic.search(content)) for topic in _text_AGREEMENT_TOPICS)

    parts = urlsplit(url)
    url_words = {word.group().casefold() for word in _text_URL_WORDS.finditer(unquote(parts.path + " " + parts.fragment))}
    url_score = 3 if url_words - {"privacy", "person"} else 1 if url_words else 0
    identity_score = (10 if named else 5 if offer else 0) + (4 if introduction else 0)
    return 1 + identity_score + 2 * topics + min(len(relevant), 8) + url_score


def contains_user_agreement_text(text: str, url: str = "") -> tuple[bool, int]:
    """Определить, содержит ли текст документа пользовательское соглашение.

    Ищет русские и английские заголовки и вводные формулировки соглашения,
    затем проверяет содержание условий: принятие, доступ и аккаунт,
    обязанности пользователя, ответственность. Одного упоминания названия
    или ссылки на соглашение недостаточно. Оферта учитывается, если она
    устанавливает правила доступа и обязанности пользователя сервиса.

    Учитывает переносы строк и слов при извлечении
    из PDF, пробельные и невидимые символы, двуязычные заголовки.
    Может найти соглашение внутри сборника документов. Не восстанавливает
    отсутствующий текст и исходное расположение колонок. Возвращает пару (наличие соглашения, баллы подробности).
    """
    if not text.strip():
        return False, 0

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
        r"пользователь\s+(?:обязан|обязуется)\s+использовать\s+(?:сайт|сервис|платформу)\b|"
        r"access(?:ing)?\s+(?:to\s+)?(?:this|the|our)\s+(?:site|website|service|platform)|"
        r"(?:create|creating|register|registering)\s+(?:an?|your)\s+account|"
        r"account\s+registration)\b",
        r"\b(?:(?:пользователь|клиент)\s+(?:обязан|обязуется|не\s+вправе|вправе)|"
        r"пользователю\s+запрещается|права\s+и\s+обязанности\s+пользователя|"
        r"если\s+(?:пользователь|клиент|заказчик)\s+не\s+согласен\s+с\s+условиями,\s+"
        r"(?:он\s+)?(?:должен|обязан)\s+прекратить\s+использование\s+(?:сайта|сервиса|платформы)|"
        r"вы\s+обязаны|you\s+(?:must|may\s+not|agree\s+not\s+to|are\s+responsible\s+for)|"
        r"prohibited\s+(?:activities|conduct|use)|user\s+obligations)\b",
        r"\b(?:ограничение\s+ответственности|нес[её]т\s+ответственности|"
        r"(?:разрешение|урегулирование)\s+споров|прекращение\s+действия\s+соглашения|"
        r"limitation\s+of\s+liability|(?:is|are)\s+not\s+liable|"
        r"dispute\s+resolution|terminate\s+(?:your|the)\s+account)\b",
    )

    def agreement_content(start: int) -> str:
        """Получить условия до начала следующего документа."""
        end = other_document.search(text, start)
        return text[start:end.start() if end else len(text)]

    def contains_conditions(content: str, *, is_offer: bool, minimum_clauses: int = 2) -> bool:
        normalized = " ".join(content.split())
        acceptance, access, obligations, liability = (
            bool(re.search(pattern, normalized)) for pattern in clause_patterns
        )
        if is_offer:
            return acceptance and access and obligations
        return sum((acceptance, access, obligations, liability)) >= minimum_clauses

    for match in introduction.finditer(text):
        content = agreement_content(match.start())
        if contains_conditions(content, is_offer=False, minimum_clauses=1):
            return True, _text_agreement_score(content, url, named=True, offer=False, introduction=True)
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
        content = agreement_content(match.start())
        if contains_conditions(content, is_offer=False):
            return True, _text_agreement_score(content, url, named=True, offer=False, introduction=False)
    for match in offer.finditer(text):
        content = agreement_content(match.start())
        if contains_conditions(content, is_offer=True):
            return True, _text_agreement_score(content, url, named=False, offer=True, introduction=False)
    return False, 0
