---
title: API
description: "Marigold API reference: jobs, binary outputs, catalogue, status, applications, MCP and the OpenAI-compatible endpoints."
nav_order: 11
---

# API

| Client | Address |
|---|---|
| host | `http://localhost:8000` |
| application instance | `$MARIGOLD_API_BASE` |

Interactive documentation: `/docs`.

## Submitting and polling

```sh
curl -si http://localhost:8000/models/instruct/qwen/qwen3-0.6b \
  -H 'Content-Type: application/json' \
  -d '{"messages": [{"role": "user", "content": "Hello"}]}'
```

| Route | Description |
|---|---|
| `POST /models/{model_type}/{model_name}` | submit a job. Returns `message_id`, and the output's address in `Location` |
| `GET /outputs/{message_id}` | 202 while the job is queued or running. 200 with `status` (`complete` or `error`) and `result` when it ends |
| `GET /outputs/{message_id}/{field}` | content of an image, audio or video output |
| `DELETE /outputs/{message_id}` | delete the output |

The request body contains the fields of the [model type](model-types.md).
`model` is optional and must match the path.

`message_id` is a hash of the model type, model name and body. Identical
requests return the stored output. Changes to a model's weights or
settings do not change the hash: delete the output or set `nonce`.

Optional fields of every request:

| Field | Description |
|---|---|
| `application_id` | value of `MARIGOLD_APPLICATION_ID`. Recorded with usage, and part of the hash |
| `nonce` | any value. A new value forces a new result |

Errors at submission:

| Code | Meaning |
|---|---|
| 400 | the model is not in the catalogue, or `model` does not match the path |
| 404 | the model type accepts no requests |
| 409 | the model failed to load. `message` contains the reason |
| 422 | the body does not match the request schema of the model type |
| 503 | the platform's tables do not exist |

Any route returns 503 when the platform's database is unavailable. The API
reconnects when the database answers again.

Error responses contain `status` (`error`) and `message`. 422 responses
contain `detail`, with the location of each invalid field.

Example client: `control-plane-test` in the [examples](examples.md)
registry.

## Binary outputs

