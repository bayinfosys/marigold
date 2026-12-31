# Marigold

[![PyPI](https://img.shields.io/pypi/v/bayis-marigold)](https://pypi.org/project/bayis-marigold/)
[![GitHub tag](https://img.shields.io/github/v/tag/bayinfosys/marigold)](https://github.com/bayinfosys/marigold/tags)

Package manager and runtime for local AI applications.

Applications install by name from registries. They share one model cache
and one GPU queue, and access models through a typed API with
OpenAI-compatible chat and embeddings.

| Layer | Description |
|---|---|
| Platform | model cache, catalogue, worker and API. One per host |
| Application | code and a list of required models, installed by name |
| Instance | application code in its own container, with access to the API only |

Documentation: [docs/](docs/README.md), published at
[marigold.run/docs](https://marigold.run/docs/).

## Status

Early stage. Application interfaces are stable: `marigold.toml`,
`models.yaml`, the instance environment, the API routes and the registry
index; see [What is stable](docs/applications.md#what-is-stable). The CLI
and the host configuration may change.

Issues and questions are welcome. Open an issue before submitting a pull
request.

## Prerequisites

- Docker and Docker Compose
- NVIDIA Container Toolkit, for a GPU worker
- Python 3.12 and pipx or uv, for the `marigold` command
- A Hugging Face token, for gated models

## Quickstart

<!-- The marigold.run home page renders this block. Keep it to commands. -->
```sh
pipx install bayis-marigold
marigold cache init
marigold registry add https://examples.marigold.run/
marigold application install chat
marigold cache populate chat
marigold application start chat
```

Open WebUI is available at `http://localhost:3000`. `cache populate`
downloads the models and can take a long time. See
[Getting started](docs/getting-started.md).

## Operating

```sh
marigold status platform                 # containers, version, workers
marigold status usage                    # requests, time, memory and power per model
marigold models inspect                  # catalogue, with status
marigold models inspect qwen/qwen3-8b    # settings, last load, usage, events
marigold application verify              # installed files against digests
```

- [When a model fails](docs/getting-started.md#when-a-model-fails)
- [Model settings](docs/configuration.md#model-settings), such as 4-bit quantisation
- [Data directories](docs/architecture.md#data-directories), and resetting the database

## Documentation

| Page | Content |
|---|---|
| [Getting started](docs/getting-started.md) | installation and first application |
| [Applications](docs/applications.md) | concepts; [building](docs/building.md), [publishing](docs/publishing.md), [installing](docs/installing.md), [finding](docs/finding.md) |
| [Evals](docs/evals.md) | evaluation on datasets with reference answers |
| [Examples](docs/examples.md), [Showcase](docs/showcase.md) | the project's registries |
| [Porting](docs/porting.md) | migration of existing applications |
| [Configuration](docs/configuration.md) | `marigold-host.toml` |
| [Deployment](docs/deployment.md) | external databases, object storage, worker hosts |
| [Model types](docs/model-types.md) | inputs and outputs of each type |
| [API](docs/api.md) | API reference |
| [Architecture](docs/architecture.md), [Principles](docs/principles.md) | system design |

## Development

Work is planned and recorded in [workplans/](workplans/) with
[workplan](https://workplan.bayis.co.uk/). Each task is one commit, and
each workplan is one squash commit on master.

<a href="https://workplan.bayis.co.uk/board/?host=github.com&repo=bayinfosys/marigold">
  <img src="https://raw.githubusercontent.com/bayinfosys/marigold/HEAD/workplans/board.svg"
       alt="The workplan board of bayinfosys/marigold" width="600"></a>

## Repository structure

```
package/src/marigold/
  api/          FastAPI application
  backend/      Postgres queue and notifications
  cli/          the marigold command
  compose/      compose files and Dockerfile
  core/         types, schemas, settings, catalogue, storage
  evals/        evaluation runner
  models/       worker and model handlers
  tools/        cache container
docs/           documentation
scripts/        build, deployment and documentation scripts
workplans/      planned and completed work
```

Example applications:
[marigold-examples](https://github.com/bayinfosys/marigold-examples).
