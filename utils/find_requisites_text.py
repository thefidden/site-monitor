"""Поиск подписанных реквизитов в тексте документа."""

import re
from unicodedata import normalize

__all__ = ["find_requisites_text"]


def expand_requisite(candidate: str) -> set[str]:
    """Keep the original and add identifier-like parts as candidates."""
    result = {candidate}
    parts = re.split(r"[/,;|\\-]", candidate)
    if len(parts) > 1 and all(len(part) >= 3 and part.isalnum() and any(char.isascii() and char.isdigit() for char in part) for part in parts):
        result.update(parts)
    return result


def find_requisites_text(text: str) -> set[str]:
    """Вернуть найденные в тексте кандидаты реквизитов организаций.

    Ищет ИНН, ОГРН, БИН, КПП, лицензии, регистрационные и статистические
    номера, банковские идентификаторы и счета по их подписям на русском
    и английском языках. Сохраняет регистр, ведущие нули, дефисы и косую
    черту, удаляет пробелы между группами, разные дефисы приводит к "-".
    Подпись и номер могут находиться на разных строках, как и части номера
    вокруг дефиса. Результат включает реквизиты любых упомянутых сторон.

    Содержимое без распознанной подписи не рассматривается как реквизит.
    Тип, принадлежность, контрольные суммы и действительность найденных
    значений не проверяются.
    """
    text = normalize("NFC", text).translate(
        str.maketrans({char: "-" for char in "‐‑‒–—−"})
    )
    text = text.replace("\u00ad", "").replace("\u200b", "").replace("\ufeff", "")
    text = text.replace("\x00", " ")
    space = r"[ \t\u00a0\u202f]"
    label = (
        r"ИНН|INN|БИН|ИИН|TIN|VAT(?:\s*(?:registration\s*)?(?:ID|No\.?|number))?|"
        r"ОГРНИП|ОГРН|OGRNIP|OGRN|КПП|KPP|ОКПО|ОКАТО|ОКТМО|ОКВЭД|"
        r"ОКФС|ОКОПФ|ОКГУ|УНП|УНН|ЕГРПОУ|ЄДРПОУ|"
        r"налогов(?:ый|ого)\s+номер|идентификационн(?:ый|ого)\s+номер|"
        r"tax\s+(?:identification\s+|payer\s+)?(?:number|no\.?|id)|"
        r"регистрационн(?:ый|ого)\s+номер|номер\s+регистрации|рег\.\s*номер|"
        r"(?:(?:business|company)\s+)?registration\s+(?:number|no\.?|id)|"
        r"company\s+(?:number|no\.?)|CR\s+No\.?|"
        r"номер\s+лицензии|лицензи(?:я|и|ю)|licen[cs]e(?:\s+(?:number|no\.?|id))?|"
        r"номер\s+свидетельства|серия\s+и\s+номер\s+свидетельства|"
        r"БИК|BIK|SWIFT(?:\s*(?:code|код))?|IBAN|"
        r"расч[её]тн(?:ый|ого)\s+сч[её]т|р\s*/\s*с|"
        r"корреспондентск(?:ий|ого)\s+сч[её]т|к\s*/\s*с"
    )
    # Числа могут быть сгруппированы пробелами. Перевод строки допускается
    # только вокруг дефиса, чтобы не добавлять номер страницы к реквизиту.
    value = (
        rf"(?:[0-9]{{1,3}}(?:{space}+[0-9]{{3}})+|[A-Za-zА-Яа-яЁё0-9]+)"
        rf"(?:\s*-\s*[A-Za-zА-Яа-яЁё0-9]+|{space}*[/\\]{space}*[A-Za-zА-Яа-яЁё0-9]+|{space}*[,;|]{space}*[0-9]{{3,}})*"
    )
    pattern = re.compile(
        rf"(?<!\w)(?P<label>{label})(?![^\W\d])"
        rf"(?P<combined>(?:{space}*(?:/{space}*(?:ИНН|ОГРН(?:ИП)?|КПП|TIN)|"
        rf"\({space}*(?:ИНН|ОГРН(?:ИП)?|КПП|TIN){space}*\)))*)"
        rf"{space}*[:№#=]?{space}*(?:\r?\n{space}*)?"
        rf"(?P<value>{value})(?![\w-]|{space}*-[ \t]*[A-Za-zА-Яа-яЁё0-9])",
        re.I,
    )
    found: set[str] = set()
    for match in pattern.finditer(text):
        candidate = re.sub(r"\s+", "", match["value"])
        # При извлечении двух колонок текст соседней колонки может попасть
        # сразу после незаконченного дефиса номера: "80222802- Limited".
        last_part = candidate.rsplit("-", 1)[-1]
        if "-" in candidate and last_part.isalpha() and not last_part.isupper():
            continue
        if match["label"].upper().startswith("SWIFT"):
            if re.fullmatch(r"[A-Za-z]{6}[A-Za-z0-9]{2}(?:[A-Za-z0-9]{3})?", candidate):
                found.add(candidate)
            continue
        if sum(char in "0123456789" for char in candidate) < 3:
            continue
        found.update(expand_requisite(candidate))
    return found
