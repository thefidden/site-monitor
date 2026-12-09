import asyncio
import dns.resolver
import dns.asyncresolver
import dns.exception
import random
from functools import wraps

__all__ = ['resolve_dns']

_RESOLVE_LIMIT = asyncio.Semaphore(1)
_ATTEMPTS = 5
_SLEEP_MIN_SEC = 0.5
_SLEEP_MAX_SEC = 0.75


def _with_resolve_limit(func):
    """Ограничить кол-во одновременных запросов к резолверу DNS"""

    @wraps(func)
    async def wrapper(*args, **kwargs):
        async with _RESOLVE_LIMIT:
            return await func(*args, **kwargs)

    return wrapper


def _with_sleep(func):
    """Ожидать после запроса, секунд"""

    @wraps(func)
    async def wrapper(*args, **kwargs):
        result = await func(*args, **kwargs)
        sleep_time = random.randint(int(_SLEEP_MIN_SEC * 100), int(_SLEEP_MAX_SEC * 100)) / 100
        await asyncio.sleep(sleep_time)
        return result

    return wrapper


def _with_attempts(func):
    """Ограничить кол-во попыток получения успешного ответа на запрос"""

    @wraps(func)
    async def wrapper(*args, **kwargs):
        for _ in range(_ATTEMPTS):
            if result := await func(*args, **kwargs):
                return result
        else:
            return ''

    return wrapper


@_with_attempts
@_with_resolve_limit
@_with_sleep
async def resolve_dns(host: str) -> str:
    try:
        answer = await dns.asyncresolver.resolve(host, 'A')
        return answer[0].to_text()
    except (dns.exception.DNSException, OSError):
        return ''
