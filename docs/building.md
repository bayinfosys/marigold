---
title: Building an application
description: The files an application holds, how to declare its models, what an instance can rely on, and how to run and package it.
nav_order: 3
---

# Building an application

## Start from the template

[marigold-application-template](https://github.com/bayinfosys/marigold-application-template)
holds a small working application, a test for it, and the workflow that
publishes it. Press **Use this template** on GitHub, clone the
repository it makes, and follow its README. It gives you:

- an HTTP API that other applications can call, and that language models
  can use as [tools](#tools);
- a repository that is also a [registry](publishing.md), so that a `v*`
  tag publishes what is in it.

The rest of this page describes each part.

## Layout

```
my-registry/                  the repository
  marigold-registry.toml      names the registry
  my-app/                     one application
    marigold.toml             identity, model files, what to run
    models.yaml               the models this application requires
    main.py                   the entrypoint
    README.md
  tests/                      tests, for every application here
  .github/workflows/          tests every push, publishes every v* tag
```

An application is one folder, and its archive holds what is in that
folder. A repository can hold several, each packaged and installed on
its own. Beyond `marigold.toml`, the layout of the folder is the
application's. A larger application adds modules, data directories and
further `models.yaml` files as it needs them.

## marigold.toml

```toml
[application]
name = "my-app"
description = "One sentence saying what the application does."
models_yaml = ["models.yaml"]

[application.urls]
repository = "https://github.com/<owner>/<repo>"

[execution]
command = ["python", "main.py"]

[environment]
EXAMPLE_SETTING = "value"
```

| Key | Required | Meaning |
|---|---|---|
| `[application].name` | to package | lowercase letters and digits, single hyphens between them, at most 59 characters |
| `[application].description` | no | shown in registry listings and catalogue pages |
| `[application].marigold_version` | no | the version of marigold the application was written for, such as `"0.9.0"`; installing it on another minor version gives a warning |
| `[application].models_yaml` | no | model files to read, relative to the application root; default `["models.yaml"]` |
| `[application].compose_files` | no | platform services the application adds, such as `["webui"]` |
| `[application].requires` | no | other applications this one uses, as `name>=version`, installed with it |
| `[application].database` | no | `true` gives the application a Postgres database, [below](#database) |
| `[application.urls]` | no | links shown on the catalogue page, such as `repository` |
| `[application.endpoint]` | no | the HTTP API the application serves, [below](#endpoint) |
| `[execution].command` | no | the command the instance runs, as a list; default the image's |
| `[execution].image` | no | the container image the instance runs in |
| `[execution].name` | no | a different name for the instance's containers |
| `[environment]` | no | variables for the application's own container, unchanged. A name that starts with `MARIGOLD_` is refused, since the platform sets those |
| `[aliases]` | no | the models the application takes as parameters, [below](#aliases) |
| `[evals]` | no | what `application evaluate` calls, and the image it runs in; see [Evals](evals.md) |

Unknown sections and keys are errors, so a misspelt key fails when the
file is read. Host settings (`[platform]`, `[storage]`, `[database]`,
`[registry]`, `[network]`, `[resources]`) belong in
`marigold-host.toml`, never in an application; see
[Configuration](configuration.md).

`[application].compose_files` adds services to the platform's own list.
An application that brings open-webui lists `webui`, and starting it
adds that service to the shared platform. For that application,
`[environment]` also sets the variables that the service's compose file
names, such as `RAG_EMBEDDING_MODEL`. Whether the host runs a GPU
worker is the host's decision, made in `marigold-host.toml`.

`[execution].image` may carry a tag or a digest, and is then used as
written. An untagged image gets the platform's tag. The project
publishes two:

| Image | For | Holds |
|---|---|---|
| `ghcr.io/bayinfosys/marigold-executor-python` | code that runs and calls the platform; the default | Python 3.12, `httpx`, `psycopg` |
| `ghcr.io/bayinfosys/marigold-executor-python-api` | code that serves an [endpoint](#endpoint) | the same, with `fastapi` and `uvicorn` |

Running straight from a directory, the directory name stands in for a
missing `name`.

### Endpoint

An application that serves an HTTP API says so in its manifest:

```toml
[application.endpoint]
port = 8080
```

| Key | Required | Meaning |
|---|---|---|
| `port` | yes | the port the code listens on inside its container |
| `openapi` | no | the path of its OpenAPI document; default `/openapi.json` |
| `tools` | no | the operations from that document offered as [tools](#tools): every one when left out, those listed when given, none when `[]` |

Each instance has its own container, so two applications may use the
same port. The code listens on `0.0.0.0`; a server on `127.0.0.1`
answers only inside its own container.

The API is reached at `/apps/<name>/api` on the platform's API, on the
host and from other instances; see
[An application's own API](api.md#an-applications-own-api). The
platform reads the endpoint from the installed copy, as it does the
models, so install the application and run `cache populate` first, and
again after changing the section.

In Python, `main.py` defines the API and nothing about the server:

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

The image tells uvicorn to listen on `0.0.0.0:8080`, and that the
application is served under `/apps/<name>/api`, so the addresses it
writes into its answers and its interactive documentation are right. In
another image, set these yourself: the prefix is removed before the
application sees a request, and arrives as `X-Forwarded-Prefix`.

`hello-tools` in the [examples](examples.md) registry is a complete
application of this kind.

#### A web page

What the application serves at `/` is its web page, at `/apps/<name>/`:

```python
@app.get("/", include_in_schema=False)
async def page() -> FileResponse:
    return FileResponse("page.html")
```

`include_in_schema=False` keeps the page out of the application's
[tools](#tools). The page reaches the application's API at `api/`,
relative to its own address: `fetch("api/search?query=...")`. Scripts,
styles and images that the application serves are under `api/` too.

### Tools

An operation is one method on one path, such as `POST /count-words`; in
Python, one function. A tool is an operation as a language model sees
it: a name, a description and arguments. The platform's
[MCP server](api.md#applications-as-tools) makes a tool of each
operation in the OpenAPI document. The application runs no MCP server,
needs no library for it, and declares nothing beyond its endpoint.

A model decides from the words alone, so write them for it:

- The function's name is the tool's name.
- The docstring says what the operation does and when to use it.
- `Field(description=...)` says what an argument means.

Tag an operation `read` when it leaves what the application keeps as it
was, and `write` when it does not:

```python
@app.post("/query", tags=["read"])
```

`/mcp?access=read` offers the tools that read and no others. With
neither tag, a `GET` counts as reading and anything else as writing.

Operations that write or delete are offered with the rest at `/mcp`. To
offer fewer, list the ones to keep, by name or operation id:

```toml
[application.endpoint]
port = 8080
tools = ["search", "recent"]
```

`tools = []` offers none. An operation left out stays reachable at
`/apps/<name>/api`.

A tool takes JSON, or parameters, and answers in JSON or text within 30
seconds. Work that waits on a model takes two: one that submits the job
and returns its id, one that takes the id and returns the result or says
that it is not ready. File uploads cannot be tools.

### Calling another application

An application calls another at the same address as any client,
`$MARIGOLD_API_BASE/apps/<name>/api`, and lists it under
`[application].requires` so that it is installed too. Pass on two headers
from the request being answered, when it has them:

| Header | Why |
|---|---|
| `X-User-Id` | the second application, and any model job it submits, then act for the same user |
| `X-Marigold-Hops` | the platform counts the applications a request goes through and stops it after four, which ends a loop between applications that call each other |

A call made on a timer, with no request behind it, sends neither.

### Database

```toml
[application]
name = "my-app"
database = true
```

The application receives `MARIGOLD_APPLICATION_DATABASE_URL`, the address
of a Postgres 17 database of its own, with the [pgvector](https://github.com/pgvector/pgvector)
extension enabled:

- the database is named after the application, and every instance of the
  application uses it
- it is there before the code starts, empty the first time; the
  application creates its own tables
- it is kept when the application stops, is upgraded or is uninstalled
- no other application can connect to it, and it holds nothing of the
  platform's

Whoever starts the application may point it at another database, with
[`MARIGOLD_APP_DATABASE`](configuration.md#application-databases). The
code reads `MARIGOLD_APPLICATION_DATABASE_URL` either way. A connection string in
`marigold.toml` is refused, since that file is published with the
application.

`hello-database` in the [examples](examples.md) registry is a complete
application of this kind.

## models.yaml

```yaml
_templates:
  model: &model
    provider: huggingface

models:
  - { <<: *model, name: qwen/qwen3-0.6b, type: instruct }
  - { <<: *model, name: sentence-transformers/all-minilm-l6-v2, type: text-embedding }
```

| Field | Meaning |
|---|---|
| `name` | the model's Hugging Face repository |
| `type` | the model type; every type is listed in [Model types](model-types.md) |
| `provider` | `huggingface` |
| `input`, `output` | optional; filled from the type when absent |
| `settings` | optional; how the model loads and runs, below |

`_templates` holds YAML anchors for repeated fields. An application
lists as many model files as it needs:

```toml
[application]
models_yaml = ["models-instruct.yaml", "models-embed.yaml"]
```

Check a file without downloading anything:

```sh
marigold cache validate ./my-app
```

### Aliases

An alias is the application's own name for a model it takes as a
parameter. `marigold.toml` declares each with its initial value:

```toml
[aliases]
embedding = "sentence-transformers/all-minilm-l6-v2"
reranker = "text-similarity"
```

| Value | Stands for |
|---|---|
| a model, `baai/bge-m3` | that model |
| a model type, `text-similarity` | the first model of the type in `models.yaml`; when it lists none, the platform's first by name |
| both, `text-embedding/openai/clip-vit-base-patch32` | that model, for a name with several types |

`models.yaml` lists models and knows nothing of aliases. A model without
one is a model the application always uses.

`marigold application evaluate` gives an application each combination of
its models; see [Evals](evals.md). Giving a value at `application start`
is not built yet.

### Model settings

`settings:` holds values the worker passes to the model's loader and
handler as it loads the model. A setting's name is lower-case letters,
digits and underscores, such as `load_in_4bit`.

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

The loaders read four settings, each a boolean:

| Setting | Meaning | Default |
|---|---|---|
| `load_in_4bit` | quantise the weights to 4-bit as they load; needs a GPU | `false` |
| `use_fast` | load the fast tokenizer | `false` |
| `trust_remote_code` | run Python code from the model's repository during the load | `false` |
| `low_cpu_mem_usage` | load the weights without a full copy in host memory | `true` |

Handlers read further settings, each a string, number or boolean:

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

A setting applies to the model that declares it and to no other.

## What an instance can rely on

**Mounts**

| Path | Contents | Mode |
|---|---|---|
| `/app` | the application root; the working directory | read-only |
| `/outputs` | this application's own output directory | read-write |

`[execution].command` runs in `/app`.

**Environment**

| Variable | Value |
|---|---|
| `MARIGOLD_API_BASE` | the API, `http://api:8000` |
| `MARIGOLD_APPLICATION_NAME` | the application name |
| `MARIGOLD_APPLICATION_ID` | the instance identity; equal to the name for a single instance |
| `LOG_LEVEL` | from the host, default `INFO` |
| `MARIGOLD_APPLICATION_DATABASE_URL` | the application's own database, with `database = true` |
| anything in `[environment]` | as declared; `LOG_LEVEL` too, in place of the host's |

**Network**: the `marigold-applications` network. The API is reachable;
the platform's Postgres, the worker and the cache container are not.

**Lifecycle**: `restart: "no"`. A script that exits stays exited, with
its exit code visible in `marigold application status`. A long-running
application -- a web service, an agent loop -- runs until stopped.

**Never available**: the host filesystem beyond the two mounts, the
Docker socket, the platform database.

How to submit work and read results is in [API](api.md).

## Running while you develop

Install the application once and populate its models, then run the
working directory. The instance mounts whichever copy you start, so
edits take effect on the next start.

```sh
marigold application create ./my-app -o /tmp
marigold application install /tmp/my-app-local.tar.gz
marigold cache populate my-app
marigold application start ./my-app
marigold application logs my-app
```

`application start` accepts an installed name, an application
directory, or an archive; the installed index is checked first. The
cache container reads `models.yaml` from the installed copy, so after
adding a model, reinstall and run `cache populate` again.

`create` and `./my-app` take the path of the application's folder.
`install`, `populate` and `logs` take its name, or for `install` an
archive.

## Testing

Test an application through its own HTTP API, with a stand-in for the
platform's. FastAPI's `TestClient` calls the application, and `httpx`'s
`MockTransport` answers in place of the platform, so the tests need no
platform, containers or models. The
[template](#start-from-the-template) has an example.

Keep the tests outside the application's folder, which keeps them out of
its archive.

## Packaging

```sh
marigold application create ./my-app -o dist/
```

This writes `dist/my-app-local.tar.gz` and prints the application's
digest. An application carries no version of its own: its version is
the tag of the registry that publishes it, and `--version v0.1.0`
names the archive after one. Anything built outside a registry is
`local`.

The same directory always produces the same bytes. Archives hold the
files the application's [manifest](manifests.md) lists, leaving out
version control, virtual environments, caches, build output and `.env`
files, and are written with ownership stripped and permissions reduced
to read and execute. `create` checks the archive's files against the
directory's manifest before it finishes.

`install` copies an archive to
`data/applications/_archives/<sha256>.tar.gz`, extracts it to
`data/applications/_src/<digest>/` and records it in
`data/applications/installed.json` under its name, with its version
(`--version`, default `local`) and its digest. `application verify
<name>` recomputes the digest from the installed files and reports any
change; `application diff <old> <new>` compares two applications, each
an installed name, a directory or an archive. `uninstall` removes
the index entry and the extracted tree; the archive stays, so a
reinstall is free, and the model cache is untouched.

## README

A README describes what the application does and what its directories
hold. Leave commands out: registry catalogue pages generate the install
commands for the version of Marigold that built them, so they stay
current.

## Not yet built

- Services supplied by the application: its own compose file, so an
  application with a web interface publishes its own port. See
  [Porting](porting.md#applications-with-a-web-interface).
- Aliases at start: `application start --alias name=value`, and `$name` in model fields.
- Runs: a runs API, run records, and a handler interface for applications that serve many requests.
- Interpreted applications: Prompt and PromptLoop kinds defined by role files.
- Instance expansion: several containers from one application, parameterised by a list or a seed (`MARIGOLD_INSTANCE_SEED`), up to `max_count`.
- `--attach`, so `application start` returns the application's exit code.
- Limits on archive size and member count at extraction.
