---
title: Building an application
description: The files an application holds, how to declare its models, what an instance can rely on, and how to run and package it.
nav_order: 3
---

# Building an application

## Start from the template

[marigold-application-template](https://github.com/bayinfosys/marigold-application-template)
contains an application with an HTTP API and [tools](#tools), a test, and
a workflow that publishes the repository as a [registry](publishing.md).
Select **Use this template** on GitHub.

## Layout

```
my-registry/                  repository
  marigold-registry.toml      registry name and description
  my-app/                     one application
    marigold.toml             identity, model files, command
    models.yaml               required models
    main.py                   entry point
    README.md
  tests/                      tests for all applications
  .github/workflows/          test on push, publish on v* tag
```

An application is one folder. Its archive contains that folder only. A
repository can contain several applications.

## marigold.toml

```toml
[application]
name = "my-app"
description = "Description of the application."
models_yaml = ["models.yaml"]

[application.urls]
repository = "https://github.com/<owner>/<repo>"

[execution]
command = ["python", "main.py"]

[environment]
EXAMPLE_SETTING = "value"
```

| Key | Required | Description |
|---|---|---|
| `[application].name` | to package | lowercase letters, digits and single hyphens, up to 59 characters. Default when run from a directory: the directory name |
| `[application].description` | no | shown in registries and catalogue pages |
| `[application].marigold_version` | no | marigold version the application was written for, such as `"0.9.0"`. Installing on another minor version prints a warning |
| `[application].models_yaml` | no | model files, relative to the application root. Default: `["models.yaml"]` |
| `[application].compose_files` | no | additional platform services, such as `["webui"]` |
| `[application].requires` | no | required applications, as `name>=version`. Recorded, not resolved |
| `[application].database` | no | `true` provides a Postgres [database](#database) |
| `[application.urls]` | no | links for the catalogue page |
| `[application.endpoint]` | no | the application's HTTP API; see [Endpoint](#endpoint) |
| `[execution].command` | no | command, as a list. Default: `python main.py` |
| `[execution].image` | no | container image. Default: `marigold-executor-python` |
| `[execution].name` | no | container name |
| `[environment]` | no | variables for the application's container. Names starting with `MARIGOLD_` are not permitted |
| `[aliases]` | no | models supplied as parameters; see [Aliases](#aliases) |
| `[evals]` | no | evaluation settings; see [Evals](evals.md) |

Unknown sections and keys are errors. Host sections (`[platform]`,
`[storage]`, `[database]`, `[registry]`, `[network]`, `[resources]`) are
permitted in `marigold-host.toml` only; see
[Configuration](configuration.md).

### Platform services

`compose_files` adds services to the host's list. `webui` adds Open
WebUI. For these applications, `[environment]` also supplies the
variables named in the service's compose file, such as
`RAG_EMBEDDING_MODEL`.

### Images

| Image | Use | Contents |
|---|---|---|
| `ghcr.io/bayinfosys/marigold-executor-python` | scripts (default) | Python 3.12, `httpx`, `psycopg` |
| `ghcr.io/bayinfosys/marigold-executor-python-api` | HTTP APIs | as above, with `fastapi` and `uvicorn` |

An image without a tag receives the platform's tag. A tag or digest in
`[execution].image` is used unchanged.

### Endpoint

```toml
[application.endpoint]
port = 8080
```

| Key | Required | Description |
|---|---|---|
| `port` | yes | container port of the API |
| `openapi` | no | path of the OpenAPI document. Default: `/openapi.json` |
| `tools` | no | operations offered as [tools](#tools). Default: all. `[]` offers none |

The server must listen on `0.0.0.0`. Applications can use the same port,
since each instance has its own container.

The API is available at `/apps/<name>/api`; see
[An application's own API](api.md#an-applications-own-api). The platform
reads the endpoint from the installed copy. After changing this section,
reinstall the application and run `cache populate`.

Example:

```python
from fastapi import FastAPI

app = FastAPI()

@app.get("/search")
async def search(query: str) -> list[str]:
    """Find documents that match the query."""
    ...
```

```toml
[application.endpoint]
port = 8080

[execution]
image = "ghcr.io/bayinfosys/marigold-executor-python-api"
command = ["uvicorn", "main:app"]
```

The image runs uvicorn on `0.0.0.0:8080` with the root path
`/apps/<name>/api`. For other images, configure both. The platform
removes the prefix from each request and supplies it in
`X-Forwarded-Prefix`.

Example application: `hello-tools` in the [examples](examples.md)
registry.

#### A web page

The response at `/` is served at `/apps/<name>/`:

```python
@app.get("/", include_in_schema=False)
async def page() -> FileResponse:
    return FileResponse("page.html")
```

`include_in_schema=False` excludes the page from the tools. In the page,
use relative addresses under `api/` for API calls and static files:
`fetch("api/search?query=...")`.

### Tools

The platform's [MCP server](api.md#applications-as-tools) offers each
operation in the OpenAPI document as a tool. An operation is one method
on one path, such as `POST /count-words`.

| Tool field | Source in FastAPI |
|---|---|
| name | function name |
| description | docstring |
| argument descriptions | `Field(description=...)` |

Language models select tools by these texts. State the purpose of the
operation and when to use it.

Tag each operation `read` or `write`:

```python
@app.post("/query", tags=["read"])
```

`/mcp?access=read` offers `read` operations only. Without a tag, `GET` is
`read` and other methods are `write`.

To offer selected operations, list their names or operation ids:

```toml
[application.endpoint]
port = 8080
tools = ["search", "recent"]
```

Other operations remain available at `/apps/<name>/api`.

Limits:

- Requests and responses are JSON, parameters or text. File uploads are
  not supported.
- Responses must begin within 30 seconds. For longer work, provide one
  operation that submits a job and returns its id, and one that returns
  the result.

### Calling another application

Call `$MARIGOLD_API_BASE/apps/<name>/api`, and list the application in
`[application].requires`. Forward these headers from the incoming
request, when present:

| Header | Purpose |
|---|---|
| `X-User-Id` | user identity for the second application and its model jobs |
| `X-Marigold-Hops` | loop detection. Requests are rejected after four applications |

### Database

```toml
[application]
name = "my-app"
database = true
```

`MARIGOLD_APPLICATION_DATABASE_URL` contains the address of a Postgres 17
database with [pgvector](https://github.com/pgvector/pgvector) enabled.

- The database is named after the application and shared by its instances.
- It is created before the first start. The application creates its own
  tables.
- It is retained when the application is stopped, upgraded or
  uninstalled.
- Other applications cannot connect to it.

To use an external database, set
[`MARIGOLD_APP_DATABASE`](configuration.md#application-databases) at
start. Connection strings in `marigold.toml` are not permitted.

Example application: `hello-database` in the [examples](examples.md)
registry.

## models.yaml

```yaml
_templates:
  model: &model
    provider: huggingface

models:
  - { <<: *model, name: qwen/qwen3-0.6b, type: instruct }
  - { <<: *model, name: sentence-transformers/all-minilm-l6-v2, type: text-embedding }
```

| Field | Description |
|---|---|
| `name` | Hugging Face repository |
| `type` | [model type](model-types.md) |
| `provider` | `huggingface` |
| `input`, `output` | optional. Default: from the type |
| `settings` | optional [model settings](#model-settings) |

`_templates` contains YAML anchors for repeated fields. To use several
files:

```toml
[application]
models_yaml = ["models-instruct.yaml", "models-embed.yaml"]
```

To validate without downloading:

```sh
marigold cache validate ./my-app
```

### Aliases

An alias is the application's name for a model supplied as a parameter.
Each has an initial value:

```toml
[aliases]
embedding = "sentence-transformers/all-minilm-l6-v2"
reranker = "text-similarity"
```

| Value | Example | Matches |
|---|---|---|
| name | `baai/bge-m3` | every model with the name |
| type | `text-similarity` | every model of the type |
| type and name | `text-embedding/openai/clip-vit-base-patch32` | one model |

Models in `models.yaml` are searched first, in file order, then models on
the platform. The initial model is the first match. An alias has no type:
its values can be models of different types.

`marigold application evaluate` runs the application with each
combination of models; see [Evals](evals.md). Aliases cannot yet be set
at `application start`.

### Model settings

`settings` contains values for the model's loader and handler. Names
consist of lowercase letters, digits and underscores. Settings apply to
the declaring model only. Host settings take precedence; see
[Configuration](configuration.md#model-settings).

```yaml
models:
  - name: qwen/qwen3-8b
    type: instruct
    provider: huggingface
    settings:
      load_in_4bit: true
  - name: stabilityai/stable-diffusion-xl-base-1.0
    type: txt2img
    provider: huggingface
    settings:
      num_steps: 30
```

Loader settings (boolean):

| Setting | Description | Default |
|---|---|---|
| `load_in_4bit` | quantise the weights to 4-bit as they load; needs a GPU | `false` |
| `use_fast` | load the fast tokenizer | `false` |
| `trust_remote_code` | run Python code from the model's repository during the load | `false` |
| `low_cpu_mem_usage` | load the weights without a full copy in host memory | `true` |

Handler settings (string, number or boolean):

| Type | Setting | Default |
|---|---|---|
| `txt2img` | `num_steps`; `diffusers_quant_components`, a comma-separated list of the components to quantise; `diffusers_device_map`, JSON mapping a component to a device | `10`; by model; `cuda:0` |
| `txt2vid` | `num_steps` | `50` |
| `img2vid` | `num_steps`; `keyframe_mode`: `single`, `start_end` or `multi` | `25`; `single` |
| `vid2vid` | `num_steps`; `max_input_frames` | `50`; `24` |
| `vid2txt` | `input_mode`: `image_frames` or `video`; `max_frames` | `image_frames`; `8` |
| `obs2act` | `action_dim`; `prompt_template`; `proprioception_mode`: `text` or `none` | `7`; the OpenVLA prompt; `text` |
| `txt2audio` | `num_inference_steps`, for AudioLDM2 | `200` |
| `image-embedding` | `precision`, decimal places in each value | `3` |
| `tts` | `model_langcode`, the language the model speaks | unset |

## What an instance can rely on

### Mounts

| Path | Contents | Mode |
|---|---|---|
| `/app` | application root and working directory | read-only |
| `/outputs` | the application's output directory | read-write |

### Environment

| Variable | Value |
|---|---|
| `MARIGOLD_API_BASE` | API address, `http://api:8000` |
| `MARIGOLD_APPLICATION_NAME` | application name |
| `MARIGOLD_APPLICATION_ID` | instance identity. Equal to the name for a single instance |
| `MARIGOLD_APPLICATION_DATABASE_URL` | database address, with `database = true` |
| `LOG_LEVEL` | host log level. Default: `INFO` |
| names in `[environment]` | as declared. May replace `LOG_LEVEL` |

### Network

Instances join the `marigold-applications` network. The API is
reachable. The platform's Postgres, the worker and the cache container
are not.

### Lifecycle

Containers are not restarted on exit (`restart: "no"`). `marigold
application status` shows the exit code.

### Restrictions

Instances have no access to other host directories, the Docker socket or
the platform database.

## Running while you develop

```sh
marigold application create ./my-app -o /tmp
marigold application install /tmp/my-app-local.tar.gz
marigold cache populate my-app
marigold application start ./my-app
marigold application logs my-app
```

`application start ./my-app` mounts the working directory. Changes take
effect at the next start. `cache populate` reads the installed copy:
after changing `models.yaml`, reinstall and populate again.

`application start` accepts an installed name, a directory or an archive,
in that order.

## Testing

Test the application through its HTTP API. Use FastAPI's `TestClient` to
call it and httpx's `MockTransport` to replace the platform. No
containers or models are required. See the
[template](#start-from-the-template) for an example.

Tests outside the application's folder are excluded from its archive.

## Packaging

```sh
marigold application create ./my-app -o dist/
```

Writes `dist/my-app-local.tar.gz` and prints the digest. The version is
the tag of the publishing registry, or `local`. `--version v0.1.0` sets
it manually.

Archives are reproducible. They contain the files listed in the
[manifest](manifests.md), without ownership, and with read and execute
permissions only.

`install` stores each application under `data/applications`:

| Path | Contents |
|---|---|
| `_archives/<sha256>.tar.gz` | archive |
| `_src/<digest>/` | extracted files |
| `installed.json` | name, version and digest of installed applications |

`uninstall` removes the index entry and the extracted files. The archive
and cached models are retained.

`application diff <old> <new>` compares two applications. Each is an
installed name, a directory or an archive.

## README

Describe the application and its directories. Omit installation commands:
catalogue pages generate them.

## Not yet built

- services supplied by an application; see
  [Porting](porting.md#applications-with-a-web-interface)
- aliases at start: `application start --alias name=value`
- run records and a runs API
- applications defined by role files, without code
- several instances of one application
- `application start --attach`, returning the exit code
- limits on archive size and member count
