from __future__ import annotations

import re

from lxml import html as lxml_html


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
