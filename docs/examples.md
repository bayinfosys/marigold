---
title: Examples
description: "The Marigold examples registry: platform tests, benchmarks and small applications to start from."
nav_order: 8
---

# Examples

```sh
marigold registry add https://examples.marigold.run/
```

Catalogue: [examples.marigold.run](https://examples.marigold.run/).
Source: [bayinfosys/marigold-examples](https://github.com/bayinfosys/marigold-examples).

## Platform tests

| Application | Tests |
|---|---|
| `control-plane-test` | API, catalogue, job queue and database, with small models. Requires a GPU worker |

## Benchmarks

| Application | Measures |
|---|---|
| `benchmark-llm` | time, tokens, VRAM and power per response, for every instruct model |
| `benchmark-image-gen` | image generation across models and settings |
| `benchmark-vid-gen` | video generation |

```sh
marigold application install benchmark-llm
marigold cache populate benchmark-llm
marigold application start benchmark-llm
marigold application logs benchmark-llm
```

Completed requests are not repeated when a benchmark is run again.

## Small applications

| Application | Description |
|---|---|
| `chat` | chat interface with document retrieval |
| `hello-tools` | HTTP API with two operations, one offered as a tool. No models |
| `hello-database` | guest book in the application's own Postgres database. No models |
| `simple-rag` | models, documents and questions for testing retrieval in Open WebUI |

## Where to start

| Task | Application |
|---|---|
| Test a new host | `control-plane-test` |
| Compare GPUs | `benchmark-llm` |
| Write an application | `hello-tools`, or `hello-database` for one with a database |
| Larger applications | the [Showcase](showcase.md) |
