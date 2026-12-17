from __future__ import annotations

import re

from lxml import html as lxml_html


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
