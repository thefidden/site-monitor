from typing import NamedTuple


class DayMonthYear(NamedTuple):
    day: int
    month: int
    year: int

    def __str__(self):
        return f'{self.day}.{self.month}.{self.year}'
