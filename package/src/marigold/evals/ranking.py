"""Ranking of documents by the similarity of their embeddings to a query's."""

from collections.abc import Iterable, Iterator

import numpy as np

# Queries compared at a time.
BATCH = 64


def _vectors(embeddings: Iterable[list[float]], count: int) -> np.ndarray:
    """Return unit vectors, one per line."""
    vectors = None

    for number, embedding in enumerate(embeddings):
        if vectors is None:
            vectors = np.empty((count, len(embedding)), dtype=np.float32)
        vectors[number] = embedding

    lengths = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.where(lengths == 0, 1, lengths)


def nearest(
    queries: list[list[float]], documents: Iterable[list[float]], ids: list[str], k: int,
) -> Iterator[list[str]]:
    """Yield the ids of the k nearest documents for each query, by cosine similarity.

    documents is read once and not held. ids are the documents' ids, in the
    same order.
    """
    stored = _vectors(documents, len(ids))
    asked = _vectors(queries, len(queries))
    k = min(k, len(ids))

    for start in range(0, len(asked), BATCH):
        scores = asked[start:start + BATCH] @ stored.T

        for line in scores:
            first = np.argpartition(-line, k - 1)[:k]
            yield [ids[i] for i in first[np.lexsort((first, -line[first]))]]
