# Workplan 2026-12-31-reference-docs: reference docs

## Goal

The pages in docs/ and README.md follow the style of a reference manual.

## Findings

Statements that did not match the code:

- `idle_timeout`: 0 was documented as "never unloads". The worker
  unloads the model immediately.
- `marigold application search` does not exist.
- `[application].requires` was documented as installed with the
  application in two pages. It is recorded only.
- `platform-model-test`, `tool-call-conformance` and `scraper` are not in
  the examples registry. Getting started used the first.
- The model type `img23d`, used by two showcase applications, has no
  handler.
- README.md linked to docs/ARCHITECTURE.md and docs/PRINCIPLES.md. The
  file names are lower case.
- architecture.md referred to TODO.md, which does not exist, and named
  the core layer `shared`. The API also creates tables at start.
- publishing.md pinned marigold 0.9.0 in the workflow example.

## Decisions

1. Reference text states facts, limits and defaults. Reasons are in
   principles.md.
2. Tables for keys, routes, codes and fields. Lists for steps and
   limits.
3. Headings that are linked from other pages or from marigold.run keep
   their anchors.
4. Getting started uses `control-plane-test`, which requires an NVIDIA
   GPU.
5. Unimplemented items are listed under "Not yet built" and "Known gaps"
   only, or marked where they occur.

## Tasks

0000  Reference style for the configuration page
0001  Reference style for the reference and design pages
0002  Reference style for the guides

## Dropped
