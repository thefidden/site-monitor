import asyncio
import dns.asyncresolver
import random
import logging
from dns.exception import DNSException
from functools import wraps

__all__ = ['resolve']

_SEMAPHORE = asyncio.Semaphore(1)
_ATTEMPTS = 5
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


def _with_attempts(func):
    """Ограничить кол-во попыток получения успешного ответа на запрос"""

    @wraps(func)
    async def wrapper(domain: str) -> str:
        for _ in range(_ATTEMPTS):
            if result := await func(domain):
                return result
        else:
            return ''

    return wrapper


def _with_sleep(func):
    """Ожидать после запроса, секунд"""

    @wraps(func)
    async def wrapper(domain: str) -> str:
        result = await func(domain)
        sleep_time = random.uniform(_SLEEP_MIN_SEC, _SLEEP_MAX_SEC)
        await asyncio.sleep(sleep_time)
        return result

    return wrapper


def _with_exception_handler(func: callable):
    """Обрабатывать исключения"""

    @wraps(func)
    async def wrapper(domain: str) -> str:
        try:
            return await func(domain)

        except (DNSException, OSError) as e:
            logger.error(f'Ошибка определения IPv4 домена {domain}: {e}')
            return ''

    return wrapper


@_with_attempts
@_with_resolve_limit
@_with_sleep
@_with_exception_handler
async def resolve(domain: str) -> str:
    """Определить IPv4 при помощи `dns.asyncresolver.resolve`"""

    answer = await dns.asyncresolver.resolve(domain, 'A')
    return answer[0].to_text()
