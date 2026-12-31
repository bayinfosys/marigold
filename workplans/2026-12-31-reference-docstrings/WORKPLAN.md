# Workplan 2026-12-31-reference-docstrings: reference docstrings

## Goal

Docstrings, comments and help text follow the style of a reference
manual.

## Findings

- Docstrings contained rationale, history and narrative. evals/ was
  converted in the evals-api workplan.
- Some statements were incorrect. backend/messaging/postgres.py
  described a PostgresNotificationBackend that does not exist. The
  loaders of img2vid and vid2vid were described as text-to-video.
  core/registry.py described the wrong order for unload().
  models/standard_loader.py stated that txt2audio has no handler.
- The environment list of api/main.py omitted
  MARIGOLD_APPLICATIONS_ROOT.

## Decisions

1. Text only. The syntax tree of each file, without docstrings and help
   strings, is identical before and after.
2. Summary line first: a noun phrase or an imperative. Arguments, return
   value, errors and side effects follow where they are not evident.
3. Rationale is retained where its removal could cause a defect, for
   example the separation of host and application variables.

## Tasks

0000  Reference style for the CLI
0001  Reference style for the API
0002  Reference style for core
0003  Reference style for models and tools

## Dropped
