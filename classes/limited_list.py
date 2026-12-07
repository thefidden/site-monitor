class LimitedList(list):
    def __init__(self, max_len: int, iterable=()) -> None:
        self.max_len = max_len
        super().__init__()
        self.extend(iterable)

    def append(self, __object):
        if len(self) >= self.max_len:
            return
        super().append(__object)

    @property
    def limit_reached(self) -> bool:
        return len(self) >= self.max_len
