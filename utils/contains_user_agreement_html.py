from __future__ import annotations

import re
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

from lxml import etree
from lxml import html as lxml_html


__all__ = ['contains_user_agreement_html']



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
    сервиса. Для URL с фрагментом также учитывает одноимённую ссылку на
    соглашение на этой странице, даже если его текст не загружен.
    Функция не загружает внешнее содержимое.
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
