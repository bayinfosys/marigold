---
title: Architecture
description: "Components of a running Marigold system: layers, networks, mounts, data, events and failure handling."
nav_order: 14
---

# Architecture

Components of a running system, and the resources each can access. See
[Principles](principles.md) for the reasons.

## Overview

```mermaid
flowchart LR
    classDef gw  fill:#FAC775,stroke:#854F0B,color:#412402,stroke-width:1.5px
    classDef svc fill:#B5D4F4,stroke:#185FA5,color:#042C53,stroke-width:1.5px
    classDef app fill:#D3D1C7,stroke:#5F5E5A,color:#2C2C2A,stroke-width:1.5px
    classDef st  fill:#9FE1CB,stroke:#0F6E56,color:#04342C,stroke-width:1.5px

    HF([HuggingFace]):::app
    CLIENT([external client]):::app

    subgraph APPS[marigold-applications]
        APP1["instance\n(application code)"]:::app
        APP2["instance\n(application code)"]:::app
    end

    subgraph CORE[marigold-core]
        CACHE["cache-init\nartefact gateway"]:::gw
        API["api\nrequest gateway"]:::gw
        PG[("postgres\ncatalogue, queues, results")]:::st
        WRK["worker"]:::svc
    end

    DISK[/"model cache\n(host disk)"/]:::st

    HF -->|weights| CACHE
    CACHE -->|writes| DISK
    CACHE -->|tables, catalogue| PG
    APP1 & APP2 -->|HTTP| API
    CLIENT -->|HTTP :8000| API
    API -->|enqueue, read| PG
    PG -->|claim| WRK
    WRK -->|read-only| DISK
    WRK -->|results| PG
```

## Three layers

### Platform

Postgres, the API, the worker and the cache container. One per host.
Compose project `marigold`, configured by `marigold-host.toml`.

```sh
marigold platform start
marigold status platform
marigold platform logs [service]
marigold platform stop
```

`platform stop` stops all applications first. The platform's project
owns the `marigold-applications` network, which instances require.

### Application

A directory or archive with `marigold.toml`, `models.yaml` and code,
installed in the cache by name. See [Building](building.md).

### Instance

Application code in its own container. Compose project
`marigold-<application>`.

```sh
marigold application start <name>
marigold application status <name>
marigold application logs <name>
marigold application stop <name>
```

`application start` starts the platform if required. `application stop`
does not affect the platform or other applications. Services added by
`compose_files` stop when no running application requires them.

### Evals

A temporary container from the image `marigold-evals`, started in the
application's project by `application evaluate`. It sends requests to the
models through the platform's API and exits. A later one collects the
results. See [Evals](evals.md).

## Code layers

Subpackages of `marigold` in `package/src/marigold`. A component imports
from lower layers only, and not from components in its own layer.

| Layer | Components | Content |
|---|---|---|
| 3 entry points | cli, tools | CLI, cache container |
| 2 services | api, models | API, worker and handlers. Connected by the queue and tables only |
| 1 adapters | backend | Postgres implementations of the core interfaces |
| 0 core | core | types, schemas, settings, catalogue, queue and notification interfaces |

`evals` is a separate program in its own container, and uses the API.

## Gateways

| Component | Function |
|---|---|
| cache container | downloads weights, reads installed applications, creates tables, writes the catalogue. The only component that requires outbound access or writes the model cache |
| API | receives requests from applications and external clients, forwards requests to applications, serves tools at `/mcp`. The only component on both networks |

The worker uses Postgres and the model cache, which is mounted
read-only. It makes no outbound connections (`HF_HUB_OFFLINE` is set).

