"""Record types yielded by loaders."""

from dataclasses import dataclass, field


@dataclass
class Row:
    """A test case.

    input      request fields
    expected   reference answer, in the form its scores require
    """

    id: str
    input: dict
    expected: object = None


@dataclass
class Document:
    """Data that the outputs of the Rows depend on, such as a text to be found."""

    id: str
    data: dict = field(default_factory=dict)
