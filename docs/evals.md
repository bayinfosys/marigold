---
title: Evals
description: Evaluate the models of an application on datasets with reference answers.
nav_order: 4.5
---

# Evals

An evaluation measures a model on a task of the application: a dataset
with reference answers, and a score. It is repeated for every dataset and
model.

```sh
marigold application evaluate classify-demo         # sends the requests
marigold status queues                              # work that remains
marigold application evaluate classify-demo         # scores the results
marigold application evals export classify-demo > rows.csv
```

Requests go to the queues of the models. The application is not called
and does not have to be running. Evaluations run in the `marigold-evals`
container.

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
model = "acme/classify-a"      # model, model type, or type/name

[evals]
output = "label"

[evals.aliases]
model = ["acme/classify-a", "acme/classify-b"]
```

| Key | Description |
|---|---|
| `output` | path of the output in the model's result, such as `label` or `choices.0.content`. Default: the content of the first choice for `instruct`, otherwise the whole result |
| `aliases` | models to evaluate for the [alias](building.md#aliases). Can include models of different types. Default: every model of the type of the alias's initial model |
| `image` | replacement for the `marigold-evals` image |

The application must have one alias. Without `[aliases]`, its models must
have one type.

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
| `output` | override of the `[evals]` value |

**csv** requires a header line. An `id` column identifies rows. Rows
sent to an `instruct` model require `prompt` or `messages`.

**beir** is a folder or zip with `corpus.jsonl`, `queries.jsonl` and
`qrels/test.tsv`. For `text-embedding` models the title and the text of
each document, and each query, are embedded. The documents are ranked for
each query by cosine similarity. Other model types require an
[`outputs`](#step-overrides) function.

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
marigold cache populate classify-demo --add-models mine.yaml
```

Each evaluation takes every run as far as possible and exits:

| Printed | Meaning |
|---|---|
| `queued` | requests sent, now or before. Results are missing |
| `scored` | results collected and scored |
| `stored` | finished before. Nothing is computed |
| `ended` | error. The next run starts |

Requests and results are not sent or computed twice. Results are kept by
the platform for 30 days. Runs on the same host and model share them:
after a change to the application's files, runs are scored again from
stored results.

Output is one table per dataset with scored runs, sorted by the first
score:

```
animals

  model            exact  errors  results
  acme/classify-a  0.913  0/872   02be4d240663
  acme/classify-b  0.874  0/872   7b77c0dbe2c6
```

| Exit status | Meaning |
|---|---|
| 0 | no errors. Runs can be queued |
| 1 | a row or a run failed, or the evaluation could not start |

Requirements: a running platform and worker.

### Errors

| Error | Effect |
|---|---|
| lost connection, or 429, 502, 503, 504 | request repeated for up to 2 minutes |
| row rejected with 422, or failed in the model | recorded in the row |
| failed document, or any other error, such as a failed download | the run is `stopped` |
| model failed to load | the run is `stopped`. `marigold cache populate <name>` clears the failure |

The next evaluation sends the requests of stopped and failed runs again.
Requests with a stored result are not repeated.

## application evals status

```
marigold application evals status <name>
```

Prints progress, failures and suggested commands for investigation.
Reads stored files. Available while the platform is stopped.

```
  run           dataset  models             state     rows   failed
  6dd75acc8917  c        model=acme/clever  failed    40/40  3

6dd75acc8917
  3 row(s): out of memory

worker w1: acme/clever (instruct), last report 4 s ago

suggested commands
  marigold platform logs worker       model errors for failed rows
  marigold application evaluate quiz  collect results, resume stopped runs, retry failed rows
```

### States

| State | Meaning |
|---|---|
| `not started` | planned |
| `running` | active. Stages: `fetching`, `sending`, `scoring` |
| `queued` | requests sent. Collected by the next evaluation |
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
| `request` | `output_path` |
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
| `output` | model result, or the part selected by `output_path`. beir: ids of the nearest documents |
| `scores` | `{score: value}` |
| `seconds` | processing time in the worker. Excludes waiting |
| `usage` | model usage |
| `error` | error message. Null on success |

The document contains the rows' inputs and outputs. The exporter adds no
user name or host name.

## Storage

Results are stored in the cache under `data/applications/<name>/evals/`.

| File | Content |
|---|---|
| `<key>/requests.jsonl` | identifiers of the requests sent. Deleted when they are scored |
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
- the model's catalogue entry

A finished run is read from storage while its key is unchanged. To
recompute it, delete its folder. Concurrent evaluations of one run are
rejected.

Requests have a `nonce`: a hash of the host and the model's catalogue
entry. A change to either computes the results again.

A stopped worker remains in `/status/platform` for up to 3 minutes.

## Step overrides

A function in `evals/evaluate.py` overrides the step of the same name.

| Step | Purpose | Default |
|---|---|---|
| `fetch` | store the dataset file at `target` and return its path | request `url` from the `fetch` application |
| `load` | yield `Row` and `Document` records | read `format` |
| `request` | return the request fields of a `Row` or `Document`. `None` omits a `Document` | the fields of the record. `text-embedding`: title and text. `instruct`: `prompt` as a message |
| `outputs` | yield the output of each `Row`, in order | the result at `output`. With documents: the nearest documents |
| `score` | return `{name: number}` for an output | `score` in `data.toml` |

Arguments are injected by parameter name:

| Argument | Steps | Content |
|---|---|---|
| `dataset` | all | entry in `data.toml`, with `path` as the file on disk |
| `model` | all | `{type, name}` |
| `client` | all | `httpx.Client` with the platform's address |
| `target` | `fetch` | path of the file to store |
| `record` | `request` | `Row` or `Document` |
| `rows` | `outputs` | list of `(Row, result)`. Failed rows are omitted |
| `documents`, `results` | `outputs` | list of `Document`, and an iterator over their results |
| `row`, `output` | `score` | `Row` and its output |

`evaluate.py` can import modules of `evals/` and of the application, such
as the one that holds its prompts. They can use the packages of the
[image](#image) only.

A prompt for `instruct` models:

```python
def request(record):
    return {"temperature": 0, "messages": [
        {"role": "system", "content": "Answer with one word: positive, negative or neutral."},
        {"role": "user", "content": record.input["text"]},
    ]}
```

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

`marigold-evals` contains Python, `marigold.evals`, `httpx`, `numpy`,
`pydantic`, `pyyaml`, `pillow` and `psycopg2`.

| Path | Content | Access |
|---|---|---|
| `/application` | files of the application | read-only |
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