Results with binary content contain references in `outputs`, each with
`path`, `mimetype`, `bytes` and `sha256`. Retrieve the content from
`GET /outputs/{message_id}/{field}`. See
[Output storage](configuration.md#output-storage).

## Catalogue

| Route | Returns |
|---|---|
| `GET /models` | all models |
| `GET /models/{model_type}` | models of one type |
| `GET /models/{model_type}/{model_name}` | one model, with request schema, settings, events and usage |

`marigold cache populate` adds models to the catalogue.

### One model

Additional fields of `GET /models/{model_type}/{model_name}`:

| Field | Description |
|---|---|
| `failed_reason` | load error, or null |
| `request` | JSON Schema of the request body. Null for types that accept no requests |
| `settings` | resolved [settings](configuration.md#model-settings), each with `value` and `source`: `default`, `application`, `host`, `host type` or `host name` |
| `last_load` | latest `MODEL_LOADED` or `MODEL_LOAD_FAILED` event, or null |
| `events` | latest 50 [lifecycle events](architecture.md#lifecycle-events), newest first |
| `usage` | summary of all recorded requests |

Fields of `usage`. Without requests, counts are 0 and other fields null:

| Field | Description |
|---|---|
| `requests` | number of requests |
| `first_at`, `last_at` | time of the first and last request, UTC |
| `input_tokens`, `output_tokens` | totals |
| `duration_ms` | percentiles of request duration: `p50`, `p90`, `p99` |
| `inference_ms` | sum of inference time |
| `load_time_ms_mean` | mean load time |
| `vram_bytes_peak` | highest VRAM use of any request |
| `power_watts_mean`, `power_watts_peak` | mean and highest GPU power |

`GET /status/usage` returns the same fields for each `model_type`,
`model_name` and `application_id`.

Example, with a subset of the fields:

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

## Status

| Route | Returns | CLI |
|---|---|---|
| `GET /status` | version, start time and database status. 503 without a database connection | `marigold status platform` |
| `GET /status/platform` | version, host `[models]` settings, and the hardware, drivers and library versions of running workers | `marigold status platform` |
| `GET /status/workers` | running workers, each with its loaded model, settings, dtype and bytes per device | `marigold status platform` |
| `GET /status/queues?period=300` | waiting and running requests, last activity and throughput of each model | `marigold status queues` |
| `GET /status/usage` | usage totals for each model and application | `marigold status usage` |
| `GET /status/usage/export?format=csv` | one record per request; `format` is `csv` (default) or `json` | `marigold status usage export` |

`/status/platform` contains only values that affect results, for storage
with a result. Restarts do not change it. Workers with identical
environments are listed once. The CLI command also lists containers.

Workers report every minute and are listed for three minutes after their
last report.

### Queues

```sh
marigold status queues
marigold status queues --period 3600 --all
watch marigold status queues
```

One entry per model in the catalogue, longest queue first:

| Field | Description |
|---|---|
| `waiting` | requests in the queue |
| `running` | requests claimed by a worker and not ended |
| `oldest_at` | time at which the oldest waiting request was queued |
| `last_queued_at`, `last_dequeued_at` | latest submission, and latest request claimed by a worker |
| `queued`, `completed`, `failed` | requests in the last `period` seconds. Default 300 |
| `remaining_seconds` | time to end the waiting and running requests at the rate of the period. `null` without a rate |
| `failed_reason` | error of the last load. The model accepts no requests |

Requests answered from stored results are not queued, and not counted.
Work that an application has not submitted yet is not included. The
command omits models without requests in the period, unless `--all` is
given.

### Usage

```sh
marigold status usage
marigold status usage --since 2026-12-31 --application semantic-search
marigold status usage export --model baai/bge-m3 > usage.csv
curl -o usage.json "http://localhost:8000/status/usage/export?format=json"
```

Query parameters and options:

| Parameter | Option | Description |
|---|---|---|
| `model` | `--model` | model name |
| `application` | `--application` | application id |
| `since` | `--since` | earliest time, ISO 8601. UTC unless a zone is given |
| `until` | `--until` | end of the period, exclusive |

Fields of an exported record:

| Field | Description |
|---|---|
| `recorded_at` | time the request ended, UTC |
| `message_id` | request identifier |
| `model_type`, `model_name` | model |
| `application_id` | submitting application, or empty |
| `duration`, `inference` | total and inference time, ms |
| `input_tokens`, `output_tokens` | token counts |
| `memory_usage` | peak process memory, KB |
| `load_time_ms` | load time of the model, repeated for each request |
| `model_size_bytes` | model size |
| `vram_usage_bytes`, `vram_usage_bytes_peak` | VRAM in use, and its peak |
| `cpu_offload_bytes` | model bytes off the GPU |
| `power_watts_mean`, `power_watts_peak` | GPU power |
| `worker_id` | worker |

The JSON document contains `schema` (`marigold-usage/1`), `exported_at`
and `requests`. User ids and host names are not exported.

Limitations:

- Requests answered from the results cache have no record.
- GPU power is sampled every 0.1 s. Values for shorter requests come from
  few samples.

## Applications

`GET /apps` lists installed applications:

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

| Field | Description |
|---|---|
| `version` | installed version |
| `status` | see below |
| `api` | address of the application's API, or null |
| `tools` | operations listed in the [manifest](building.md#endpoint). Null: all |

| `status` | Description |
|---|---|
| `running` | the container is running and its port, if any, accepts connections |
| `unavailable` | the container is running and its port does not accept connections |
| `stopped` | no container is running |

`status` is determined at each request. Applications are listed after
`marigold cache populate <name>` or a platform start.

### An application's own API

`/apps/<name>/api/...` forwards requests to the application. Methods:
`GET`, `HEAD`, `POST`, `PUT`, `PATCH`, `DELETE` and `OPTIONS`.

```sh
curl http://localhost:8000/apps/hello-tools/api/openapi.json
```

- The path after `/apps/<name>/api`, the query, body and headers are
  forwarded, including `X-User-Id`.
- `X-Forwarded-Prefix` contains the removed prefix.
- Bodies are streamed. WebSocket connections are not supported.
- The time limit is 30 seconds without data. For longer work, submit a
  job with the caller's `X-User-Id` and return its `message_id`.

`GET /apps/<name>/` returns the application's web page, if any.

Errors from the platform, with `status` and `message`:

| Code | Meaning |
|---|---|
| 404 | the application is not installed |
| 501 | the application declares no endpoint |
| 502 | the application is stopped or does not accept connections |
| 504 | no data for 30 seconds |
| 508 | the request has passed through four applications |

Other status codes are the application's own.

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
server over Streamable HTTP. It offers the operations of running
applications as tools, named `<application>__<operation>`, such as
`hello-tools__count_words`. The list is generated for each request.

| Tool field | Source |
|---|---|
| name | application name, and function name or operation id |
| title | operation summary |
| description | operation description, then application description |
| arguments | path and query parameters, and fields of the JSON body |
| result | text, structured data when the schema is an object, or an image |

Query parameters limit the tools that are listed and accepted:

| Address | Tools |
|---|---|
| `/mcp?apps=models,semantic-search` | the named applications |
| `/mcp?access=read` | operations that only read |
| `/mcp?apps=semantic-search&access=read` | both limits |

Unknown values are errors. An operation is `read` when
[tagged](building.md#tools), or when its method is `GET`. Tools include
MCP's `readOnlyHint`. Applications can
[restrict their tools](building.md#tools).

Calls follow the rules of
[the application's own API](#an-applications-own-api). Failures are
returned as error results.

Security:

- `/mcp` does not authenticate. The query parameters select tools; they
  do not restrict access to the host.
- Tool results can contain external text, including instructions to the
  model. Use `?apps=` to separate tools that read external content from
  tools that modify data.
- Requests with an `Origin` other than `localhost` return 403.

List the tools:

```sh
curl -s http://localhost:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}'
```

Call a tool:

```sh
curl -s http://localhost:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc": "2.0", "id": 1, "method": "tools/call",
       "params": {"name": "hello-tools__count_words",
                  "arguments": {"text": "one two three"}}}'
```

With [FastMCP](https://gofastmcp.com/):

```sh
pip install fastmcp
fastmcp list http://localhost:8000/mcp
fastmcp call http://localhost:8000/mcp hello-tools__count_words text="one two three"
```

The API log states the reason for each omitted operation.

Open WebUI, started by the `chat` application, includes the connection.
Enable it in a chat under +, Tools, Marigold applications. For an
instance created by an earlier version, add it under Settings,
Integrations, Tools: type MCP, URL `http://api:8000/mcp`, no
authentication, ID `marigold`.

## OpenAI-compatible endpoints

| Route | Description |
|---|---|
| `GET /v1/models` | list models |
| `POST /v1/chat/completions` | chat with an `instruct` model |
| `POST /v1/embeddings` | embeddings from a `text-embedding` model |

| Parameter | Support |
|---|---|
| `stream` | SSE chunks, sent after generation completes |
| `tools`, `tool_choice` | `auto` and `none`. Several calls per turn |
| `response_format` | `json_object` and `json_schema`, validated after generation. Mismatch returns 422 `output_invalid` |
| `chat_template_kwargs` | passed to the chat template, such as `{"enable_thinking": false}` for Qwen3 |
| `X-Marigold-Application-Id` header | application recorded with usage |

| Code | Meaning |
|---|---|
| 400 | the model is not in the catalogue |
| 409 | the model failed to load. `message` contains the reason |
| 422 | the output does not match `response_format` |
