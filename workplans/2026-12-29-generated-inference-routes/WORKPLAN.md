# Workplan 2026-12-29-generated-inference-routes: generated inference routes

A new feature: a client learns from the catalogue where to send a
request for a model and what it takes, so a new model type needs no
change in applications.

## Goal

Every inference route comes from one table in core, and `GET /models`
names the route of each model.

## Context

From the backlog item:

- core maps each ModelType to its mode and path fragment, beside the
  request and response schemas and output fields; handlers register
  loader and class only
- the API generates its routes per entry
- serves the types declared without routes
- the ModelMode docstring and docs/api.md describe the result

## Findings

- `/eval/image-text` submitted jobs as `image-similarity`, a type with
  no handler, so `image-text-eval` models could not be reached. 0001.
- The handlers of `vid2txt`, `vid2vid` and `obs2act` were never imported
  by `load_all`. They import with the current libraries. 0001.
- The `http` handler makes the worker request any address it is given.
  The worker is on the platform's own network. 0000 leaves it without a
  route.
- The applications in marigold-examples find results through the
  `Location` header and none builds an `/output` path.

## Decisions

1. Submission paths stay as they are, so no application changes.
2. `/output/...` stays. The backlog item moved results beneath the
   submission routes; that would break any client that builds the path,
   and clients that follow `Location` would gain nothing.
3. The route is computed when the catalogue is read and is not stored,
   so an upgrade needs no `cache populate`.
4. HTTP requests to other hosts belong to an application, `fetch`, and
   the `http` model type is not served.

## Tasks

0000  One table of model types
0001  Inference routes from the table
0002  The catalogue names each model's route

## Dropped
