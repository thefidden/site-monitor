from __future__ import annotations

import re
from unicodedata import normalize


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
