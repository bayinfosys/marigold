---
title: API
description: Submitting and polling jobs, binary outputs, the catalogue with each model's settings, events and usage, and the OpenAI-compatible endpoints of the Marigold API.
nav_order: 11
---

# API

The platform API answers at `http://localhost:8000` on the host, and at
`MARIGOLD_API_BASE` inside an instance. The interactive schema is at
`/docs`.

## Submitting and polling

A model has one address, `/models/{model_type}/{model_name}`: `GET`
describes it, and `POST` sends it work.

```sh
curl -si http://localhost:8000/models/instruct/qwen/qwen3-0.6b \
  -H 'Content-Type: application/json' \
  -d '{"messages": [{"role": "user", "content": "Hello"}]}'
```

The body holds the fields of its [model type](model-types.md). The
answer has a `message_id`, and a `Location` header naming the output,
`/outputs/{message_id}`:

| Route | Does |
|---|---|
| `GET /outputs/{message_id}` | 202 until the work ends, then 200 with `status` of `complete` or `error`, and the `result` |
| `GET /outputs/{message_id}/{field}` | the bytes of an image, audio or video |
| `DELETE /outputs/{message_id}` | forgets the output |

`message_id` is a hash of what was sent: the model type, the model's
name and the body. The same submission gives the same `message_id` and
the stored output, and a change to any of them is new work. The body may
repeat the name as `model`, which then has to match the path.

The hash knows a model by its name alone. After replacing a model's
weights or changing its settings under the same name, delete the stored
output or send a `nonce`.

Two fields on every request matter to applications:

- `application_id` -- set it from `MARIGOLD_APPLICATION_ID`. It is
  recorded against usage, and it is part of the request hash, so
  identical requests from different applications are distinct jobs.
- `nonce` -- identical bodies return a cached result. A fresh nonce
  forces a new sample, which a smoke test or an agent sampling a
  distribution needs.

`platform-model-test` in the [examples](examples.md) registry is the
reference client: it lists the catalogue, submits one request per
model, polls, and exits 0 only if every tested model completed.

## Binary outputs

A completed job with binary outputs returns references under
`outputs`, each with `path`, `mimetype`, `bytes` and `sha256`. The
bytes come from `GET /outputs/{message_id}/{field}`; the
reference's `sha256` checks what arrived. Where they are stored is set
in [Configuration](configuration.md).

## Catalogue

| Route | Returns |
|---|---|
| `GET /models` | every model in the catalogue |
| `GET /models/{model_type}` | the models of one type |
| `GET /models/{model_type}/{model_name}` | one model, with the input it takes, its settings, recent events and usage |

A model appears in the catalogue once `marigold cache populate` has
downloaded it.

### One model

`GET /models/{model_type}/{model_name}` returns the catalogue entry,
with `failed_reason` set while the model is marked failed, and five
fields that describe what the model takes, what applies to it, what has
happened to it and what it costs to run:

- `request` -- the JSON Schema of the body to `POST` to it; null for a
  type that takes no submissions.
