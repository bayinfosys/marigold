"""Scores: named functions of an output and the expected answer.

Each returns a number, 1 at best and 0 at worst, which is averaged over
the rows. Those of a ranking take the best k, written as in ndcg@10.
To add one, write a function and list it in SCORES or RANKING_SCORES.
"""

import math

from typing import Callable


def _text(value) -> str:
    return " ".join(str(value).split()).casefold()


def exact(output, expected) -> float:
    """The texts are the same, apart from case and spacing."""
    return float(_text(output) == _text(expected))


def contains(output, expected) -> float:
    """The expected text is somewhere in the output."""
    return float(_text(expected) in _text(output))


def number(output, expected) -> float:
    """The numbers are equal, to one part in a million."""
    try:
        return float(math.isclose(float(output), float(expected), rel_tol=1e-6, abs_tol=1e-9))
    except (TypeError, ValueError):
        return 0.0


def _relevant(expected: dict) -> dict:
    return {str(id): relevance for id, relevance in expected.items() if relevance > 0}


def ndcg(output: list, expected: dict, k: int) -> float:
    """1 when the most relevant items come first."""
    relevant = _relevant(expected)
    gain = sum(relevant.get(id, 0) / math.log2(place + 2) for place, id in enumerate(output[:k]))
    best = sorted(relevant.values(), reverse=True)[:k]
    most = sum(relevance / math.log2(place + 2) for place, relevance in enumerate(best))
    return gain / most if most else 0.0


def recall(output: list, expected: dict, k: int) -> float:
    """The share of the relevant items that are in the first k."""
    relevant = _relevant(expected)
    return len(relevant.keys() & set(output[:k])) / len(relevant) if relevant else 0.0


def precision(output: list, expected: dict, k: int) -> float:
    """The share of the first k that is relevant."""
    return len(_relevant(expected).keys() & set(output[:k])) / k


def mrr(output: list, expected: dict, k: int) -> float:
    """1 over the place of the first relevant item."""
    relevant = _relevant(expected)
    return next((1 / place for place, id in enumerate(output[:k], 1) if id in relevant), 0.0)


SCORES = {"exact": exact, "contains": contains, "number": number}
RANKING_SCORES = {"ndcg": ndcg, "recall": recall, "precision": precision, "mrr": mrr}


def find_score(name: str) -> Callable:
    """The function for a name such as "contains" or "ndcg@10"."""
    if name in SCORES:
        return SCORES[name]

    base, _, k = name.partition("@")

    if base in RANKING_SCORES and k.isdigit() and int(k) > 0:
        ranking = RANKING_SCORES[base]

        def at_k(output, expected):
            if not isinstance(output, list) or not isinstance(expected, dict):
                raise ValueError(
                    f"{name} compares a list of ids with judged ids; the output is a "
                    f"{type(output).__name__}. `output` says where the ids are in an answer"
                )
            unique = list(dict.fromkeys(str(id) for id in output))
            return ranking(unique, expected, int(k))

        return at_k

    raise ValueError(
        f"no score '{name}'; there are: {', '.join(SCORES)}, "
        + ", ".join(f"{base}@10" for base in RANKING_SCORES)
    )
