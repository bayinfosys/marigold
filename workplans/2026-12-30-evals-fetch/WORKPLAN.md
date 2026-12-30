# Workplan 2026-12-30-evals-fetch: evals fetch

## Goal

Marigold downloads no data for evals. A dataset's file comes from the
fetch application, or is put in place by hand.

## Findings

- Since evals-container, the download is one step inside the evals
  container. It was kept there until the fetch application existed.

## Decisions

1. The default `fetch` step asks `/apps/fetch/api/fetch`. The step still
   checks the sha256 of what arrives, and keeps the file.
2. A file that stops part way is asked for 3 times. Tries at an address
   that fails belong to the fetch application.
3. When fetch is not installed or not running, the message has the
   commands. It is asked for only when a file is missing, so it is not a
   requirement of any application that has evals.
4. data.toml and evaluate.py are unchanged.

## Tasks

0000  Evals ask the fetch application

## Dropped
