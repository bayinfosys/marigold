---
title: Applications
description: What a Marigold application is, and how applications are built, published, found and installed.
nav_order: 2
---

# Applications

An application is a directory, or an archive of one, containing:

- `marigold.toml`: identity and execution settings
- `models.yaml`, one or more: required models
- code, data and a `README.md`

Applications contain no model weights. Models are downloaded into a
cache shared by all applications on the host.

## Three layers

| Layer | Description | Number |
|---|---|---|
| Platform | model cache, catalogue, worker and API | one per host |
| Application | archive installed into the cache by name | any |
| Instance | application code running in its own container | one per application |

Instances access the platform through the API only. All instances share
one cache and one worker queue.

## Typical applications

- agent loops around an instruct model
- document pipelines: extraction, embedding, classification, summaries
- services for other applications and language models, such as search
- benchmarks of time, tokens and power
- platform conformance tests

See [Model types](model-types.md) for supported models.

## What is stable

| Interface | Reference | Compatibility |
|---|---|---|
| `marigold.toml`, `models.yaml` | [Building](building.md) | new keys are additions |
| Instance mounts, environment, network | [Building](building.md#what-an-instance-can-rely-on) | stable |
| API routes | [API](api.md) | new model types are additions |
| Registry index, `protocol: 1` | [Publishing](publishing.md#the-index) | breaking changes increment `protocol` |
| Manifests and digests | [Manifests](manifests.md) | stable |

## From source to running

| Step | Command | Page |
|---|---|---|
| Create | the [template](https://github.com/bayinfosys/marigold-application-template) repository | [Building](building.md#start-from-the-template) |
| Package | `marigold application create` | [Building](building.md) |
| Publish | `marigold registry build` | [Publishing](publishing.md) |
| Find | registry catalogue pages | [Finding](finding.md) |
| Install | `marigold application install <name>` | [Installing](installing.md) |
| Download models | `marigold cache populate <name>` | [Installing](installing.md) |
| Run | `marigold application start <name>` | [Installing](installing.md) |
| Evaluate | `marigold application evaluate <name>` | [Evals](evals.md) |
