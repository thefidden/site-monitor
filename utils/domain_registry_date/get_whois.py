import logging
import asyncio
import whois
import random
from datetime import date
from functools import wraps
from typing import Optional

from utils.utils import top_level_domain

logger = logging.getLogger('logger.' + __name__)

__all__ = ['get']

_SEMAPHORE = asyncio.Semaphore(1)
_ATTEMPTS = 3
_SLEEP_MIN_TIME = 5
_SLEEP_MAX_TIME = 7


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
        result: Optional[date] = await func(domain)

        sleep_time = random.uniform(_SLEEP_MIN_TIME, _SLEEP_MAX_TIME)
        await asyncio.sleep(sleep_time)

        return result

    return wrapper


def _with_exception_handler(func: callable):
    @wraps(func)
    async def wrapper(domain: str) -> Optional[date]:
        try:
            return await func(domain)
        except Exception as e:
            logger.error(f'Ошибка определения даты регистрации домена {domain}: {e}')
            return None

    return wrapper


@_with_semaphore
# @_with_attempts
@_with_sleep
@_with_exception_handler
async def get(domain: str) -> Optional[date]:
    domain = top_level_domain(domain)

    data = await asyncio.to_thread(
        whois.whois, domain, quiet = True, ignore_socket_errors = False, timeout = 10
    )
    created = data.creation_date
    dates = created if isinstance(created, list) else [created]
    dates = [date(value.year, value.month, value.day) for value in dates if isinstance(value, date)]
    if not dates:
        return None
    registered = min(dates)
    return registered
