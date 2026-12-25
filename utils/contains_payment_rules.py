from __future__ import annotations

import re
from collections.abc import Iterator

from lxml import etree
from lxml import html as lxml_html
from urllib.parse import unquote, urlsplit

__all__ = ['contains_payment_rules_html', 'contains_payment_rules_text']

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
    rf"денежные средства переводятся через {PAYMENT_METHOD}|"
    rf"выбира\w* способ оплаты [^.!?;:]{{1,60}}?\bиз способов,? (?:предложенн\w*|доступн\w*) на (?:сайте|платформе)|"
    rf"плат[её]жи (?:производятся|осуществляются) непосредственно (?:продавцу|исполнителю|получателю)"
    rf" через выбранный способ оплаты|"
    rf"пополня(?:йте|ть|ется|ются) [^.!?;:]{{1,60}}?\bбез комиссии|"
    rf"(?:оплат(?:а|ить|ите|у)|плат[её]ж)[^.!?;:]{{0,60}}? "
    rf"(?:в рублях|в долларах|в евро|в тенге|при получении|при оформлении|"
    rf"до (?:доставки|отгрузки|начала работ)|по сч[её]ту|в рассрочку|"
    rf"в течение \d+|не позднее|ежемесячно|ежегодно)|"
    rf"(?:\d{{1,3}}\s*%\s*предоплат\w*|(?:система|работаем по системе|на условиях) предоплат\w*)|"
    rf"исполненн\w+ расч[её]ты явля\w+ окончательн\w+ и безотзывн\w+|"
    rf"оплата (?:товара|заказа|услуг) (?:осуществляется|производится) моментально|"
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


def _text_parts(body: lxml_html.HtmlElement) -> Iterator[str]:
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
                yield PAYMENT_BOUNDARY
                yield PAYMENT_SECTION_MARK
            elif tag in PAYMENT_TITLES:
                yield PAYMENT_BOUNDARY
                yield PAYMENT_TITLE_MARK
            elif tag in PAYMENT_BLOCKS:
                yield PAYMENT_BOUNDARY
            if node.text:
                yield node.text
        else:
            if event == "end" and not skipped:
                if tag in PAYMENT_SECTION_BREAKS:
                    yield PAYMENT_BOUNDARY
                    yield PAYMENT_SECTION_MARK
                    yield PAYMENT_BOUNDARY
                elif tag in PAYMENT_BLOCKS or tag in PAYMENT_TITLES:
                    yield PAYMENT_BOUNDARY
            skipped = False
            if node.tail:
                yield node.tail


def _fragments(body: lxml_html.HtmlElement) -> Iterator[str]:
    # Храним текст только текущего блока.
    parts: list[str] = []
    for part in _text_parts(body):
        if PAYMENT_BOUNDARY not in part:
            parts.append(part)
            continue
        first, *rest = part.split(PAYMENT_BOUNDARY)
        parts.append(first)
        yield "".join(parts)
        yield from rest[:-1]
        parts = [rest[-1]]
    yield "".join(parts)


# Баллы начисляются за различные аспекты оплаты один раз на документ.
PAYMENT_ASPECTS = tuple(re.compile(pattern, re.I) for pattern in (
    r'оплат\w*|плат[её]ж\w*|расч[её]т\w*|пополнени\w*|payment\w*',
    r'банковск\w*\s+карт\w*|\bсбп\b|систем\w*\s+быстр\w+\s+платеж\w*|картой|плат[её]жн\w+\s+(?:систем\w*|сервис\w*|провайдер\w*|шлюз\w*)|\b(?:visa|mastercard|usdt)\b',
    r'предоплат\w*|аванс\w*|до\s+(?:оказания|начала|доставки)|оплат\w*\s+при\s+получении|in\s+advance',
    r'комисси\w*|вознаграждени\w*|fee\w*',
    r'рубл\w*|тенге|доллар\w*|евро|валют\w*|currenc\w*',
    r'в\s+течение\s+\d+|не\s+позднее|моментально|ежемесячно|срок\w*\s+(?:оплаты|платежа)|payment\s+is\s+due',
    r'обязательств\w*.{0,50}по\s+оплате.{0,50}счита\w*|момент\w*\s+(?:оплаты|платежа)|плат[её]ж\s+счита\w*',
    r'возврат\w*|refund\w*',
    r'подписк\w*|рекуррентн\w*|автоматическ\w+\s+(?:списани\w*|продлени\w*)|subscription\w*',
    r'кошел[её]к\w*|баланс\w*|кредит\w*|wallet\w*',
))
PAYMENT_CONTEXT = re.compile(
    r'оплат\w*|плат[её]ж\w*|расч[её]т\w*|пополнени\w*|денежн\w+\s+средств\w*|комисси\w*|предоплат\w*|возврат\w*|payment\w*|refund\w*',
    re.I)
