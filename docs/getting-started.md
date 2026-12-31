---
title: Getting started
description: Install the marigold CLI, start a self-hosted platform with Docker Compose, install an application from a registry, cache its models and run it.
nav_order: 1
---

# Getting started

Install the CLI, start the platform with Docker Compose, and run an
application from a registry.

## Prerequisites

- Docker and Docker Compose
- an NVIDIA GPU and the NVIDIA Container Toolkit
- Python 3.12 or later, with pipx or uv
- a Hugging Face token, for gated models (not required here)

## Install the CLI

```sh
pipx install bayis-marigold        # or: uv tool install bayis-marigold
marigold --version
```

If the default Python is older than 3.12, add `--python python3.12`
(pipx) or `--python 3.12` (uv).

| | pipx | uv |
|---|---|---|
| upgrade | `pipx upgrade bayis-marigold` | `uv tool upgrade bayis-marigold` |
| remove | `pipx uninstall bayis-marigold` | `uv tool uninstall bayis-marigold` |

Models run in containers. Images are pulled on first start.

## The marigold state directory

Models, databases, installed applications and outputs are stored in one
cache directory. The default is `~/.marigold/cache`. Model weights
require substantial disk space; a separate drive is recommended.

Set the location in `~/.marigold/marigold-host.toml`:

```toml
[platform]
compose_files = ["core", "cpu", "gpu"]     # omit "gpu" for a CPU worker

[storage]
location = "/data/marigold"                # default: ~/.marigold/cache
```

See [Configuration](configuration.md) for the search order and all
settings.

Create the directory layout:

```sh
marigold cache init
```

```
/data/marigold/data/
  models/          downloaded weights
  postgres/        platform database
  applications/    installed applications, their outputs and evals
  outputs/         binary inference outputs
  tmp/             worker offload space
```

Docker does not create missing directories: containers fail to start
without this layout.

## Install an application

```sh
marigold registry add https://examples.marigold.run/
marigold application install control-plane-test
marigold application list
```

`registry add` records the registry in `marigold-host.toml`. `install`
downloads the archive and verifies its checksum. See
[Installing](installing.md) for versions and multiple registries.

## Download model weights

```sh
marigold cache populate control-plane-test
```

Downloads the models listed in the application's `models.yaml` and
registers them in the catalogue. Failed downloads are reported and
skipped. No other command downloads models.

## Run the application

```sh
marigold application start control-plane-test
marigold application logs control-plane-test
```

`start` starts the platform if required, then the application's
container. Interactive API documentation is at
`http://localhost:8000/docs`.

`control-plane-test` sends one request to each model in the catalogue
and prints the result. The first request to each model includes its load
time. The exit status is 0 if every request completed:

```sh
marigold application status control-plane-test
```

## Call it from your own code

```python
from openai import OpenAI

client = OpenAI(base_url="http://localhost:8000/v1", api_key="unused")
model = client.models.list().data[0].id
reply = client.chat.completions.create(
    model=model,
    messages=[{"role": "user", "content": "Say hello."}],
)
print(reply.choices[0].message.content)
```

API keys are not validated. See [API](api.md) for native endpoints.

## When a model fails

```sh
marigold models inspect                   # catalogue, with status
marigold models inspect qwen/qwen3-8b     # settings, last load, usage, events
marigold cache inspect qwen/qwen3-8b      # files on disk
```

A model that fails to load is marked as failed, and requests for it
return 409 with the reason. To retry:

1. Correct the cause. For insufficient VRAM, enable 4-bit quantisation
   in [Model settings](configuration.md#model-settings).
2. Clear the failure: `marigold cache populate <application>`.

## Stopping

```sh
marigold application stop control-plane-test   # the application
marigold platform stop                          # all applications and the platform
```

## Starting over

Reset the platform database and keep downloaded models:

```sh
marigold platform stop
sudo rm -rf /data/marigold/data/postgres
marigold platform start
marigold cache populate <application>
```

See [Data directories](architecture.md#data-directories) for the effect
of deleting other directories.

## Running air-gapped

After images are pulled and `cache populate` has completed, no network
connection is required. The worker makes no outbound connections.

## Next

- [Building](building.md)
- [Examples](examples.md)
