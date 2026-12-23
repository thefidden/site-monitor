from __future__ import annotations

import re
from unicodedata import normalize
from urllib.parse import unquote, urlsplit

__all__ = ['contains_payment_rules_text']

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
    score = payment_rules_score([text]) + payment_url_score(url)
    return score >= 20, score
