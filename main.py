from __future__ import annotations

import argparse
import asyncio

from playwright.async_api import async_playwright

from classes.host import Host
from classes.const import Const


def print_host(host: Host) -> None:
    print('Хост', host.hostname)
    print('\tКол-во страниц:', len(host.pages('all')))
    print('\tСсылки:', list(host.links))
    print('\tIPv4:', host.ip)
    print('\tИНН:', host.check_requisite('inn'))
    print('\tОГРН:', host.check_requisite('ogrn'))
    print('\tНазвание компании:', host.check_company_name())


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
            Const.BROWSER_CONTEXT = await Const.BROWSER_CHROMIUM.new_context()

            await asyncio.gather(*(host.load_pages(depth=2) for host in hosts))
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
