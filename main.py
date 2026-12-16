from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

from classes.const import Const
from classes.host import Host
from utils.utils import read_url_blacklist


def print_host(host: Host) -> None:
    pages = host.pages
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
    print('\tПользовательское соглашение на сайте:', host.contains_user_agreement)
    print('\tСсылки:', list(host.links)[:50])


async def main() -> None:
    max_tabs = 5
    Const.TAB_LIMIT = asyncio.Semaphore(max_tabs)
    Const.BASE_DIR = Path.cwd()
    Const.USER_PROFILES_DIR = Path(Const.BASE_DIR, 'user-profile')
    Const.URL_BLACKLIST = read_url_blacklist()

    hosts = list(Host.import_csv_bulk("websites_ip.csv", encoding = "cp1251"))

    async with async_playwright() as playwright:
        Const.PLAYWRIGHT = playwright

        try:
            await asyncio.gather(
                *(
                    task
                    for host in hosts
                    for task in (host.resolve_dns(), host.load_links(max_pages = 50))
                )
            )

            for host in hosts:
                print_host(host)

        except Exception as e:
            print(f'Ошибка выполнения программы: {e}')

        finally:
            Const.PLAYWRIGHT = None


if __name__ == "__main__":
    argparse.ArgumentParser(description = "Сверка реквизитов из websites_ip.csv").parse_args()
    asyncio.run(main())
