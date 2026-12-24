import requests
import asyncio
import random
import whois
from datetime import date
from functools import wraps
from typing import Optional

from classes.day_month_year import DayMonthYear

__all__ = ['get']

_SEMAPHORE = asyncio.Semaphore(1)
_ATTEMPTS = 3
_SLEEP_MIN_TIME = 0.5
_SLEEP_MAX_TIME = 0.75


def _with_semaphore(func: callable):
    @wraps(func)
    async def wrapper(domain: str) -> Optional[DayMonthYear]:
        async with _SEMAPHORE:
            return await func(domain)

    return wrapper


def _with_attempts(func: callable):
    @wraps(func)
    async def wrapper(domain: str) -> Optional[DayMonthYear]:
        for _ in range(_ATTEMPTS):
            if (result := await func(domain)) is not None:
                return result
        else:
            return None

    return wrapper


def _with_sleep(func: callable):
    @wraps(func)
    async def wrapper(domain: str) -> Optional[DayMonthYear]:
        result: Optional[DayMonthYear] = await func(domain)

        sleep_time = random.uniform(_SLEEP_MIN_TIME, _SLEEP_MAX_TIME)
        await asyncio.sleep(sleep_time)

        return result

    return wrapper


def _with_exception_handler(func: callable):
    @wraps(func)
    async def wrapper(domain: str) -> Optional[DayMonthYear]:
        try:
            return await func(domain)
        except Exception as e:
            print(f'Ошибка определения даты регистрации домена {domain}: {e}')
            return None

    return wrapper


@_with_semaphore
@_with_attempts
@_with_sleep
@_with_exception_handler
async def get(domain: str) -> Optional[DayMonthYear]:
    url = f'https://rdap.org/domain/{domain}'
    response = \
        await asyncio.to_thread(lambda: requests.get(url, timeout = 10))
    response.raise_for_status()
    data = response.json()

    for event in data.get('events', []):
        if event.get('eventAction', '').lower() == 'registration' and event.get('eventDate'):
            registered = date.fromisoformat(event['eventDate'][:10])
            return DayMonthYear(day = registered.day, month = registered.month, year = registered.year)

    return None


async def main():
    domain = 'donatov.net'
    print(await get(domain))


if __name__ == '__main__':
    asyncio.run(main())
