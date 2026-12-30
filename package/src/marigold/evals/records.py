"""What a loader yields."""

from dataclasses import dataclass, field


@dataclass
class Row:
    """One question put to the application, and the answer hoped for.

    input holds request fields by name. expected is whatever the
    dataset's scores compare an output with.
    """

    id: str
    input: dict
    expected: object = None


@dataclass
class Document:
    """Data the application needs before the first row, such as the texts
    that a search looks through."""

    id: str
    data: dict = field(default_factory=dict)
