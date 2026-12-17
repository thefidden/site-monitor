from __future__ import annotations

import re
from unicodedata import normalize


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
