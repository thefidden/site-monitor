import json
from hashlib import sha256
from pathlib import Path
from functools import wraps

from classes.download_response import DownloadResponse
from classes.page_response import PageResponse
from classes.const import Const

__all__ = ['read']


def _with_url_blacklist(func: callable):
    """Проверить, что ссылка не находится в черном списке ссылок"""

    @wraps(func)
    def wrapper(url: str, host: str):
        if url not in Const.URL_BLACKLIST:
            return func(url, host)
        else:
            return None

    return wrapper


@_with_url_blacklist
def read(url: str, host: str) -> PageResponse | DownloadResponse | None:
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
        print(f'Ошибка чтения файла для {url}: {e}')
        return None