PAYMENT_DOCUMENT = re.compile(
    r'пользовательск\w+\s+соглашени\w*|публичн\w+\s+оферт\w*|'
    r'правил\w*\s+(?:оплаты|пользования)|услови\w*\s+(?:оплаты|использования)|'
    r'политик\w*\s+оплаты|terms\s+of\s+(?:use|service)', re.I,
)
PAYMENT_URL_WORDS = re.compile(
    r'(?<![a-zа-яё])(?:terms|agreement|offer|оферта|оплата|политика|payment|privacy|eula)(?![a-zа-яё])',
    re.I,
)


def payment_url_score(url: str) -> int:
    parts = urlsplit(url)
    return 3 if PAYMENT_URL_WORDS.search(unquote(parts.path + ' ' + parts.fragment)) else 0


def payment_rules_score(blocks: list[str]) -> int:
    """Оценить разнообразие условий и число различных содержательных пунктов."""
    clauses: set[str] = set()
    for block in blocks:
        for clause in re.split(r'(?<=[.!?;])\s+|\n+', block):
            clause = ' '.join(clause.casefold().split())
            clause = re.sub(r'^\s*(?:\d+[.)]\s*)+', '', clause)
            if len(clause) >= 30 and PAYMENT_CONTEXT.search(clause):
                clauses.add(clause)
    joined = '\n'.join(clauses)
    document_bonus = 10 if PAYMENT_DOCUMENT.search(' '.join(blocks)) else 0
    return 1 + \
        min(len(clauses), 20) + \
        sum(3 for aspect in PAYMENT_ASPECTS[1:] if aspect.search(joined)) + \
        document_bonus


def contains_payment_rules_html(html: str, url: str = '') -> tuple[bool, int]:
    """Проверить, описаны ли в HTML способы, порядок или условия оплаты.

    Учитываются, например, способы расчётов, предоплата и сроки платежа.
    Одна ссылка, заголовок раздела или кнопка оплаты сами по себе не считаются
    правилами. Содержимое внешних документов и скриптов не загружается.
    """
    if not html.strip():
        return False, 0

    try:
        parser = lxml_html.HTMLParser(encoding = "utf-8")
        body = lxml_html.document_fromstring(
            html.encode("utf-8", errors = "replace"), parser = parser
        ).find("body")
    except etree.ParserError:
        return False, 0
    if body is None:
        return False, 0

    remaining = 0
    found = False
    blocks: list[str] = []
    for fragment in _fragments(body):
        if fragment.startswith(PAYMENT_SECTION_MARK):
            remaining = 0
        block = " ".join(fragment.split())
        if not block:
            continue
        blocks.append(block)
        if fragment.startswith(PAYMENT_TITLE_MARK):
            if remaining and re.fullmatch(PAYMENT_METHOD, block, re.IGNORECASE):
                found = True
            remaining = 0
        # Номер пункта оферты внутри предложения не завершает фразу.
        block = PAYMENT_CLAUSE_NUMBER.sub("", block)
        if PAYMENT_HEADING.fullmatch(block):
            remaining = 3
            continue
        title, colon, detail = block.partition(":")
        if colon and PAYMENT_HEADING.fullmatch(title) and PAYMENT_DETAIL.search(detail):
            found = True
        if PAYMENT_RULE.search(block):
            found = True
        if remaining:
            remaining -= 1
            # Вопрос о способах оплаты без ответа не является правилом.
            if not block.endswith("?") and PAYMENT_DETAIL.search(block):
                found = True
    if not found:
        return False, 0
    score = payment_rules_score(blocks) + payment_url_score(url)
    return score >= 20, score


import re
from unicodedata import normalize
from urllib.parse import unquote, urlsplit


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
COMPILED_RULES = tuple(re.compile(rule, re.I) for rule in rules)

