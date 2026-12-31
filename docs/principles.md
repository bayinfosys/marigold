---
title: Principles
description: Design principles of Marigold and their consequences.
nav_order: 15
---

# Principles

Design principles of Marigold, and the consequence of each.

## 1. The fat protocol

Marigold applies the Fat Protocol Thesis to neural networks. Model
weights are the protocol layer. A typed operation -- a capability, a
model and an input -- produces an immutable result, which is a sample
from the model's distribution. Applications are thin clients: they
declare models and use results.

Implication: an application consists of code and a list of models.
Weights are stored in the shared cache. Applications must tolerate
non-deterministic results.

## 2. All computation is model inference

Classification, quality checks, scoring and branch conditions are model
outputs. Application code handles data flow: routing, mapping,
persistence, retrieval and external calls. It contains no keyword lists,
regular-expression routing or fixed rule sets for decisions.

Similarity search is retrieval. A branch on a similarity score is a
decision, and requires a model step with an eval.

Implication: every decision can be inspected, reproduced, and improved
by replacing its model.

## 3. A capability is separate from its implementation

`model_type` names a capability, such as `img2txt`. `model_name` and
`provider` name an implementation. Implementations of one capability are
interchangeable for the caller.

`provider` determines how an implementation is obtained and run:
`huggingface` for downloaded weights, `tools` for typed code without
weights. It also determines whether results can be cached.

Implication: access to live data requires a new capability or
implementation. The composing layer has no special cases.

## 4. A boundary enforces structure and leaves meaning to the caller

The platform validates the structure of each input. The caller is
responsible for its suitability.

Implication: request schemas are strict and validated by the API.
Suitability is measured by evals.

## 5. The eval is the task specification

A labelled dataset defines correct behaviour. It is required to verify
outputs, select models and measure performance. A labelled example is an
input, an output, and a correction or confirmation.

Implication: production use generates evals. Each corrected output
extends the specification.

## 6. Layers are separate and isolated

The platform, the application and the instance have separate lifecycles.
Each component owns the data it writes. Two components have external
access: the cache container for downloads, and the API for requests.
Networks, mounts and database access follow the same boundaries, and
limit the effect of a failure.

Implication: application code does not run on the host, mount the Docker
socket, or access the platform's database. Each layer scales
independently.

## 7. An application declares requirements, not execution

An application states its models and its command. The host determines the
hardware and the worker. The catalogue records the contents of the cache,
independent of applications.

Implication: `models.yaml` contains no execution details. The platform
can change model execution without changes to applications.

## 8. Model history drives improvement

Each request records time, tokens and memory with its model, user and
application.

Implication: decisions to replace, reconfigure or retire a model are
based on recorded behaviour.

## 9. Standard tools, few new concepts

Marigold uses git tags for versions, sha256 for identity, TOML for
configuration, Compose for containers, and static files over HTTP for
registries. Computed values can be reproduced with standard command-line
tools.

Implication: a new concept requires the absence of an existing one.

## 10. Reads are available in the CLI and the API

Each read operation on platform data has a CLI command and an API route,
with the same names, fields and values, and one implementation.

Exceptions:

- Host operations are CLI commands only: start, stop, install, evaluate,
  cache and configuration.
- Inference requests are API routes only.

Implication: a new read command includes its route. The API has no
Docker socket, and mounts host directories read-only.
