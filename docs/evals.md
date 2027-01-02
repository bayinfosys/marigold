---
title: Evals
description: Evaluate an application on datasets with reference answers, for every combination of its models.
nav_order: 4.5
---

# Evals

An evaluation runs an application on a dataset with reference answers
and scores each response. It is repeated for every combination of the
application's models: 3 embedding models and 2 rerankers give 6 runs per
dataset.

```sh
marigold application evaluate rank-demo
marigold application evals status rank-demo
marigold application evals export rank-demo > rows.csv
```

Evaluations run in the `marigold-evals` container and call the
application at `/apps/<name>/api`. They are independent of the
application's language and image.

## Files

```
my-application/
  marigold.toml        [aliases] and [evals]
  models.yaml          models
  evals/
    data.toml          datasets
    evaluate.py        step overrides; optional
```

### marigold.toml

```toml
[aliases]
embedding = "acme/embed-a"      # model, model type, or type/name
reranker = "text-similarity"

[evals]
operation = "search"
output = "items.id"

[evals.aliases]
embedding = ["acme/embed-a", "acme/embed-b"]
```

| Key | Description |
|---|---|
| `operation` | API operation that accepts a row |
| `output` | path of the output in the response. `items.id` selects the `id` of every item; `choices.0.content` selects the content of the first choice |
| `aliases` | models to evaluate for each [alias](building.md#aliases). Can include models of different types. Default: every model of the type of the alias's initial model |
| `image` | replacement for the `marigold-evals` image |

The operation must have a field with the name of each alias.

An application without an API is evaluated by calling its models
directly. `[evals]` is not required. `[aliases]` is required when its
models have several types.

### data.toml

```toml
[capitals]
format = "csv"
path = "capitals.csv"
licence = "CC0-1.0"
description = "Capital cities"
expected = "answer"
score = ["contains"]
```

| Key | Description |
|---|---|
| `format` | `csv` or `beir` |
| `path` | file or folder, relative to `data.toml` |
| `url` | `https://` address, as an alternative to `path` |
| `sha256` | checksum of the file. Required with `url` |
| `licence`, `description` | dataset metadata |
| `notes` | source and author. Shown when `url` fails |
| `score` | scores; the first sorts the result table |
| `expected` | csv: column with the reference answer |
| `fields` | csv: `{ field = "Column" }`. Default: columns map to fields of the same name |
| `split` | beir: judgement split. Default: `test` |
| `operation`, `output` | overrides of the `[evals]` values |

**csv** requires a header line. An `id` column identifies rows. Rows
sent to an `instruct` model require `prompt` or `messages`.

**beir** is a folder or zip with `corpus.jsonl`, `queries.jsonl` and
`qrels/test.tsv`. The application must define
[`prepare`](#step-overrides) to load the documents.

### Scores

| Score | Description |
|---|---|
| `exact` | text match, ignoring case and whitespace |
| `contains` | output contains the reference text |
| `number` | numeric equality |
| `ndcg@k` | normalised discounted cumulative gain at k |
| `recall@k` | proportion of relevant items in the first k |
| `precision@k` | proportion of the first k items that are relevant |
| `mrr@k` | reciprocal rank of the first relevant item |

Values range from 0 to 1. Failed rows score 0.

## application evaluate

```
marigold application evaluate [options] <name>
```

| Option | Description |
|---|---|
| `--dataset NAME` | dataset to run; repeatable |
| `--alias ALIAS=VALUE` | model, model type, or type/name for an alias; repeatable |
| `--limit N` | submit the first N rows. All documents are loaded |
| `--add-data FILE` | additional `data.toml`; repeatable |
| `--add-models FILE` | additional `models.yaml`; repeatable |

Added datasets and models take precedence over the application's entries
of the same name. Models that are not in the cache are skipped. To
download added models:

```sh
marigold cache populate rank-demo --add-models mine.yaml
```

Output is one table per dataset, sorted by the first score:

```
animals

  embedding     reranker     ndcg@10  recall@1  errors  results
  acme/embed-a  acme/rank-a  1.000    1.000     0/3     02be4d240663
  acme/embed-a  acme/rank-b  0.587    0.000     0/3     7b77c0dbe2c6
```

| Exit status | Meaning |
|---|---|
| 0 | every row succeeded, or the application has no evals |
| 1 | a row or a run failed, or the evaluation could not start |

Requirements: a running worker and, for an application with an API, a
running application.

### Errors

| Error | Effect |
|---|---|
| 429, 503, 504 | request repeated for up to 30 minutes |
| 502, or a lost connection | request repeated for up to 2 minutes |
| error response to a row | recorded in the row. The next row is sent |
| any other error, such as a failed download | the run is `stopped`. The next run starts |

Runs that ended with an error are listed at the end. The next evaluation
resumes them.

## application evals status

```
marigold application evals status <name>
```

Prints progress, failures and suggested commands for investigation.
Reads stored files. Available during an evaluation and while the
platform is stopped.

```
  run           dataset  models             state     rows   failed
  6dd75acc8917  c        model=acme/clever  failed    40/40  3

6dd75acc8917
  3 row(s): RequestFailed: out of memory

worker w1: acme/clever (instruct), last report 4 s ago

suggested commands
  marigold application logs quiz      application errors for failed rows
  marigold application evaluate quiz  resume unfinished runs, retry failed rows
```

### States

| State | Meaning |
|---|---|
| `not started` | planned |
| `running` | active. Stages: `fetching`, `preparing`, `answering` |
| `stopped` | interrupted, or ended by an error. Resumed by the next evaluation |
| `failed` | complete, with failed rows. Failed rows are retried by the next evaluation |
| `finished` | complete, without failed rows |

## application evals export

```
marigold application evals export [--json] <name>
```

Writes every stored row to standard output, including rows of unfinished
runs.

CSV columns: `run`, `state`, `finished_at`, `dataset`, `limit`,
`models.<alias>`, `id`, `input.<field>`, `scores.<score>`, `expected`,
`output`, `seconds`, `error`. Lists and objects are encoded as JSON.

### JSON document

The JSON export is one document:

| Field | Content |
|---|---|
| `schema` | document version, `marigold-evals/1` |
| `exported_at` | time of export, UTC |
| `application` | application name |
| `runs[]` | one entry per evaluation |

Fields of a run. Null fields are omitted.

| Field | Content |
|---|---|
| `key` | run identifier |
| `state` | see [States](#states) |
| `started_at`, `finished_at` | UTC. Absent from results stored by marigold 0.9.3 |
| `application_digest` | digest of the application's files |
| `dataset` | name, sha256, url, licence, description, notes, format, split, limit |
| `models` | `{alias: {type, name}}` |
| `request` | `operation` and `output_path`, when set in `[evals]` |
| `host` | marigold version, model settings, worker hardware and libraries |
| `problem` | error that ended the run |
| `summary` | row count, error count, mean scores, timings |
| `rows[]` | one entry per row |

Fields of a row. Every row has every field.

| Field | Content |
|---|---|
| `id` | row identifier in the dataset |
| `input` | request fields |
| `expected` | reference answer. beir: `{document id: relevance}` |
| `output` | response, or the part selected by `output_path` |
| `scores` | `{score: value}` |
| `seconds` | response time |
| `usage` | model usage. Null when the application calls the model |
| `error` | error message. Null on success |

The document contains the rows' inputs and outputs. The exporter adds no
user name or host name.

## Storage

Results are stored in the cache under `data/applications/<name>/evals/`.

| File | Content |
|---|---|
| `<key>/rows.jsonl` | one record per row |
| `<key>/state.json` | configuration and progress of an unfinished run |
| `<key>/run.json` | configuration and summary of a finished run |
| `data/<sha256>` | fetched dataset files |
| `summary.csv` | tables of the last evaluation |

The run key is a hash of:

- the host: worker hardware and libraries, marigold version and
  `[models]` settings, from `GET /status/platform`
- the application [digest](manifests.md)
- the dataset sha256, scores and limit
- the models' catalogue entries

A finished run is read from storage while its key is unchanged. To
recompute it, delete its folder. Concurrent evaluations of one run are
rejected.

Limitations:

- Model outputs requested by an application are cached by model name and
  request body. They are reused after a change to the host.
- Model usage is recorded for direct model calls only.
- A stopped worker remains in `/status/platform` for up to 3 minutes.

## Step overrides

A function in `evals/evaluate.py` overrides the step of the same name.

| Step | Purpose | Default |
|---|---|---|
| `fetch` | store the dataset file at `target` and return its path | request `url` from the `fetch` application |
| `load` | yield `Row` and `Document` records | read `format` |
| `prepare` | load documents into the application | reject datasets with documents |
| `submit` | send a row and return the response | call `operation` |
| `score` | return `{name: number}` for an output | `score` in `data.toml` |
| `log` | receive each row's record | none |

Arguments are injected by parameter name: `target`, `dataset`, `models`,
`application`, `key`, `case`, `documents`, `prepared`, `row`, `output`,
`record`.

```python
def prepare(documents, models, application, key):
    name = "evals-" + key[:12]
    application.call("create_collection", name=name, model=models["model"])
    application.call("create_items", collection=name, items=[
        {"id": d.id, "text": d.data["text"]} for d in documents
    ])
    yield {"collection": name}      # added to the fields of every row
    application.call("delete_collection", collection=name)
```

`application.call` maps fields to the operation's path, query or body.
Code after `yield` runs after the last row, and on interruption.

A custom loader:

```python
from marigold.evals import Row

def load(dataset):
    for number, line in enumerate(open(dataset["path"])):
        question, answer = line.rstrip("\n").split("|")
        yield Row(str(number), {"prompt": question}, answer)
```

Available imports: modules in `evals/`, `marigold.evals`, and the
packages of the [image](#image).

## Datasets with a url

The [`fetch`](https://stdlib.marigold.run/) application downloads the
file. It must be running:

```sh
marigold application install fetch
marigold application start fetch
```

The file is verified against `sha256` and stored as `data/<sha256>`.
Later evaluations use the stored file.

If the address fails, obtain the file from another source and save it
under that name. A repackaged copy has a different sha256; supply it with
`--add-data`.

## Image

`marigold-evals` contains Python, `marigold.evals`, `httpx`, `pydantic`,
`pyyaml`, `pillow` and `psycopg2`.

| Path | Content | Access |
|---|---|---|
| `/application` | `marigold.toml`, `models.yaml`, `evals/` | read-only |
| `/added` | `--add-data` and `--add-models` files | read-only |
| `/results` | results folder | read-write |
| `/tmp` | temporary files | read-write |

Resource limits are set by `[resources.executor]` in marigold-host.toml.

To add a library, derive an image and set `[evals].image`:

```dockerfile
FROM ghcr.io/bayinfosys/marigold-evals:latest
RUN pip install --no-cache-dir rouge-score
```

```toml
[evals]
image = "my-evals"
```

An image without a tag uses the platform's tag. To build from source:
`make build/evals`.

## See also

- [API: evaluation results](api.md#evaluation-results)
- [Building applications](building.md)
