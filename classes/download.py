from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from classes.download_response import DownloadResponse
from classes.link import Link
from utils.utils import find_inn_text, find_ogrn_text, contains_payment_rules_text, contains_user_agreement_text

if TYPE_CHECKING:
    from classes.host import Host


class Download(Link):
    def __init__(self, url: str, host: Host) -> None:
        super().__init__(url, host)

    def save(self, response: DownloadResponse) -> Literal['Success', 'Failure']:
        try:
            if not response: raise ValueError('Передан пустой ответ')
            if not isinstance(response, DownloadResponse): raise TypeError('Ответ не принадлежит DownloadResponse')

            file = Path(self._response_path)
            data = {
                'initial_url': response.initial_url,
                'final_url': response.final_url,
                'text': response.text
            }

            file.parent.mkdir(parents = True, exist_ok = True)
            file.write_text(
                json.dumps(data, ensure_ascii = False, indent = 4),
                encoding = 'utf-8'
            )

            print(f'Ответ от документа {self.url} сохранен в {file.resolve()}')
            return 'Success'

        except Exception as e:
            print(f'Ошибка Download().save: {e}')
            return 'Failure'

    @property
    def response(self) -> DownloadResponse | None:
        try:
            file = Path(self._response_path)

            if not file.exists():
                return None

            text = file.read_text()
            json_obj = json.loads(text)

            return DownloadResponse(
                initial_url = json_obj['initial_url'],
                final_url = json_obj['final_url'],
                text = json_obj['text']
            )

        except Exception as e:
            print(f'Ошибка Download().response: {e}')
            return None

    @property
    def is_successful(self) -> bool:
        return Path(self._response_path).exists()

    @property
    def inn_found(self) -> set[str]:
        try:
            return find_inn_text(self.response.text)
        except:
            return set()

    @property
    def ogrn_found(self) -> set[str]:
        try:
            return find_ogrn_text(self.response.text)
        except:
            return set()

    @property
    def contains_payment_rules(self) -> bool:
        try:
            return contains_payment_rules_text(self.response.text)
        except:
            return False

    @property
    def contains_user_agreement(self) -> bool:
        try:
            return contains_user_agreement_text(self.response.text)
        except:
            return False