- `settings` -- every setting a load of the model resolves, each with
  its value and the level it came from: `default`, `application`,
  `host`, `host type` or `host name` (see
  [Configuration](configuration.md#model-settings)). It holds the
  application's settings resolved against the host's.
- `last_load` -- the model's latest `MODEL_LOADED` or
  `MODEL_LOAD_FAILED` event, with the same fields as an event in
  `events`, however many events have followed it; null when the model
  has never loaded.
- `events` -- the model's 50 most recent lifecycle events, newest
  first, each with `timestamp`, `event_type`, `message_id` and
  `payload`. The events and their payloads are listed in
  [Architecture](architecture.md#lifecycle-events).
- `usage` -- a summary of every usage row recorded for the model, from
  every user and application:

  | Field | Meaning |
  |---|---|
  | `requests` | requests recorded; the only field when there are none |
  | `input_tokens`, `output_tokens` | totals |
  | `duration_ms` | `p50`, `p90` and `p99` of each request's total duration |
  | `load_time_ms_mean` | mean model load time |
  | `vram_bytes_peak` | the highest peak VRAM of any request |
  | `power_watts_mean`, `power_watts_peak` | mean of each request's mean GPU power draw; the highest peak |

  Usage rows are keyed by user, so the summary reads the whole usage
  table, which suits the usage of one host.

```json
{
  "name": "qwen/qwen3-8b",
  "type": "instruct",
  "failed_reason": null,
  "settings": {
    "load_in_4bit": {"value": true, "source": "host"},
    "low_cpu_mem_usage": {"value": true, "source": "default"},
    "trust_remote_code": {"value": false, "source": "default"},
    "use_fast": {"value": false, "source": "default"}
  },
  "events": [
    {
      "timestamp": "2026-11-19T21:04:11.524000+00:00",
      "event_type": "MODEL_LOADED",
      "message_id": null,
      "payload": {"footprint_bytes": 5926000000, "dtype": "torch.bfloat16", "placement": {"cuda:0": 3100000000, "cuda:1": 2826000000}}
    }
  ],
  "usage": {
    "requests": 214,
    "input_tokens": 182330,
    "output_tokens": 61207,
    "duration_ms": {"p50": 2310, "p90": 6120, "p99": 11840},
    "load_time_ms_mean": 21430.0,
    "vram_bytes_peak": 7120000000,
    "power_watts_mean": 141.2,
    "power_watts_peak": 228.5
  }
}
```

The example shows a subset of the entry's fields.

## Status

| Route | Returns |
|---|---|
| `GET /status` | the version, when the API started, and whether it reaches its database; 503 when it does not |
| `GET /status/system` | the version, the host's `[models]` settings, and the hardware, drivers and library versions of the workers that are running |
| `GET /status/workers` | each worker that is running, and the model it holds: its settings, dtype, and bytes on each device |

`/status/system` changes only when something that a result depends on
does, so a record of a result can carry it. A restart leaves it as it
was, and two workers of one kind are listed once.

A worker reports once a minute, and counts as running for three minutes
after its last report.

## Applications

`GET /apps` lists the applications installed on this host, by name:

```json
[
  {
    "name": "hello-tools",
    "version": "v0.1.0",
    "description": "Two small operations, one of them offered as a tool.",
    "status": "running",
    "api": "/apps/hello-tools/api",
    "tools": ["count_words"]
  }
]
```

An application is listed once it is installed and `marigold cache
populate <name>` has run, as a model is; starting the platform also
brings the list up to date. `version` is the version installed. `api` is
where the application's own API answers, or null when it has no
endpoint. `tools` holds the operations its
[manifest](building.md#endpoint) lists, or null when it lists none and
so offers every one.

The platform keeps no record of applications starting and stopping.
`status` is what it sees as it answers:

| `status` | Meaning |
|---|---|
| `running` | the container runs and, when the application has an endpoint, its port accepts connections |
| `unavailable` | the container runs and its port accepts no connection: the application is starting, or listens elsewhere |
| `stopped` | no container runs |

### An application's own API

`/apps/<name>/api/...` is forwarded to the application, for any path
and any of `GET`, `HEAD`, `POST`, `PUT`, `PATCH`, `DELETE` and
`OPTIONS`:

```sh
curl http://localhost:8000/apps/hello-tools/api/openapi.json
```

The application receives the path after `/apps/<name>/api`, with the
query, body and headers as sent, `X-User-Id` included. The removed part
arrives as `X-Forwarded-Prefix`. Bodies stream in both directions.
WebSocket connections are not forwarded.

`GET /apps/<name>/` is the application's web page, when it has one: what
it serves at `/`.

These requests are for quick answers: the platform gives up on an
application that sends nothing for 30 seconds. An application whose
answer waits on a model submits the job, passing on the caller's
`X-User-Id`, and returns the `message_id`; the caller then polls for the
result as for [any other job](#submitting-and-polling).

Status codes are the application's own, apart from five the platform
answers with `status` and `message`:

| Code | Meaning |
|---|---|
| 404 | no application of that name is installed on this host |
| 501 | the application declares no endpoint |
| 502 | the application is stopped, or accepts no connection |
| 504 | the application sent nothing for 30 seconds |
| 508 | the request has been through four applications already |

### Evaluation results

| Route | Returns | CLI |
|---|---|---|
| `GET /apps/<name>/evals` | progress and failures of each evaluation | `application evals status` |
| `GET /apps/<name>/evals/export?format=csv` | every stored row; `format` is `csv` (default) or `json` | `application evals export` |

```sh
curl http://localhost:8000/apps/semantic-search/evals
curl -o rows.csv http://localhost:8000/apps/semantic-search/evals/export
```

Both routes return 404 when the application is not installed. Export
also returns 404 when no evaluation is stored. Fields are listed under
[Evals](evals.md#application-evals-export). Evaluations are started with
`marigold application evaluate`.

### Applications as tools

`/mcp` is a [Model Context Protocol](https://modelcontextprotocol.io/)
server over Streamable HTTP. An MCP client given the one address
`http://localhost:8000/mcp` can use the applications running on this
host: Open WebUI, a coding assistant, or an agent of your own.

Its tools are the operations of the running applications, named
`<application>__<operation>`, such as `hello-tools__count_words`. An
application's manifest may [narrow them](building.md#tools). The list is made afresh for each request, so
an application's tools appear when it starts and go when it stops.

| Part of the tool | Comes from |
|---|---|
| name | the application's name, then the function's or the operation id |
| title | the operation's summary |
| description | the operation's description, then the application's |
| arguments | the operation's path and query parameters, with the fields of its JSON body beside them |
| result | the answer as text, and as structured data when its schema is an object; an image as an image |

An address can offer less than everything:

| Address | Offers |
|---|---|
| `/mcp?apps=models,semantic-search` | the tools of those applications. A small model chooses better from a short list |
| `/mcp?access=read` | the tools that only read |
| `/mcp?apps=semantic-search&access=read` | both limits together |

The limits hold for calls too, and a misspelt one is an error. An
operation counts as reading when its application
[tags it so](building.md#tools), or when it is a `GET`. Every tool also
carries MCP's `readOnlyHint`, which clients use when they decide whether
to ask a person first.

These limits keep an agent to what it was given. They are not a lock: no
key is checked, and whoever can reach the host can use any address.

A call is one request to the application, under the same rules as
[its own API](#an-applications-own-api): `X-User-Id` is passed on, and
the application has 30 seconds. A failure comes back as a result marked
as an error, so the model can read it and try something else.

What a tool returns may hold text from elsewhere, such as a web page the
application fetched, and that text may try to give the model
instructions. Keep tools that change things apart from tools that read
from outside, with `?apps=`.

A request that carries an `Origin` header, as those from a web page do,
is answered when the page came from `localhost`, and refused with 403
otherwise. Clients that are not browsers send none.

To list the tools as a client sees them:

```sh
curl -s http://localhost:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}'
```

And to call one, with `hello-tools` running:

```sh
curl -s http://localhost:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc": "2.0", "id": 1, "method": "tools/call",
       "params": {"name": "hello-tools__count_words",
                  "arguments": {"text": "one two three"}}}'
```

[FastMCP](https://gofastmcp.com/), a Python package, has commands for
both:

```sh
pip install fastmcp
fastmcp list http://localhost:8000/mcp
fastmcp call http://localhost:8000/mcp hello-tools__count_words text="one two three"
```

The API's log says why an operation is missing.

Open WebUI, as the `chat` application starts it, has the connection
already: in a chat, open the + menu, then Tools, and switch on Marigold
applications. An Open WebUI first started by an earlier version keeps
the settings it has. Add the connection under Settings, Integrations,
Tools: type MCP, URL `http://api:8000/mcp`, no authentication, and the
connection ID `marigold`.

## OpenAI-compatible endpoints

`GET /v1/models`, `POST /v1/chat/completions` and `POST /v1/embeddings`
wrap the submit and poll path for unmodified OpenAI SDK clients
(Open WebUI, LangChain, LangGraph, Continue and others).

- `stream=true` returns correctly framed SSE chunks, without
  token-level streaming.
- Tool calls carry ids in both directions, so several calls in one
  turn round-trip. `tool_choice` accepts `auto` and `none`.
- `response_format` (`json_object`, `json_schema`) is checked after
  generation; a reply that does not match fails the request with 422
  (`output_invalid`).
- `chat_template_kwargs` passes through to the model's chat template,
  for example `{"enable_thinking": false}` for Qwen3.
- `X-Marigold-Application-Id` attributes a request to an application.
- A request for a model not in the catalogue fails with 400. A request
  for a model the worker failed to load fails with 409, and the error's
  `message` is the failure reason.

`tool-call-conformance` in the examples registry checks all of this
against the instruct models in a catalogue.
