---
title: Evals
description: Scoring an application on data with known answers, with every combination of its models.
nav_order: 4.5
---

# Evals

An application is a function of its models and its data. An evaluation
fixes the data and tries every combination of models: with 3 embedding
models and 2 rerankers, 6 evaluations of each dataset. The scores say
which models suit the application on that data, on this host.

```sh
marigold application start rank-demo
marigold application evaluate rank-demo
```

```
animals

  embedding     reranker     ndcg@10  recall@1  errors  results
  acme/embed-a  acme/rank-a  1.000    1.000     0/3     02be4d240663
  acme/embed-a  acme/rank-b  0.587    0.000     0/3     7b77c0dbe2c6
  acme/embed-b  acme/rank-a  0.544    0.333     0/3     e832898fea2b
  acme/embed-b  acme/rank-b  0.333    0.000     0/3     02cf2a483661
```

The best is first, by the first score.

The evaluation runs in a container of its own, from the image
`marigold-evals`. It calls the application at `/apps/<name>/api`, as any
other program does, so it is the same for an application in any
language, and the application's image holds nothing for it. The command
exits 1 when a row failed, and 0 with a warning for an application
without evals.

## Files

```
my-application/
  marigold.toml        [aliases]: the models it takes. [evals]: what is called
  models.yaml          the models
  evals/
    data.toml          the datasets
    evaluate.py        optional: steps of your own
```

### marigold.toml

```toml
[aliases]
embedding = "acme/embed-a"      # a model, or a model type
reranker = "text-similarity"

[evals]
operation = "search"            # the operation that takes a row
output = "items.id"             # where the output is in its answer
```

