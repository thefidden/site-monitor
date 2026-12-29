from __future__ import annotations

import argparse
import logging
from playwright.async_api import async_playwright

import var
from const import *
from classes.host import Host
from utils.css_selector_blacklist import import_blacklist as import_css_selector_blacklist
from utils.logger import setup_logger
from utils.url_blacklist import import_blacklist as import_url_blacklist

logger = logging.getLogger('logger.' + __name__)


def print_host(host: Host) -> None:
    responses = [page.response for page in host.pages('all')]

    logger.info(f'Хост: {host.hostname}')
    logger.info(f'\tIPv4: {host.ip}')

    logger.info(f'\tОбнаружено ссылок: {host.count_links("all")}')
    logger.info(f'\tВнутренние ссылки: {host.count_links("internal")} из {host.count_links("all")}')

    logger.info(f'\tСканировано страниц: {host.count_links("page")}')
    logger.info(f'\tСканировано документов: {host.count_links("download")}')

    logger.info(f'\tУспешные ответы: {sum(response.ok for response in responses)} из {len(responses)}')

    logger.info(f'\tИНН: {host.find_inn()}')
    logger.info(f'\tОГРН: {host.find_ogrn()}')

    logger.info(f'\tНазвание компании: {host.contains_company_name}')
    logger.info(f'\tПравила оплаты: {host.contains_payment_rules}')
    logger.info(f'\tПользовательское соглашение: {host.contains_user_agreement}')
    logger.info(f'\tКопирайт на сайте: {host.contains_copyright}')

    logger.info(
        '\tДата регистрации домена: ' +
        f"{host.registry_date.strftime('%d.%m.%Y') if host.registry_date else 'Нет данных'}"
    )


async def main():
    setup_logger()
    import_url_blacklist()
    import_css_selector_blacklist()

    hosts: list[Host] = \
        Host.import_csv(Path(BASE_DIR, 'websites_ip.csv').resolve(), encoding = "cp1251")

    async with async_playwright() as playwright:
        var.PLAYWRIGHT = playwright

        try:
            await asyncio.gather(
                *(
                    task
                    for host in hosts
                    for task in
                    (
                        host.resolve_dns(),
                        host.get_registry_date(),
                        host.load_links(max_pages = 200),
                    )
                )
            )

            logger.info(f'Отчет сохранен: {Host.export_to_excel()}')

            for host in hosts:
                print_host(host)

        except Exception as e:
            logger.exception(f'Ошибка выполнения программы: {e}')
            return await main()

        finally:
            var.PLAYWRIGHT = None


if __name__ == "__main__":
    argparse.ArgumentParser(description = "Сканирование сайтов из websites_ip.csv").parse_args()
    asyncio.run(main())
