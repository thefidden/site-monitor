class LimitedList(list):
    def __init__(self, max_len: int, iterable=()) -> None:
        self.max_len = max_len
        super().__init__()
        self.extend(iterable)

    def append(self, __object) -> 'LimitedList':
        if len(self) < self.max_len:
            super().append(__object)

        return self

    @property
    def limit_reached(self) -> bool:
        return len(self) >= self.max_len
