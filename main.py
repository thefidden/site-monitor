from __future__ import annotations

import argparse
import asyncio

from playwright.async_api import async_playwright, Route
from pathlib import Path

from classes.host import Host
from classes.const import Const


def print_host(host: Host) -> None:
    pages = host.pages('internal')
    responses = [page.response for page in pages]
    print('Хост', host.hostname)
    print('\tПроверено внутренних страниц:', len(pages))
    print('\tОтветов HTTP 200:', sum(response is not None and response.status_code == 200 for response in responses))
    print('\tОтветов с другим HTTP-статусом:',
          sum(response is not None and response.status_code != 200 for response in responses))
    print('\tБез сохранённого ответа:', sum(response is None for response in responses))
    print('\tIPv4:', host.ip)
    print('\tИНН:', host.check_inn())
    print('\tОГРН:', host.check_ogrn())
    print('\tНазвание компании:', host.contains_company_name)
    print('\tПравила оплаты:', host.contains_payment_rules)
    print('\tКопирайт на сайте:', host.contains_copyright)
    print('\tСсылки:', list(host.links)[:50])


async def main() -> None:
    Const.TAB_LIMIT = asyncio.Semaphore(Const.MAX_TABS)
    Const.BASE_DIR = Path.cwd()
    Const.USER_PROFILES_DIR = Path(Const.BASE_DIR, 'user-profile')

    hosts = list(Host.import_csv_bulk("websites_ip.csv"))

    async with async_playwright() as playwright:
        Const.PLAYWRIGHT = playwright

        try:
            await asyncio.gather(
                *(
                    task
                    for host in hosts
                    for task in (host.resolve_dns(), host.load_pages(max_pages = 25))
                )
            )

            for host in hosts:
                print_host(host)

        except Exception as e:
            print(f'Ошибка выполнения программы: {e}')

        finally:
            for host, context in Const.HOST_BROWSER_CONTEXTS:
                if context is not None:
                    await context.close()

            Const.PLAYWRIGHT = None


if __name__ == "__main__":
    argparse.ArgumentParser(description = "Сверка реквизитов из websites_ip.csv").parse_args()
    asyncio.run(main())
