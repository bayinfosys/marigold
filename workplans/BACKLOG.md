# Backlog

Each `## ` heading is an item: a candidate workplan, named by its
heading as a slug. Under it, the first paragraph is the goal, `- `
lines are the tasks in view, and an optional trailer block, such as
`Depends: <item>`, ends it. The order of the items carries no meaning.

## Grasmere on a fresh install

From `pipx install bayis-marigold` on a host with no marigold state,
the Grasmere chat application installs from its published registry,
its models load, and it answers in Welsh through Open WebUI; the
getting-started commands are the ones that ran.

- run the getting-started commands for the grasmere-chat registry on a
  clean host, recording each failure
- the README quickstart and getting-started match the commands that ran
- grasmere-chat's README gives the registry install beside the
  from-a-clone steps
- release, once the run passes, so the registry commands reach PyPI

## Worker tables

The worker no longer creates tables at startup; the cache container
creates them.

- move the four table creations from the worker to the cache
  container's start

## Models assigned to workers

A host runs several workers, each loading only the models assigned to
it.

- decide where the assignment lives: models.yaml, the host config or
  the catalogue
- a worker claims only messages for its models

## Application, execution and run identifiers

Applications, executions and runs each carry an identifier of their
own, as pydantic types.

- define each term, and what produces each identifier, in a design note
- the types, and the requests and records that carry them
- a request id in a response is the hash alone, with no `API#` prefix

## Choice model type

A model type that takes a text and a list of candidate labels and
returns one label with a score, so a caller such as the workplan
router can ask marigold to choose.

- the request and response schemas
- a handler for a sequence-classification or cross-encoder model

## Applications share the platform

Starting one application leaves the others running. Services an
application adds to the platform, such as `webui`, belong to that
application and stop with it.

- the platform pass of `application start` runs without
  `--remove-orphans`, so starting `evals` keeps the `open-webui`
  container that `chat` added
- services from an application's `compose_files` stop with
  `application stop`: they run in the application's compose project,
  or the platform records which application added them
- `platform stop` removes every service, as now

## Status resource

`GET /status` and read-only resources beneath it report the
platform's state: the host's hardware, the workers and the models
they hold. Records written by applications take the host and model
details from here.

- `GET /status`: marigold version, image tag, start time, database
  reachable; the api container's healthcheck calls it
- `GET /status/system`: GPUs (name, memory, driver), CUDA version,
  CPU, memory and compose files, collected by the worker, which sees
  the devices
- `GET /status/workers`: each worker's devices, the model it holds,
  that model's load settings, the dtype as loaded and the device map;
  a 4-bit load reports 4-bit
- `marigold platform status` prints `GET /status` beside the
  containers
- docs/api.md describes the resource

## Request timings

Each request records timestamped events from submission to
completion. Queue time, load time, generation time and time to first
output are derived from the events.

- the events: submitted, claimed by a worker, load started and
  finished when this request caused the load, generation started,
  first output, finished
- the native response carries the events in `usage`; the
  `/v1/chat/completions` response carries them in an extension field
- `load_time_ms` is the load this request caused, and zero for a
  model already loaded
- CPU energy through RAPL, beside the NVML GPU figures

## Evaluation records

A marigold host produces evaluation records in one published schema,
keeps them, and can submit them to a collector: the one at
marigold.run or a private one. Records compare models and hardware.

- the record schema, versioned: the evaluator's name and version, the
  platform, the host (from `GET /status/system`), the model and its
  load settings, the sampling, and per item the events, measures and
  checks
- a collector application that validates records against the schema,
  stores them and answers queries; marigold.run runs one, and anyone
  can run their own
- a standard-library application that runs a fixed set of requests per
  model type against every model in the catalogue
- grasmere-chat's evals write records in the schema
- submission: the command or option, the collector address in the
  host config, and the fields a submitted record leaves out
  (hostnames, user ids)

Depends: status-resource, request-timings

## Model load failures

A model that fails to load reports the cause and the retry.

- "did not fit" names the largest piece and the device it did not fit
  on, and suggests `load_in_4bit`
- a failed state survives a platform restart; either `platform start`
  clears it, or the error names `cache populate <app>` as the retry

## GPU hosts

A host with GPUs runs its models on them.

- `platform start` warns when the host has GPUs and `compose_files`
  has no `gpu`
- account for the GPU memory occupied with no model loaded

## Registry addresses

A registry address is checked when it is added.

- `registry add` fetches the index and fails when the address does not
  answer
- install errors name the registry and its address

## Quieter logs

The platform logs what an operator acts on.

- `platform stop` without compose's warning
- `cache populate` logs each Hugging Face request at DEBUG
- the ffmpeg and `tokenizer_kwargs` warnings in the cache image

## Application development cycle

An application is developed from its folder, as `pip install -e .`
develops a package: the folder's files are the ones that run, its
`models.yaml` included.

- `cache populate <folder>` reads `models.yaml` from the folder, and
  docs/building.md "Running while you develop" drops the reinstall step
- an application declares that it has nothing to run, as `chat` has
  only services, and starts no executor
- `application start --wait`, which returns once the platform is
  healthy
- `application start --attach`, which follows the logs and exits with
  the application's exit code
- `config show --json` and `platform reset`
