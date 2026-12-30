import asyncio
import random
import re
from datetime import date
from functools import wraps
from typing import Optional
from bs4 import BeautifulSoup

from utils.get_link import get as get_page
from utils.utils import top_level_domain

__all__ = ['get']

_ATTEMPTS = 3
_SLEEP_TIME_MIN = 5
_SLEEP_TIME_MAX = 7
_SEMAPHORE = asyncio.Semaphore(1)


def _with_semaphore(func: callable):
    @wraps(func)
    async def wrapper(domain: str) -> Optional[date]:
        async with _SEMAPHORE:
            return await func(domain)

    return wrapper


def _with_attempts(func: callable):
    @wraps(func)
    async def wrapper(domain: str) -> Optional[date]:
        for _ in range(_ATTEMPTS):
            if (result := await func(domain)) is not None:
                return result
        else:
            return None

    return wrapper


def _with_sleep(func: callable):
    @wraps(func)
    async def wrapper(domain: str) -> Optional[date]:
        result = await func(domain)
        sleep_time = random.uniform(_SLEEP_TIME_MIN, _SLEEP_TIME_MAX)
        await asyncio.sleep(sleep_time)
        return result

    return wrapper


def _with_exception_handler(func: callable):
    @wraps(func)
    async def wrapper(domain: str) -> Optional[date]:
        try:
            return await func(domain)

        except Exception:
            return None

    return wrapper


def extract_date_html(html: str) -> Optional[date]:
    field = re.compile(
        r'^\s*(?:creation\s+date|domain\s+created|created|дата\s+регистрации|создан)'
        r'\s*\.*\s*:\s*(\d{4})[-.](\d{2})[-.](\d{2})(?=$|[T\s])',
        re.IGNORECASE,
    )

    for block in BeautifulSoup(html, 'html.parser').select('pre.raw-domain-info-pre'):
        text = block.get_text().replace('\\n', '\n')

        for line in text.splitlines():
            match = field.match(line)

            if match:
                try:
                    groups = match.groups()
                    return date(*(int(part) for part in groups))
                except ValueError:
                    continue
    else:
        return None


@_with_semaphore
@_with_sleep
@_with_exception_handler
async def get(domain: str) -> Optional[date]:
    domain = top_level_domain(domain)
    url = f'https://whois.ru/{domain}'
    page = await get_page(url, 'whois.ru')
    return extract_date_html(page.html)
