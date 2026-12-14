import asyncio
import re

from playwright.async_api import Playwright, BrowserContext


class Const:
    BASE_DIR: str = ''
    USER_PROFILES_DIR: str = ''

    PLAYWRIGHT: Playwright | None = None

    PROXIES: list[None, dict] = [
        None,  # Напрямую
        {'server': 'http://127.0.0.1:50650'},  # Russia WARP
        {'server': 'http://127.0.0.1:50750'},  # Tor -> WARP
        {'server': 'http://127.0.0.1:50550'},  # Netherlands Proton
    ]

    HOST_SIMULTANEOUS_PAGES_LIMIT = 1

    MAX_TABS = 5
    MAX_BROWSERS = 5
    HOST_BROWSER_CONTEXTS: dict[str, BrowserContext] = {}

    DASH = r"[-‑–—]"

    COMPANY_NAME_SEPARATOR = r'[\s"«»„“”‟]+'
    COMPANY_NAME_DASH = r"[-‐‑‒–—−]"
    _COMPANY_FORM_SEPARATOR = rf"(?: *[,:] *| *{COMPANY_NAME_DASH} *| +)"
    _COMPANY_FORM = (
        r"(?:общество|товарищество) с (?:ограниченной|дополнительной) ответственностью|"
        r"(?:(?:публичное|непубличное|открытое|закрытое) )?акционерное общество|"
        r"индивидуальный предприниматель|автономная некоммерческая организация|"
        r"limited liability (?:company|partnership)|joint[ -]stock company|"
        r"тоо|ооо|осоо|ип|оао|зао|пао|нао|ао|одо|чп|нко|ано|кфх|гуп|муп|фгуп|"
        r"l\.?l\.?c|l\.?l\.?p"
    )
    _COMPANY_SUFFIX_FORM = (
        r"company limited|(?:private |public )?limited(?: company)?|ltd|plc|"
        r"inc(?:orporated)?|corp(?:oration)?|co|gmbh|"
        r"f\.?z\.?[ec]|ф\.?з\.?е"
    )
    _COMPANY_PREFIX_LABEL = rf"(?:{_COMPANY_FORM})\.?"
    _COMPANY_SUFFIX_LABEL = rf"(?:{_COMPANY_FORM}|{_COMPANY_SUFFIX_FORM})\.?"
    COMPANY_LEGAL_FORM_EDGES = re.compile(
        rf"^(?:(?:{_COMPANY_PREFIX_LABEL}|\({_COMPANY_PREFIX_LABEL}\))"
        rf"(?:{_COMPANY_FORM_SEPARATOR}|$))+"
        rf"|(?:(?:{_COMPANY_FORM_SEPARATOR}|^)"
        rf"(?:{_COMPANY_SUFFIX_LABEL}|\({_COMPANY_SUFFIX_LABEL}\)))+$"
    )

    _INN_LABEL = r"ИНН|INN|БИН|ИИН|TIN|налоговый\s+номер|tax\s+(?:identification\s+)?(?:number|ID)"
    _OGRN_LABEL = r"ОГРНИП|ОГРН|OGRNIP|OGRN"
    _REGISTRATION_LABEL = (
        r"регистрационный\s+номер|рег\.\s*номер|reg\.(?:\s*no\.?)?"
        r"|(?:(?:business|company)\s+)?registration\s+(?:number|no\.?)"
        r"|company\s+(?:number|no\.?)"
    )
    INN = re.compile(_INN_LABEL, re.I)
    OGRN = re.compile(_OGRN_LABEL, re.I)
    REGISTRATION = re.compile(_REGISTRATION_LABEL, re.I)
    _LABEL = rf"(?:{_INN_LABEL}|{_OGRN_LABEL}|{_REGISTRATION_LABEL})"
    _SPACE = r"[ \t\u00a0\u202f]"
    _DASH = r"[-‑–—]"
    _NUMBER = (
        rf"(?:[0-9]{{1,3}}(?:{_SPACE}+[0-9]{{3}})+"
        rf"|[0-9]+(?:{_SPACE}*{_DASH}{_SPACE}*[0-9]+)*)"
    )
    REQUISITE = re.compile(
        rf"(?<!\w)(?P<label>{_LABEL}(?:\s*(?:/\s*(?:{_LABEL}|КПП)|\(\s*{_LABEL}\s*\)))*)"
        rf"(?![^\W\d])(?:\s*[:№#–—-])*\s*(?P<number>{_NUMBER})(?!\w|{_DASH}[0-9])",
        re.I,
    )
    TAB_LIMIT: asyncio.Semaphore | None = None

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
