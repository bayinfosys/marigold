# Workplan 2026-12-31-status-usage: status usage

## Goal

Platform state and usage are read with marigold status and the routes under /status.

## Findings

- Every request has a usage record: time, tokens, memory, VRAM and GPU
  power. No command or route returned the records.
- marigold platform status printed the version and workers from the API
  beside the containers. /status/system returned the version, settings and
  hardware.

## Decisions

1. marigold status platform replaces marigold platform status.
2. /status/platform replaces /status/system. Its content is unchanged, so
   evaluation run keys are unchanged. The evals image must be rebuilt with
   the API image.
3. marigold status usage and /status/usage return totals for each model
   and application. marigold status usage export and /status/usage/export
   return one record per request, as CSV or JSON (marigold-usage/1).
4. Filters: model, application, since, until.
5. User ids and host names are not exported.
6. The export is read with a database cursor and streamed.
7. No aliases for the former names.

## Tasks

0000  Status command and usage export

## Dropped
