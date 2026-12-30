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

The best is first, by the first score. The command exits 1 when a row
failed, and 0 with a warning for an application without evals.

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
| `url` | an `https://` address, in place of `path`. The file is downloaded once |
| `sha256` | of the file. Needed with `url`; leave it out to be told what it is |
| `licence`, `description`, `notes` | for people |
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

## Results

Results are in the cache, at
`data/applications/<name>/evals/<key>/`: `rows.jsonl` has each row's
input, output, scores, time, usage and error, and `run.json` the
summary, the host and the models. `evals/summary.csv` is the table of
the last command.

The key is a hash of what the result depends on:

- the host: GPUs with their drivers, CPU, memory, the marigold version
  and `[models]` in marigold-host.toml
- the application's [digest](manifests.md)
- the dataset, by its sha256
- the models, as models.yaml has them

While none of them changes, the result is read and nothing is computed.
A new driver, a new release of marigold or a changed setting gives a new
key, so scores before and after can be compared. An evaluation that was
interrupted continues where it stopped, and rows that failed are tried
again. To compute a result again, delete its folder.

Limits:

- A model's own stored outputs outlive a change on the host when an
  application asks for them, since the platform knows a request by the
  model's name and the body. Rows that go straight to a model carry the
  key as their `nonce`, and are computed again.
- A model's usage is recorded for rows that go straight to it. An
  application may call any number of models, so its usage is unknown.
- The host is the machine the command runs on.

## Steps of your own

An evaluation has five steps, and `evals/evaluate.py` replaces any of
them by defining a function of its name:

| Step | Does | By default |
|---|---|---|
| `load` | yields the dataset's `Row`s and `Document`s | reads `format` |
| `prepare` | gives the application the documents | refuses a dataset that has any |
| `submit` | sends one row to the application and returns the answer | calls `operation` with the row's fields and the models |
| `score` | returns `{name: number}` for one output | the scores in `data.toml` |
| `log` | sees each row's record | nothing |

As with pytest's fixtures, a function takes what it names as
parameters, from `dataset`, `models`, `application`, `key`,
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

`evaluate.py` runs in a container of the application's image with the
same limits, and without its database. It has Python and `httpx`.
