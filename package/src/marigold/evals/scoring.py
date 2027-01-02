"""Score functions.

A score takes an output and a reference answer and returns a number from
0 to 1. Ranking scores take a cut-off, as in ndcg@10. Register new
functions in SCORES or RANKING_SCORES.
"""

import math

from typing import Callable


def _text(value) -> str:
    return " ".join(str(value).split()).casefold()


def exact(output, expected) -> float:
    """1 if the texts match, ignoring case and whitespace."""
    return float(_text(output) == _text(expected))


def contains(output, expected) -> float:
    """1 if the output contains the reference text."""
    return float(_text(expected) in _text(output))


def number(output, expected) -> float:
    """1 if the numbers are equal within 1e-6, relative."""
    try:
        return float(math.isclose(float(output), float(expected), rel_tol=1e-6, abs_tol=1e-9))
    except (TypeError, ValueError):
        return 0.0


def _relevant(expected: dict) -> dict:
    return {str(id): relevance for id, relevance in expected.items() if relevance > 0}


def ndcg(output: list, expected: dict, k: int) -> float:
    """Normalised discounted cumulative gain at k."""
    relevant = _relevant(expected)
    gain = sum(relevant.get(id, 0) / math.log2(place + 2) for place, id in enumerate(output[:k]))
    best = sorted(relevant.values(), reverse=True)[:k]
    most = sum(relevance / math.log2(place + 2) for place, relevance in enumerate(best))
    return gain / most if most else 0.0


def recall(output: list, expected: dict, k: int) -> float:
    """Proportion of relevant items in the first k."""
    relevant = _relevant(expected)
    return len(relevant.keys() & set(output[:k])) / len(relevant) if relevant else 0.0


def precision(output: list, expected: dict, k: int) -> float:
    """Proportion of the first k items that are relevant."""
    return len(_relevant(expected).keys() & set(output[:k])) / k


def mrr(output: list, expected: dict, k: int) -> float:
    """Reciprocal rank of the first relevant item."""
    relevant = _relevant(expected)
    return next((1 / place for place, id in enumerate(output[:k], 1) if id in relevant), 0.0)


SCORES = {"exact": exact, "contains": contains, "number": number}
RANKING_SCORES = {"ndcg": ndcg, "recall": recall, "precision": precision, "mrr": mrr}


def cut_off(names: list[str], default: int = 10) -> int:
    """Return the largest k of the named scores."""
    return max((int(k) for name in names if (k := name.partition("@")[2]).isdigit()), default=default)


def find_score(name: str) -> Callable:
    """Return the function for a score name, for example "contains" or "ndcg@10"."""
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
