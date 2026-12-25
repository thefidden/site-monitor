import logging
import json
from functools import wraps
from typing import Optional, Union
from hashlib import sha256
from pathlib import Path

from classes.response.download_response import DownloadResponse
from classes.response.invalid_response import InvalidResponse
from classes.response.page_response import PageResponse

__all__ = ['read']

from utils.url_blacklist import is_blacklisted
from utils.utils import host_owns_url

logger = logging.getLogger('logger.' + __name__)


def _with_url_filter(func: callable):
    """Фильтровать ссылки при помощи черного списка"""

    @wraps(func)
    def wrapper(url: str, host: str) -> \
            Optional[Union[PageResponse, DownloadResponse, InvalidResponse]]:

        if is_blacklisted(url, host):
            logger.info(f'URL {url} | Пропуск ссылки из черного списка')
            return InvalidResponse(reason = 'blacklisted')

        elif not host_owns_url(url, host):
            logger.info(f'URL {url} | Пропуск внешней ссылки')
            return InvalidResponse(reason = 'external')

        else:
            return func(url, host)

    return wrapper

@_with_url_filter
def read(url: str, host: str) -> Optional[Union[PageResponse, DownloadResponse]]:
    try:
        url_hash = sha256(url.encode('utf-8')).hexdigest()
        file = Path('response', host, f'{url_hash}.json')

        if not file.exists():
            return None

        text = file.read_text(encoding = 'utf-8')
        json_obj: dict = json.loads(text)

        if 'html' in json_obj:
            return PageResponse(
                status_code = json_obj['status_code'],
                ok = json_obj['ok'],
                base_url = json_obj['base_url'],
                initial_url = json_obj['initial_url'],
                final_url = json_obj['final_url'],
                html = json_obj['html']
            )
        elif 'text' in json_obj:
            return DownloadResponse(
                initial_url = json_obj['initial_url'],
                final_url = json_obj['final_url'],
                text = json_obj['text']
            )

    except Exception as e:
        logger.error(f'Ошибка чтения файла для {url}: {e}')
        return None
