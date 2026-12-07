from typing import NamedTuple, Literal


class CheckRequisiteResponse(NamedTuple):
    value: str
    evidence: str
    result: Literal['Совпадает', 'Не совпадает', 'Не найден']

    def __str__(self) -> str:
        return {
            'value': self.value,
            'evidence': self.evidence,
            'result': self.result
        }.__str__()
