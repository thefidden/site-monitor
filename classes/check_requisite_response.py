from typing import NamedTuple, Literal


class CheckRequisiteResponse(NamedTuple):
    input_value: str
    found_value: str
    evidence: str
    result: Literal['Совпадает', 'Не совпадает', 'Не найден', 'Нет данных', 'Не удалось проверить']

    def __str__(self) -> str:
        return {
            'input_value': self.input_value,
            'found_value': self.found_value,
            'evidence': self.evidence,
            'result': self.result
        }.__str__()
