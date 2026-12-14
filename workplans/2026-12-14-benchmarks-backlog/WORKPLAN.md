# Workplan 2026-12-14-benchmarks-backlog: benchmarks backlog

Backlog items: the benchmarks design of 2026-12-14 and the platform
items found with it, recorded in BACKLOG.md.

## Goal

BACKLOG.md holds Benchmarks in place of Evaluation records, and four
new items: Generated inference routes, Provider plugins, Slim API and
Stub models.

## Context

- workplans/BACKLOG.md: Evaluation records, with a collector
  application at marigold.run; Status resource and Request timings,
  which it depends on
- the project doc design-evaluation-submission-slim-api-2026-12-14:
  benchmarks as runs of a versioned item set, platform-supplied host
  and model details, a decorator whose return annotation is the
  contract, row-level hashes, forwarding by environment variable,
  accounts on marigold.run
- api/routes/*.py: routes written by hand; six handlers declare routes
  the API does not serve
- the Grasmere handover of 2026-12-14: the Stub models item text

## Findings

1. Evaluation records names a collector application and an `eval`
   word the API already uses for model types (0000).
2. asr, http, img2vid, obs2act, vid2txt and vid2vid declare routes the
   API does not serve (0001).
3. Providers are a closed enum; third parties ask to add their own
   (0001).
4. The collector, accounts and indexes need a compute-free deployment
   (0001).
5. The platform cannot run end to end without a GPU and downloads
   (0001).

## Decisions

1. The resource is `/benchmarks`; a run's rows are items.
2. Forwarding is automatic when `MARIGOLD_BENCHMARKS_FORWARD_URL` is
   set; unset, empty or `None` forwards nothing.
3. Submission identity is an account on marigold.run with an API key.
4. The slim API is deferred; it is recorded as an item only.

## Tasks

0000  Benchmarks in place of Evaluation records
0001  Four platform items in BACKLOG.md

## Dropped
