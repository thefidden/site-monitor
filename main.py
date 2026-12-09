from __future__ import annotations

import argparse
import asyncio

from playwright.async_api import async_playwright, Route

from classes.host import Host
from classes.const import Const


def print_host(host: Host) -> None:
    print('Хост', host.hostname)
    print('\tСканировано внутренних страниц:', len(host.pages('all')))
    print('\tIPv4:', host.ip)
    print('\tИНН:', host.check_requisite('inn'))
    print('\tОГРН:', host.check_requisite('ogrn'))
    print('\tНазвание компании:', host.contains_company_name)
    print('\tПравила оплаты:', host.contains_payment_rules)
    print('\tСсылки:', list(host.links)[:50])

    # for number, link in enumerate(host.links, 1):
    #     print(f'\t\t{number}: {link}')

async def block_unneeded_resources(route: Route) -> None:
    if route.request.resource_type in {'media', 'image', 'stylesheet', 'font'}:
        await route.abort()
    else:
        await route.continue_()


async def main(hosts: list[Host]) -> None:
    Const.TAB_LIMIT = asyncio.Semaphore(Const.MAX_TABS)

    async with async_playwright() as playwright:
        try:
            Const.BROWSER_CHROMIUM = await playwright.chromium.launch(
                headless=False,
                chromium_sandbox=True,
                args=[
                    '--blink-settings=imagesEnabled=false',
                    '--autoplay-policy=document-user-activation-required',
                    '--disable-gpu',
                    '--disable-software-rasterizer',
                    '--disable-dev-shm-usage',
                    '--disable-extensions',
                    '--disable-component-extensions-with-background-pages',
                    '--disable-background-networking',
                    '--disable-sync',
                    '--disable-translate',
                    '--mute-audio',
                    '--disable-default-apps',
                    '--no-first-run',
                    '--disable-background-timer-throttling',
                    '--disable-backgrounding-occluded-windows',
                    '--disable-renderer-backgrounding',
                    '--wm-window-animations-disabled'
                ]
            )
            Const.BROWSER_CONTEXT = await Const.BROWSER_CHROMIUM.new_context(
                service_workers='block'
            )
            await Const.BROWSER_CONTEXT.route('**/*', block_unneeded_resources)

            await asyncio.gather(
                *(
                    task
                    for host in hosts
                    for task in (host.resolve_dns(), host.load_pages(max_pages=25))
                )
            )

            for host in hosts:
                print_host(host)

        except Exception as e:
            print(f'Ошибка выполнения программы: {e}')

        finally:
            if Const.BROWSER_CONTEXT is not None:
                await Const.BROWSER_CONTEXT.close()
            if Const.BROWSER_CHROMIUM is not None:
                await Const.BROWSER_CHROMIUM.close()

            Const.BROWSER_CONTEXT = None
            Const.BROWSER_CHROMIUM = None
            Const.TAB_LIMIT = None


if __name__ == "__main__":
    argparse.ArgumentParser(description="Сверка реквизитов из websites_ip.csv").parse_args()
    hosts = list(Host.import_csv_bulk("websites_ip.csv"))
    asyncio.run(main(hosts))
