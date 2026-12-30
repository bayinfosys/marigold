"""Loaders: functions that read one format and yield Rows and Documents.

A loader takes the dataset, its entry in data.toml with `path` as the
file on disk. It knows nothing of the application or the scores, and the
rest of the framework knows nothing of its format. To add a format,
write a function and list it in LOADERS.

A loader is called again for each pass over the data, so it yields
rather than holding everything.
"""

import csv
import io
import json
import zipfile

from pathlib import Path
from typing import Iterator

from marigold.evals.records import Document, Row


def load_csv(dataset: dict) -> Iterator[Row]:
    """A CSV file with a header line. Each line is a Row.

    expected names the column with the answer, and `id`, when there is
    one, identifies the line. The other columns are request fields of the
    same names; `fields` picks columns and names the field each fills:

        fields = { prompt = "Question" }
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
    """A retrieval dataset in the layout of the BEIR benchmark, as a
    folder or a zip file:

        corpus.jsonl        {"_id", "title", "text"}   a Document each
        queries.jsonl       {"_id", "text"}            a Row each
        qrels/<split>.tsv   query, document, relevance

    A Row's expected is {document id: relevance}. Queries without a
    judgement in the split are left out. split is "test" unless the
    dataset names another.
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
    """A text file inside a folder or a zip. A published zip holds one
    folder with the files in it."""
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
