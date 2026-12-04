import argparse
import asyncio
from typing import Literal

from playwright.async_api import Browser, async_playwright

from classes import page as page_runtime
from classes.host import Host
from classes.requisite import RequisitesCheck, check_requisites
from utils import print_requisites

BROWSER_CHROMIUM: Browser | None = None


def get_browser(browser: Literal["chromium"]) -> Browser:
    match browser:
        case "chromium":
            if BROWSER_CHROMIUM is None:
                raise RuntimeError("Браузер Chromium еще не запущен")
            return BROWSER_CHROMIUM

        case _:
            raise ValueError("Указано некорректное название браузера")


async def check_host(host: Host) -> RequisitesCheck:
    ip = await asyncio.to_thread(lambda: host.ip)

    print(f"Хост {host.hostname}, IPv4 {ip}:")

    number = 0
    async for page in host.search_pages():
        number += 1
        print(f"{host.hostname} — {number}: {page}")

        await page.load_response()

    return await asyncio.to_thread(
        check_requisites, host.pages("Internal"), host.inn_trusted, host.ogrn_trusted
    )


async def main(hosts: list[Host]) -> None:
    global BROWSER_CHROMIUM

    page_runtime.TAB_LIMIT = asyncio.Semaphore(page_runtime.MAX_TABS)

    async with async_playwright() as playwright:
        try:
            BROWSER_CHROMIUM = await playwright.chromium.launch(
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
            page_runtime.BROWSER_CONTEXT = await BROWSER_CHROMIUM.new_context()
            checks = await asyncio.gather(*(check_host(host) for host in hosts))

            for host, check in zip(hosts, checks, strict=True):
                print_requisites(host.hostname, check)
                print()

        except Exception as e:
            print(f'Ошибка выполнения программы: {e}')

        finally:
            if page_runtime.BROWSER_CONTEXT is not None:
                await page_runtime.BROWSER_CONTEXT.close()
            if BROWSER_CHROMIUM is not None:
                await BROWSER_CHROMIUM.close()

            page_runtime.BROWSER_CONTEXT = None
            BROWSER_CHROMIUM = None


if __name__ == "__main__":
    argparse.ArgumentParser(description="Сверка реквизитов из websites_ip.csv").parse_args()
    hosts = list(Host.import_csv_bulk("websites_ip.csv"))
    asyncio.run(main(hosts))
