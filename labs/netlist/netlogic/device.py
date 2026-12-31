"""The device under study: answers questions, never shows its insides."""


class BlackBox:
    """A logic cell with up to four pins. Only query() is available to the learner."""

    def __init__(self, truth: int, constants=(None, None, None, None)):
        if type(truth) is not int or not 0 <= truth < 1 << 16:
            raise ValueError("A four-pin cell has 16 answer bits")
        self.__truth = truth
        self.constants = tuple(constants)
        self.queries = []

    def rows(self):
        """Pin patterns that can occur: a pin tied to 0 or 1 never changes."""
        return [
            r
            for r in range(16)
            if all(c is None or (r >> i & 1) == c for i, c in enumerate(self.constants))
        ]

    def query(self, row: int) -> int:
        if row not in self.rows():
            raise ValueError("This pin pattern cannot occur")
        self.queries.append(row)
        return self.__truth >> row & 1