The API trusts the `X-User-Id` header; see
[Authentication](configuration.md#authentication).

## Networks

| Network | Members |
|---|---|
| `marigold-core` | postgres, worker, cache-init, api |
| `marigold-applications` | api, databases, all instances |

The API publishes port 8000 on the host. Instances and databases publish
no ports. The API reaches each instance as `app-<name>`, and determines
its status from that name.

`databases` is a Postgres server for applications. It starts with the
first application that sets `database = true`, and runs until `platform
stop`. Each application has its own database and role, without access to
other databases.

Database shells:

```sh
docker compose -p marigold exec postgres psql -U marigold
docker compose -p marigold exec databases psql -U marigold_admin <application>
```

## Mounts

| Host path (under the cache root) | cache-init | worker | api | instance |
|---|---|---|---|---|
| `data/models` | read-write | read-only | -- | -- |
| `data/applications` | read-only (`/applications`) | -- | read-only (`/data/applications`) | -- |
| `data/applications/_src/<digest>` | via the above | -- | -- | read-only (`/app`) |
| `data/applications/<name>/outputs` | -- | -- | -- | read-write (`/outputs`) |
| `data/outputs` | -- | read-write | read-only | -- |
| `data/tmp` | -- | read-write | -- | -- |
| `data/postgres` | -- | -- | -- | -- (postgres only) |
| `data/databases` | -- | -- | -- | -- (databases only) |

The CLI writes `data/applications` on the host. `marigold cache init`
creates the layout with the user's ownership.

With `outputs = "s3"` or `"azure"`, `data/outputs` is not used.

## Data directories

All state is stored in `data/` under the cache root. Stop the platform
before deleting a directory.

| Directory | Content | Effect of deletion |
|---|---|---|
| `data/postgres` | platform database: catalogue, queues, results, usage, workers, events | queued requests, results, usage and events are lost. Run `cache populate` for each application to restore the catalogue |
| `data/models` | model weights | models must be downloaded again with `cache populate` |
| `data/applications` | `installed.json`, `_archives/`, `_src/`, and each application's `outputs/` and `evals/` | applications are uninstalled, and their outputs and evaluation results are lost |
| `data/databases`, `data/databases.key` | application databases and their password key | application databases are lost. Delete both together |
| `data/webui` | Open WebUI chats, users and settings | Open WebUI is reset |
| `data/outputs` | binary outputs | `GET /outputs/{message_id}/{field}` fails for existing results |
| `data/tmp` | worker offload space | none |

`data/postgres`, `data/databases` and `data/webui` are owned by
container users. Deletion requires `sudo`.

### Resetting the database

```sh
marigold platform stop
sudo rm -rf <cache root>/data/postgres
marigold platform start
marigold cache populate <application>     # for each installed application
```

Models are not downloaded again.

## Access model

| Table | cache-init | worker | api |
|---|---|---|---|
| catalogue | write | read | read |
| queue tables | create | read, update, delete | insert, read |
| results, usage | create | write | read |
| workers | create | write | -- |
| events | create | write | write, read |
| applications | write | -- | read |

This is the intended design. It is not enforced: all components use one
Postgres role. Current exceptions:

- the API and the worker create missing tables at start
- the worker writes `failed_reason` to the catalogue

## Inference flow

```mermaid
sequenceDiagram
    participant C as application
    participant A as api
    participant P as postgres
    participant W as worker

    C->>A: POST /models/{type}/{name}
    A->>P: check results cache
    A->>P: write status=queued, enqueue
    A-->>C: 200 {message_id}, Location
    W->>P: SELECT FOR UPDATE SKIP LOCKED
    Note over W: load weights once per idle period, run inference
    W->>P: write status=complete + result
    C->>A: GET Location
    A-->>C: 200 {status, result}
```

Text and vector outputs are stored in Postgres. Binary outputs are stored
in `data/outputs` or object storage.

## Lifecycle events

Events are stored in the `events` table with key `WORKER#<model hash>`
and sort key `EVENT#<timestamp>#<event type>`. They do not expire.

| Event | Published by | When |
|---|---|---|
| `REQUEST_QUEUED` | api | a submission is queued |
| `MODEL_LOADING` | worker | a load starts |
| `MODEL_LOADED` | worker | the model is resident and fits |
| `MODEL_LOAD_FAILED` | worker | the load failed |
| `WORKER_STARTED` | worker | the model's queue starts draining |
| `REQUEST_DEQUEUED`, `REQUEST_PROCESSING` | worker | a message is claimed, then run |
| `REQUEST_COMPLETE`, `REQUEST_ERROR` | worker | a request ends |
| `WORKER_IDLE` | worker | the queue empties, once per idle period |
| `WORKER_EXITING` | worker | the model is released |

Worker events contain `model_name`, `model_type`, `model_hash`,
`worker_id` and `hostname`. Request events also contain `message_id` and
`user_id`. `REQUEST_ERROR` contains the error.

Additional fields of load events:

| Field | `MODEL_LOADED` | `MODEL_LOAD_FAILED` |
|---|---|---|
| `settings` | each resolved setting, `{"value", "source"}` | as far as the load reached |
| `footprint_bytes` | the weights' memory footprint | as far as the load reached |
| `dtype` | the model's dtype | as far as the load reached |
| `placement` | bytes on each device, such as `{"cuda:0": ..., "cuda:1": ...}`; `{"cpu": footprint}` on a worker with no CUDA device | -- |
| `cpu_offload_bytes` | bytes off the GPU, recorded with usage | -- |
| `free_vram_b`, `total_vram_b`, `usable_vram_b` | VRAM across devices after the load | -- |
| `error` | -- | the message recorded as `failed_reason` |

## The catalogue

A row states that a model's weights are in the cache. `marigold cache
populate <name>` downloads missing models, then creates each model's
queue and row. Failed downloads create no row.

The catalogue is shared by all applications. Uninstalling an application
does not remove rows.

| API response | Meaning |
|---|---|
| 400 | the model is not in the catalogue |
| 409 | the model failed to load |
| 503 | the platform's tables do not exist |

## Failure handling

| Failure | Result |
|---|---|
| model download | reported by `cache populate`. Other models continue |
| model load | model marked as failed. The worker continues with other models |
| application | its container exits. Other components are unaffected |
| platform stopped externally | applications continue, and their API calls fail |

### Model load failure

A load fails when the loader raises an error or the weights do not fit in
VRAM. The worker:

1. publishes `MODEL_LOAD_FAILED`
2. ends each queued request with the error `model_load_failed`
3. records the error in `failed_reason`

For insufficient VRAM, the message lists the tensors left off the GPU and
the free and total memory of each device.

While `failed_reason` is set, requests for the model return 409 and are
not queued. `marigold cache populate <application>` clears it. Requests
that ended in an error are not cached and can be repeated.

## Scaling

A worker serves one model at a time and selects the longest queue.
Workers claim messages with `SELECT ... FOR UPDATE SKIP LOCKED`, so
several workers can share a database. Models cannot yet be assigned to
specific workers, other than by the contents of each cache.

## Known gaps

- Postgres roles per component are not implemented.
- `marigold-core` permits outbound connections. The cache container
  requires a separate network before this can be removed.
- Extraction of application archives has no limit on size or member
  count.
