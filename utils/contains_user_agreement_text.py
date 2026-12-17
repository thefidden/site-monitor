from __future__ import annotations

import re
from unicodedata import normalize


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
