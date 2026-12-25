from typing import NamedTuple, Literal


class ContainsCompanyNameResponse(NamedTuple):
    input_value: str
    result: Literal['Содержит', 'Не содержит']
    evidence: str

    def __str__(self) -> str:
        return {
            'input_value': self.input_value,
            'result': self.result,
            'evidence': self.evidence
        }.__str__()
