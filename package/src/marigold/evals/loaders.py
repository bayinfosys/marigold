"""Dataset loaders.

A loader takes a dataset entry, with path set to the file on disk, and
yields Rows and Documents. It is called once per pass over the data.
Register new formats in LOADERS.
"""

import csv
import io
import json
import zipfile

from pathlib import Path
from typing import Iterator

from marigold.evals.records import Document, Row


def load_csv(dataset: dict) -> Iterator[Row]:
    """Load a CSV file with a header line. Yields one Row per line.

    expected   column with the reference answer
    id         optional column with the row identifier
    fields     {request field: column}. Default: columns map to fields of the
               same name
    """
    answer, fields = dataset.get("expected"), dataset.get("fields")

    with open(dataset["path"], newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames or []
        wanted = [*(fields or {}).values(), *([answer] if answer else [])]

        if missing := [name for name in wanted if name not in columns]:
            raise ValueError(f"no column {', '.join(missing)}; there are: {', '.join(columns)}")

        for number, line in enumerate(reader, 1):
            if None in line or None in line.values():
                raise ValueError(f"row {number} has more or fewer values than the header")

            if fields:
                values = {field: line[column] for field, column in fields.items()}
            else:
                values = {k: v for k, v in line.items() if k not in ("id", answer)}

            yield Row(line.get("id") or str(number), values, line[answer] if answer else None)


def load_beir(dataset: dict) -> Iterator[Document | Row]:
    """Load a BEIR retrieval dataset from a folder or zip file.

        corpus.jsonl        {"_id", "title", "text"}   Documents
        queries.jsonl       {"_id", "text"}            Rows
        qrels/<split>.tsv   query, document, relevance

    expected is {document id: relevance}. Queries without judgements in the
    split are omitted. The default split is "test".
    """
    split = dataset.get("split") or "test"

    for doc in _json_lines(dataset["path"], "corpus.jsonl"):
        yield Document(doc["_id"], {"title": doc.get("title") or "", "text": doc["text"]})

    judged: dict[str, dict[str, int]] = {}

    with _open(dataset["path"], f"qrels/{split}.tsv") as lines:
        next(lines)     # the header

        for line in lines:
            if line.strip():
                query, document, relevance = line.rstrip("\r\n").split("\t")
                judged.setdefault(query, {})[document] = int(relevance)

    for query in _json_lines(dataset["path"], "queries.jsonl"):
        if query["_id"] in judged:
            yield Row(query["_id"], {"text": query["text"]}, judged[query["_id"]])


def _open(path: str, name: str):
    """Open a text file in a folder or zip. Accepts a zip with one top-level folder."""
    root = Path(path)

    if root.is_dir():
        return open(root / name, encoding="utf-8", newline="\n")

    with zipfile.ZipFile(root) as archive:
        for member in archive.namelist():
            if member == name or member.partition("/")[2] == name:
                return io.TextIOWrapper(archive.open(member), encoding="utf-8", newline="\n")

    raise FileNotFoundError(f"no {name} in {root.name}")


def _json_lines(path: str, name: str) -> Iterator[dict]:
    with _open(path, name) as lines:
        for line in lines:
            if line.strip():
                yield json.loads(line)


LOADERS = {"csv": load_csv, "beir": load_beir}
