import re
from datetime import date
from typing import Optional
from bs4 import BeautifulSoup

from utils.get_page import get as get_page
from utils.utils import top_level_domain

__all__ = ['get']


def extract_date_html(html: str) -> Optional[date]:
    field = re.compile(
        r'^\s*(?:creation\s+date|domain\s+created|created|дата\s+регистрации|создан)'
        r'\s*\.*\s*:\s*(\d{4})[-.](\d{2})[-.](\d{2})(?=$|[T\s])',
        re.IGNORECASE,
    )

    for block in BeautifulSoup(html, 'html.parser').select('pre.raw-domain-info-pre'):
        text = block.get_text().replace('\\n', '\n')

        for line in text.splitlines():
            match = field.match(line)

            if match:
                try:
                    groups = match.groups()
                    return date(*(int(part) for part in groups))
                except ValueError:
                    continue
    else:
        return None


async def get(domain: str) -> Optional[date]:
    domain = top_level_domain(domain)
    url = f'https://whois.ru/{domain}'
    page = await get_page(url, 'whois.ru')
    return extract_date_html(page.html)
