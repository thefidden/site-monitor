import logging
import random
import socket
from functools import wraps

from const import *

__all__ = ['resolve']

_SEMAPHORE = asyncio.Semaphore(1)
_ATTEMPTS = 3
_SLEEP_MIN_SEC = 0.5
_SLEEP_MAX_SEC = 0.75

logger = logging.getLogger('logger.' + __name__)


def _with_resolve_limit(func):
    """Ограничить кол-во одновременных запросов к резолверу DNS"""

    @wraps(func)
    async def wrapper(domain: str) -> str:
        async with _SEMAPHORE:
            return await func(domain)

    return wrapper


def _with_attempts(func: callable):
    """Ограничить кол-во попыток получения успешного ответа на запрос"""

    @wraps(func)
    async def wrapper(domain: str) -> str:
        for _ in range(_ATTEMPTS):
            if result := await func(domain):
                return result
        else:
            return ''

    return wrapper


def _with_sleep(func: callable):
    """Ожидать после запроса, секунд"""

    @wraps(func)
    async def wrapper(domain: str) -> str:
        result = await func(domain)
        sleep_time = random.uniform(_SLEEP_MIN_SEC, _SLEEP_MAX_SEC)
        await asyncio.sleep(sleep_time)
        return result

    return wrapper


def _with_exception_handler(func: callable):
    @wraps(func)
    async def wrapper(domain: str) -> str:
        try:
            return await func(domain)

        except socket.gaierror as e:
            logger.error(f'Ошибка определения IPv4 домена {domain}: {e}')
            return ''

    return wrapper


@_with_resolve_limit
@_with_attempts
@_with_sleep
@_with_exception_handler
async def resolve(domain: str) -> str:
    results = socket.getaddrinfo(domain, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
    return results[0][4][0]