An [alias](building.md#aliases) is a model the application takes as a
parameter. It is tried with every model of its type in `models.yaml`,
or on the platform when `models.yaml` has none of that type. To try
others, list them:

```toml
[evals.aliases]
embedding = ["acme/embed-a", "acme/embed-b"]
```

The operation takes the model in a field with the alias's name. An
operation without that field is refused: it would use one model
throughout, and every combination would score the same.

`output` is a path into the answer. `items.id` is the `id` of every
item, and `choices.0.content` the content of the first choice.

An application with no API of its own is its models, and rows go
straight to them. It needs no `[evals]`, and no aliases while its models
are all of one type.

### data.toml

```toml
[capitals]
format = "csv"
path = "capitals.csv"
licence = "CC0-1.0"
description = "Capital cities, written by hand"
expected = "answer"
score = ["contains"]
```

| Key | Meaning |
|---|---|
| `format` | `csv` or `beir` |
| `path` | a file or folder, relative to this file |
| `url` | an `https://` address, in place of `path`. The file is fetched once, and kept |
| `sha256` | of the file, as `sha256sum` gives it. Needed with `url` |
| `licence`, `description` | for people |
| `notes` | for people: who made the data, and where its home is, so that it can be found when `url` stops working |
| `score` | the scores, the most important first |
| `expected` | csv: the column with the answer |
| `fields` | csv: which column fills which field, as `{ prompt = "Question" }`. Without it, columns have the names of the fields |
| `split` | beir: the judgements to use; `test` unless given |
| `operation`, `output` | in place of those under `[evals]` |

**csv** has a header line. A column called `id` names the rows. A row
that goes straight to an `instruct` model has a `prompt`, or `messages`.

**beir** is the layout of the BEIR retrieval benchmark, as a folder or a
zip: `corpus.jsonl`, `queries.jsonl` and `qrels/test.tsv`. The
application needs the documents before the first query, so it defines
`prepare`, below.

| Score | Is 1 when |
|---|---|
| `exact` | the texts are the same, apart from case and spacing |
| `contains` | the expected text is in the output |
| `number` | the numbers are equal |
| `ndcg@10` | the most relevant items come first, in order |
| `recall@10` | all relevant items are in the first 10 |
| `precision@10` | the first 10 are all relevant |
| `mrr@10` | the first item is relevant |

The last four compare a list of ids with judged ids, for any number in
place of 10.

## Options

| Option | Does |
|---|---|
| `--dataset NAME` | only this dataset |
| `--alias ALIAS=VALUE` | try this as the alias, in place of what the application tries. A value is a model on the platform, or a model type for all of them. Other aliases keep theirs |
| `--limit N` | only the first N rows |
| `--add-data FILE` | datasets from a `data.toml` of your own |
| `--add-models FILE` | models from a `models.yaml` of your own |

An installed application is read-only. Your own files are added to its
files, and an entry of yours with the same name takes the place of the
application's. A model that is on the platform already needs no file:
`--alias embedding=acme/embed-c`. Added models are downloaded like any
others:

```sh
marigold cache populate rank-demo --add-models mine.yaml
marigold application evaluate rank-demo --add-models mine.yaml
```

A model that is not in the cache is skipped, and named.

## Progress and problems

```sh
marigold application evals status <name>
```

lists every evaluation of the application that is stored: its state, how
many rows have an answer, and how many of those failed.

| State | Means |
|---|---|
| `not started` | planned by an evaluation that has not come to it |
| `running` | being computed, with the step it is at: `fetching`, `preparing` or `answering` |
| `stopped` | interrupted, or ended by a problem. The next evaluation continues it |
| `failed` | every row was tried, and some gave an error. The next evaluation tries those again |
| `finished` | every row has an answer |

Below the list are the errors with the number of rows that have each,
and what the platform says: the workers that are running, the model each
holds, and the models that failed to load. The command works while an
evaluation runs, and with the platform stopped.

## Export

```sh
marigold application evals export <name> > rows.csv
marigold application evals export <name> --json > evals.json
```

gives every row that is stored, of unfinished evaluations too. The CSV
has a line for each row: `run`, `state`, `finished_at`, `dataset`,
`limit`, `id`, `expected`, `output`, `seconds` and `error`, with
`models.<alias>`, `input.<field>` and `scores.<name>`. Lists and objects
in it are JSON.

The JSON is one document, `{"application": ..., "runs": [...]}`. Each run
also has its host, the models' types and the dataset's sha256 and
licence, and holds its rows.

## Results

Results are in the cache, at `data/applications/<name>/evals/`. In it,
`<key>/rows.jsonl` has each row's input, output, scores, time, usage and
error, and `<key>/run.json` the summary, the host, the models and the
time. `<key>/state.json` takes its place until every row has an answer.
`summary.csv` is the table of the last command, and `data/` holds the
files that were fetched.

The key is a hash of what the result depends on:

- the host, as `GET /status/system` gives it: the hardware and libraries
  of the workers that are running, the marigold version, and `[models]`
  in marigold-host.toml
- the application's [digest](manifests.md)
- the dataset, by its sha256
- the models, as the platform's catalogue has them

While none of them changes, the result is read and nothing is computed.
A new driver, a new release of marigold or a changed setting gives a new
key, so scores before and after can be compared. An evaluation that was
interrupted continues where it stopped, and rows that failed are tried
again. To compute a result again, delete its folder. An evaluation that
another command is running is refused.

Limits:

- A model's own stored outputs outlive a change on the host when an
  application asks for them, since the platform knows a request by the
  model's name and the body. Rows that go straight to a model carry the
  key as their `nonce`, and are computed again.
- A model's usage is recorded for rows that go straight to it. An
  application may call any number of models, so its usage is unknown.
- A worker that stopped is reported for up to 3 minutes, and counts as
  running until then.

## Steps of your own

An evaluation has six steps, and `evals/evaluate.py` replaces any of
them by defining a function of its name:

| Step | Does | By default |
|---|---|---|
| `fetch` | puts a dataset's file at `target` and returns the path | asks the `fetch` application for its `url` |
| `load` | yields the dataset's `Row`s and `Document`s | reads `format` |
| `prepare` | gives the application the documents | refuses a dataset that has any |
| `submit` | sends one row to the application and returns the answer | calls `operation` with the row's fields and the models |
| `score` | returns `{name: number}` for one output | the scores in `data.toml` |
| `log` | sees each row's record | nothing |

As with pytest's fixtures, a function takes what it names as
parameters, from `target`, `dataset`, `models`, `application`, `key`,
`documents`, `prepared`, `row`, `output` and `record`.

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

`application.call` takes an operation's name and its fields, and places
each in the path, the query or the body. What follows `yield` runs when
the rows are done, and when the evaluation is interrupted.

A loader for another format:

```python
from marigold.evals import Row

def load(dataset):
    for number, line in enumerate(open(dataset["path"])):
        question, answer = line.rstrip("\n").split("|")
        yield Row(str(number), {"prompt": question}, answer)
```

`evaluate.py` can import what is beside it, `marigold.evals`, `httpx`
and the rest of the [image](#the-image).

## Data from a url

Marigold downloads no data itself. A dataset with a `url` is fetched by
the [`fetch`](https://stdlib.marigold.run/) application, which has to be
running:

```sh
marigold application install fetch
marigold application start fetch
```

The file is asked for when its first row is needed, checked against
`sha256`, and kept in the results folder as `data/<sha256>`. Later
evaluations use the kept file, and do not need `fetch`.

A dataset has one `url`. When it stops working, the message has the
dataset's `description` and `notes`. The same file from anywhere else may
be put in that folder by hand, under the same name. A copy that was
packed again has another sha256, and is given with `--add-data`.

## The image

`marigold-evals` has Python, `marigold.evals` and what the platform's API
image is built on: `httpx`, `pydantic`, `pyyaml`, `pillow` and
`psycopg2`. It has no PyTorch. It is given, read-only:

| Path | Holds |
|---|---|
| `/application` | the application's `marigold.toml`, `models.yaml` and `evals/`, and none of its code |
| `/added` | the files named by `--add-data`, with their folder, and `--add-models` |

`/results` is the results folder, and the one place it can write, beside
`/tmp`. The limits are those of `[resources.executor]` in
marigold-host.toml.

An `evaluate.py` that needs a library builds on it:

```dockerfile
FROM ghcr.io/bayinfosys/marigold-evals:latest
RUN pip install --no-cache-dir rouge-score
```

```toml
[evals]
image = "my-evals"
```

As with `[execution].image`, a tag is used as written, and an image
without one gets the platform's.

From a clone, `make build/evals` builds it. The container is started with
`MARIGOLD_API_BASE`, `MARIGOLD_APPLICATION_NAME` and
`MARIGOLD_APPLICATION_DIGEST`, and its arguments are the options above.
