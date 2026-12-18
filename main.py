from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

from classes.const import Const
from classes.host import Host


def print_host(host: Host) -> None:
    responses = [page.response for page in host.pages('all')]

    print('Хост', host.hostname)
    print('\tIPv4:', host.ip)

    print('\tОбнаружено ссылок:', host.count_links('all'))
    print('\tВнутренние ссылки:', host.count_links('internal'), 'из', host.count_links('all'))

    print('\tСканировано страниц:', host.count_links('page'))
    print('\tСканировано документов:', host.count_links('download'))

    print('\tУспешные ответы:', sum(response.ok for response in responses), 'из', len(responses))

    print('\tИНН:', host.check_inn())
    print('\tОГРН:', host.check_ogrn())

    print('\tНазвание компании:', host.contains_company_name)
    print('\tПравила оплаты:', host.contains_payment_rules)
    print('\tПользовательское соглашение:', host.contains_user_agreement)
    print('\tКопирайт на сайте:', host.contains_copyright)


async def main() -> None:
    Const.BASE_DIR = Path.cwd()
    Const.USER_PROFILES_DIR = Path(Const.BASE_DIR, 'user-profile')

    hosts: list[Host] = list(Host.import_csv_bulk("websites_ip.csv", encoding = "cp1251"))

    async with async_playwright() as playwright:
        Const.PLAYWRIGHT = playwright

        try:
            await asyncio.gather(
                *(
                    task
                    for host in hosts
                    for task in (host.resolve_dns(), host.load_links(max_pages = 200))
                )
            )

            print(f'Отчет сохранен: {Host.export_to_excel()}')

            for host in hosts:
                print_host(host)

        except Exception as e:
            print(f'Ошибка выполнения программы: {e}')

        finally:
            Const.PLAYWRIGHT = None


if __name__ == "__main__":
    argparse.ArgumentParser(description = "Сверка реквизитов из websites_ip.csv").parse_args()
    asyncio.run(main())
