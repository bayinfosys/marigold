# Workplan 2026-12-29-application-docs: application docs

## Goal

Someone new to Marigold builds and publishes an application from the
documentation, starting with the template repository.

## Findings

- docs/building.md installed `my-app-0.1.0.tar.gz`; `create` has written
  `my-app-local.tar.gz` since 0.8.2.
- docs/publishing.md showed a workflow on 0.8.1, which refuses the
  `endpoint` and `database` keys.
- A registry's addresses are written when it is built. One published
  before Enforce HTTPS was set shows `http://` until its next tag.
- Nothing said how to test an application, or that a repository can hold
  several.

## Decisions

1. The template comes first, and the reference follows it.

## Tasks

0000  Building starts from the template

## Dropped
