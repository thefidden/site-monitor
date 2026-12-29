import logging
import asyncio
import random
from datetime import date
from functools import wraps
from typing import Optional

import requests

from utils.utils import top_level_domain

logger = logging.getLogger('logger.' + __name__)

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
        result: Optional[date] = await func(domain)

        sleep_time = random.uniform(_SLEEP_TIME_MIN, _SLEEP_TIME_MAX)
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
    url = f'https://rdap.org/domain/{domain}'
    response = \
        await asyncio.to_thread(requests.get, url = url, timeout = 10)
    response.raise_for_status()
    data = response.json()

    for event in data.get('events', []):
        if event.get('eventAction', '').lower() == 'registration' and event.get('eventDate'):
            registered = date.fromisoformat(event['eventDate'][:10])
            return registered

    return None


async def main():
    domain = 'donatov.net'
    logger.info(await get(domain))


if __name__ == '__main__':
    logging.basicConfig(level = logging.INFO)
    asyncio.run(main())
