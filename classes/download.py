from __future__ import annotations
import logging
from typing import Optional

import json
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from classes.response.download_response import DownloadResponse
from classes.link import Link
from utils.contains_payment_rules import contains_payment_rules_text
from utils.contains_user_agreement import contains_user_agreement_text

from utils.find_requisites import find_requisites_text

logger = logging.getLogger('logger.' + __name__)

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

            logger.info(f'Ответ от документа {self.url} сохранен в {file.resolve()}')
            return 'Success'

        except Exception as e:
            logger.error(f'Ошибка Download().save: {e}')
            return 'Failure'

    @property
    def response(self) -> Optional[DownloadResponse]:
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
            logger.error(f'Ошибка Download().response: {e}')
            return None

    @property
    def is_external(self) -> bool:
        return not self.host.owns_url(self.url) or \
            not self.host.owns_url(self.response.final_url)

    @property
    def is_internal(self) -> bool:
        return self.host.owns_url(self.url) and \
            self.host.owns_url(self.response.final_url)

    @property
    def is_ok(self) -> bool:
        return self.response is not None and bool(self.response.text)

    @cached_property
    def requisites_found(self) -> set[str]:
        try:
            return find_requisites_text(self.response.text)
        except:
            return set()

    @property
    def contains_payment_rules(self) -> tuple[bool, int]:
        try:
            return contains_payment_rules_text(self.response.text, self.url)
        except:
            return False, 0

    @property
    def contains_user_agreement(self) -> tuple[bool, int]:
        try:
            return contains_user_agreement_text(self.response.text, self.url)
        except:
            return False, 0
