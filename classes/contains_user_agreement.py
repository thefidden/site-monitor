from typing import NamedTuple, Literal


class ContainsUserAgreementResponse(NamedTuple):
    result: Literal['Содержит', 'Не содержит']
    evidence: str

    def __str__(self) -> str:
        return {
            'result': self.result,
            'evidence': self.evidence
        }.__str__()
