from __future__ import annotations

import logging
import argparse
from typing import Optional
from playwright.async_api import async_playwright

import var
import const
from const import *
from classes.host import Host
from utils.css_selector_blacklist import import_blacklist as import_css_selector_blacklist
from utils.logger import setup_logger
from utils.url_blacklist import import_blacklist as import_url_blacklist

logger = logging.getLogger('logger.' + __name__)


def parse_args(argv: Optional[list[str]]) -> None:
    parser = argparse.ArgumentParser()

    parser.add_argument(
        '--max-links-per-website',
        dest = 'max_links_per_website',
        type = int,
        default = 50,
        help = 'Лимит сканированных внутренних ссылок сайта',
    )

    parser.add_argument(
        '--with-url-blacklist',
        dest = 'with_url_blacklist',
        action = 'store_true',
        help = 'Применение черных списков ссылок при сканировании страниц'
    )

    parser.add_argument(
        '--with-css-selector-blacklist',
        dest = 'with_css_selector_blacklist',
        action = 'store_true',
        help = 'Применение черных списков CSS-селекторов при сканировании страниц'
    )

    parser.add_argument(
        '--with-saved-data',
        dest = 'with_saved_data',
        action = 'store_true',
        help = 'Применение сохраненных ответов при сканировании страниц'
    )

    parser.add_argument(
        '--mode',
        type = str,
        choices = ['aggressive', 'passive'],
        default = 'aggressive',
        help = 'Режим работы скрипта.'
               ' aggressive: Агрессивное сканирование сайтов, нацеленное на быстрый экспорт отчета.'
               ' passive: Пассивное сканирование сайтов, нацеленное на продолжительное цикличное сканирование сайтов и регулярный экспорт отчета.'
    )

    parser.add_argument(
        '--proxy',
        type = str,
        dest = 'proxies',
        action = 'append',
        default = [],
        help = 'Прокси-сервер без авторизации для отправления запросов к сайтам.'
               ' Может быть указано несколько прокси-серверов.'
               ' Каждый указывается через параметр --proxy.'
               ' Пример прокси-сервера: http://127.0.0.1:50000'
    )

    args = parser.parse_args(argv)

    const.MODE = args.mode
    const.MAX_LINKS_PER_WEBSITE = args.max_links_per_website
    const.WITH_URL_BLACKLIST = args.with_url_blacklist
    const.WITH_CSS_SELECTOR_BLACKLIST = args.with_css_selector_blacklist
    const.WITH_SAVED_DATA = args.with_saved_data

    const.BROWSER_PROXIES = \
        list(map(lambda proxy: {'server': proxy}, args.proxies)) + [None]

    const.GET_LINK_SLEEP_SEC_MIN, const.GET_LINK_SLEEP_SEC_MAX = \
        (3, 5) if const.MODE == 'aggressive' else (30, 35)

    const.GET_LINK_ATTEMPTS = len(const.BROWSER_PROXIES)

    logger.info(f'Применение параметра запуска --with-url-blacklist={args.with_url_blacklist}')
    logger.info(f'Применение параметра запуска --with-css-selector-blacklist={args.with_css_selector_blacklist}')
    logger.info(f'Применение параметра запуска --with-saved-data={args.with_saved_data}')
    logger.info(f'Применение параметра запуска --max-pages={args.max_links_per_website}')
    logger.info(f'Применение параметра запуска --mode={args.mode}')

    for proxy in args.proxies:
        logger.info(f'Применение параметра запуска --proxy={proxy}')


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


async def scan_aggressive() -> None:
    import_url_blacklist()
    import_css_selector_blacklist()

    hosts: list[Host] = \
        Host.import_csv(Path(BASE_DIR, 'websites_ip.csv').resolve(), encoding = "cp1251")

    try:
        await asyncio.gather(
            *(
                task
                for host in hosts
                for task in
                (
                    host.resolve_dns(),
                    host.get_registry_date(),
                    host.load_links(),
                )
            )
        )

        logger.info(f'Отчет сохранен: {Host.export_to_excel()}')

        for host in hosts:
            print_host(host)

    except Exception as e:
        logger.exception(f'Ошибка активного цикла программы: {e}')
        logger.info(f'Перезапуск активного цикла программы')
        return await scan_aggressive()


async def scan_passive() -> None:
    while True:
        import_url_blacklist()
        import_css_selector_blacklist()

        hosts: list[Host] = \
            Host.import_csv(Path(BASE_DIR, 'websites_ip.csv').resolve(), encoding = "cp1251")

        try:
            await asyncio.gather(
                *(
                    task
                    for host in hosts
                    for task in
                    (
                        host.resolve_dns(),
                        host.get_registry_date(),
                        host.load_links(),
                    )
                )
            )

            logger.info(f'Отчет сохранен: {Host.export_to_excel()}')

            for host in hosts:
                print_host(host)

        except Exception as e:
            logger.exception(f'Ошибка работы пассивного цикла программы: {e}')
            logger.info(f'Перезапуск пассивного цикла программы')
            return await scan_passive()


async def main(argv: Optional[list[str]] = None) -> None:
    setup_logger()
    parse_args(argv)

    async with async_playwright() as playwright:
        var.PLAYWRIGHT = playwright

        try:
            match const.MODE:
                case 'aggressive':
                    await scan_aggressive()
                case 'passive':
                    await scan_passive()

        except Exception as e:
            logger.exception(f'Ошибка выполнения программы: {e}')
            return await main(argv)

        finally:
            var.PLAYWRIGHT = None


if __name__ == "__main__":
    asyncio.run(main())
