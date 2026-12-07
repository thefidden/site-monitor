import asyncio
import re

from playwright.async_api import Browser, BrowserContext


class Const:
    BROWSER_CHROMIUM: Browser | None = None
    BROWSER_CONTEXT: BrowserContext | None = None

    MAX_TABS = 5
    DASH = r"[-‑–—]"

    _INN_LABEL = r"ИНН|INN|БИН|ИИН|TIN|налоговый\s+номер|tax\s+(?:identification\s+)?(?:number|ID)"
    _OGRN_LABEL = r"ОГРНИП|ОГРН|OGRNIP|OGRN"
    _REGISTRATION_LABEL = (
        r"регистрационный\s+номер|рег\.\s*номер|reg\.(?:\s*no\.?)?"
        r"|(?:(?:business|company)\s+)?registration\s+(?:number|no\.?)"
        r"|company\s+(?:number|no\.?)"
    )
    _INN = re.compile(_INN_LABEL, re.I)
    _OGRN = re.compile(_OGRN_LABEL, re.I)
    _LABEL = rf"(?:{_INN_LABEL}|{_OGRN_LABEL}|{_REGISTRATION_LABEL})"
    _SPACE = r"[ \t\u00a0\u202f]"
    _DASH = r"[-‑–—]"
    _NUMBER = (
        rf"(?:[0-9]{{1,3}}(?:{_SPACE}+[0-9]{{3}})+"
        rf"|[0-9]+(?:{_SPACE}*{_DASH}{_SPACE}*[0-9]+)*)"
    )
    _REQUISITE = re.compile(
        rf"(?<!\w)(?P<label>{_LABEL}(?:\s*(?:/\s*(?:{_LABEL}|КПП)|\(\s*{_LABEL}\s*\)))*)"
        rf"(?![^\W\d])(?:\s*[:№#–—-])*\s*(?P<number>{_NUMBER})(?!\w|{_DASH}[0-9])",
        re.I,
    )
    TAB_LIMIT: asyncio.Semaphore | None = None
