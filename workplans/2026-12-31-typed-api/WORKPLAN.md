# Workplan 2026-12-31-typed-api: typed API

## Goal

One submission route, and declared request and response types for the API and its core functions.

## Findings

- The API published 19 submission routes, one for each model type.
- The model type cannot be determined from the body. {"input": "hello"}
  is valid for 9 of the 19 request types, and a union selects the first.
- Routes and core functions returned dicts, so the published API had no
  response schemas for them.

## Decisions

1. The model type in the path selects the request schema, from
   MODEL_TYPES. The published schema of the body lists all request types.
2. The body is validated before use, and its hash is unchanged. Stored
   outputs remain valid.
3. Errors are raised as ApiError, and converted in one place.
4. Dicts remain where fields are not known in advance: event payloads,
   model outputs, rows of evaluations, host settings.
5. Not changed: the worker, and the evaluation runner. The worker image
   does not need a rebuild.

Changes to responses:

- POST to a model type without requests returns 404. It returned 405.
- GET /outputs of an unknown job returns the error format of other
  routes.
- schema_version, a database field, is not in catalogue entries.
- usage of a model has all fields, null without requests, and the added
  fields first_at, last_at and inference_ms.

## Tasks

0000  One route for submissions
0001  Declared types for status, usage, catalogue and applications
0002  Declared types for evals and the CLI

## Dropped