# Баллы начисляются за различные аспекты оплаты один раз на документ.
_text_PAYMENT_ASPECTS = tuple(re.compile(pattern, re.I) for pattern in (
    r'оплат\w*|плат[её]ж\w*|расч[её]т\w*|пополнени\w*|payment\w*',
    r'банковск\w*\s+карт\w*|\bсбп\b|систем\w*\s+быстр\w+\s+платеж\w*|картой|плат[её]жн\w+\s+(?:систем\w*|сервис\w*|провайдер\w*|шлюз\w*)|\b(?:visa|mastercard|usdt)\b',
    r'предоплат\w*|аванс\w*|до\s+(?:оказания|начала|доставки)|оплат\w*\s+при\s+получении|in\s+advance',
    r'комисси\w*|вознаграждени\w*|fee\w*',
    r'рубл\w*|тенге|доллар\w*|евро|валют\w*|currenc\w*',
    r'в\s+течение\s+\d+|не\s+позднее|моментально|ежемесячно|срок\w*\s+(?:оплаты|платежа)|payment\s+is\s+due',
    r'обязательств\w*.{0,50}по\s+оплате.{0,50}счита\w*|момент\w*\s+(?:оплаты|платежа)|плат[её]ж\s+счита\w*',
    r'возврат\w*|refund\w*',
    r'подписк\w*|рекуррентн\w*|автоматическ\w+\s+(?:списани\w*|продлени\w*)|subscription\w*',
    r'кошел[её]к\w*|баланс\w*|кредит\w*|wallet\w*',
))
_text_PAYMENT_CONTEXT = re.compile(
    r'оплат\w*|плат[её]ж\w*|расч[её]т\w*|пополнени\w*|денежн\w+\s+средств\w*|комисси\w*|предоплат\w*|возврат\w*|payment\w*|refund\w*',
    re.I)
_text_PAYMENT_DOCUMENT = re.compile(
    r'пользовательск\w+\s+соглашени\w*|публичн\w+\s+оферт\w*|'
    r'правил\w*\s+(?:оплаты|пользования)|услови\w*\s+(?:оплаты|использования)|'
    r'политик\w*\s+оплаты|terms\s+of\s+(?:use|service)', re.I,
)
_text_PAYMENT_URL_WORDS = re.compile(
    r'(?<![a-zа-яё])(?:terms|agreement|offer|оферта|оплата|политика|payment|privacy|eula)(?![a-zа-яё])',
    re.I,
)


def _text_payment_url_score(url: str) -> int:
    parts = urlsplit(url)
    return 3 if _text_PAYMENT_URL_WORDS.search(unquote(parts.path + ' ' + parts.fragment)) else 0


def _text_payment_rules_score(blocks: list[str]) -> int:
    """Оценить разнообразие условий и число различных содержательных пунктов."""
    clauses: set[str] = set()
    for block in blocks:
        for clause in re.split(r'(?<=[.!?;])\s+|\n+', block):
            clause = ' '.join(clause.casefold().split())
            clause = re.sub(r'^\s*(?:\d+[.)]\s*)+', '', clause)
            if len(clause) >= 30 and _text_PAYMENT_CONTEXT.search(clause):
                clauses.add(clause)
    joined = '\n'.join(clauses)
    document_bonus = 10 if _text_PAYMENT_DOCUMENT.search(' '.join(blocks)) else 0
    return 1 + \
        min(len(clauses), 20) + \
        sum(3 for aspect in _text_PAYMENT_ASPECTS[1:] if aspect.search(joined)) + \
        document_bonus


def contains_payment_rules_text(text: str, url: str = '') -> tuple[bool, int]:
    """Определить, содержит ли текст документа правила оплаты.

    Ищет способы, сроки и валюту оплаты, предоплату, списание кредитов,
    условия платежей и комиссий. Заголовок, ссылка на правила, упоминание
    обработки платёжных данных или одного возврата сами по себе не считаются
    правилами оплаты. Поддерживает русский и английский текст, переносы
    строк и распространённые артефакты извлечения текста из PDF.
    """
    if not text.strip():
        return False, 0

    text = normalize("NFKC", text).casefold()
    text = re.sub(r"\u00ad[ \t]*\r?\n[ \t]*", "", text)
    text = text.replace("\u00ad", "").replace("\u200b", "").replace("\ufeff", "").replace("\x00", " ")
    text = re.sub(r"(?<=[^\W\d_])-[ \t]*\r?\n[ \t]*(?=[^\W\d_])", "", text)
    text = " ".join(text.split())

    found = any(rule.search(text) for rule in COMPILED_RULES)
    if not found:
        return False, 0
    score = _text_payment_rules_score([text]) + _text_payment_url_score(url)
    return score >= 20, score
