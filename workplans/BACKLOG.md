# Backlog

Each `## ` heading is an item: a candidate workplan, named by its
heading as a slug. Under it, the first paragraph is the goal, `- `
lines are the tasks in view, and an optional trailer block, such as
`Depends: <item>`, ends it. The order of the items carries no meaning.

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
- a request may carry an instruction and a JSON schema; the response is
  checked against the schema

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

## Benchmarks

A benchmark is a versioned item set with checks. An application runs
it against a model deployment through a marigold decorator; the
platform stores each run with the host, provider and model details
from its own state, joins its usage rows, and forwards the run to a
collector when one is configured.

- the run schema in core, versioned: benchmark name and version,
  dataset digest, provider and provider version, model format,
  quantisation and offload, series (seed, index, size), and per item
  the hashes, measures, checks and error
- sha256 hashes over canonical bytes (text as UTF-8 NFC, JSON as RFC
  8785, binary as raw bytes, stored outputs hashed on write): item,
  output and row hashes, dataset and run digests
- `POST /benchmarks`, `GET /benchmarks`, `GET /benchmarks/{id}`, its
  `items` and `forwarding`; a storage table; `marigold benchmarks list`
  and `show`
- `marigold.benchmarks.measure`: a decorator whose return annotation
  (Text, Json, Binary, Reference) is the contract; its correlation id
  header is stored with the request's usage row, which supplies power,
  VRAM and server timings
- forwarding stub: `MARIGOLD_BENCHMARKS_FORWARD_URL` unset, empty or
  `None` forwards nothing; set, each stored run is forwarded with the
  account's API key
- grasmere-chat's evals submit runs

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

## Provider plugins

Third-party providers install as packages, with no change to marigold.

- an entry-point group `marigold.providers`; a provider supplies cache
  build and inspect, a loader, and handlers for the model types it
  serves
- `provider` in models.yaml becomes a name resolved through the group;
  the built-in providers register through the same group
- the worker has no egress, so plugins go into a derived worker image
  built from a host config list (`[providers] packages`)
- `marigold platform status` lists the providers found

## Slim API

api.marigold.run serves marigold's central, compute-free resources from
AWS, using the torch-free modules of the package.

- accounts on marigold.run (email) issuing API keys for submission
- the benchmarks collector: validation, received, accepted and rejected
  states, an export for the site build
- indexes: applications (registry protocol 1), models, container images
- built with fastapi-aws: API Gateway integrations writing to DynamoDB
  directly where a Lambda adds nothing

Depends: benchmarks

## Stub models

A `stub` provider serves models that are Python handlers returning
fixed outputs, so the platform runs end to end with no GPU and no
downloads: in CI, and while developing an application.

- `ModelProvider.STUB`; the cache writes the entry's settings and
  downloads nothing
- the worker loads a stub handler per model type: input mapped to
  output by `settings.responses`, `settings.default` otherwise
- `load_seconds` and `tokens_per_second` settings sleep to mimic a load
  and generation, and `usage` is filled as a real model fills it
- failure settings: fail on load, fail on the nth request
- an end-to-end test in CI: install, populate, start, request, stop,
  with two applications sharing the platform

## Model placeholders

An application takes its models as parameters, called aliases, and the
host can give each one at start.

- `[aliases]` in marigold.toml exists, for `application evaluate`: each
  alias with its initial value, a model or a model type
- `application start --alias name=value`, by the same rules
- the container is given the models that were chosen, and `$name` in the
  model field of a prompt is replaced
- packaging fails when a `$name` is not an alias
- `application evaluate` starts the application with each combination,
  for one whose API takes no model
- acceptance: one application runs on two models with no file changed

## Prompt applications

An application made of prompt files runs with no code of its own.

- `kind = "Prompt"` or `"PromptLoop"`, and a `roles/` folder
- one prompt runtime image, run as a separate container per application
- the runtime serves `run`, which returns an id, and `status`
- a role may name an instruct or a choice model; written feedback from
  a loop's check is optional
- input and output schemas derived from the files, published as OpenAPI
- packaging checks files, placeholders, template names and schemas
- acceptance: an agent calls a prompt application through `/mcp`

Depends: host-mcp-server, model-placeholders, choice-model-type

## Install prepares an application

`application install` leaves an application ready to start.

- after unpacking, it downloads the application's models and lists the
  application in the catalogue, starting Postgres when needed
- `--no-models` unpacks only, for a host with no Docker or network
- `cache populate` stays, as that command
- acceptance: `registry add`, `application install`, `application start`
  bring up a chat application on a clean host
