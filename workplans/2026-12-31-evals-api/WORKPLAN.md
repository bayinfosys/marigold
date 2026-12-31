# Workplan 2026-12-31-evals-api: evals API

## Goal

Evaluation results are available from the API, with the fields of the
CLI commands.

## Findings

- The API had no evals resource. The relation of CLI and API was not
  documented.
- The JSON export had null fields for unset configuration. `output`
  named a path in a run and a response in a row. `application` named the
  application in the document and its digest in a run.
- The application lookup restricts `<name>` to installed applications,
  which prevents path traversal.

## Decisions

1. Read operations are available in the CLI and the API. Host operations,
   evaluation included, are CLI commands: the API has no Docker socket.
2. CLI and API use `marigold.evals.results`. The CLI reads files and works
   while the platform is stopped.
3. `format` defaults to `csv`, as in the CLI.
4. The export carries no user identity. The receiver of an upload
   derives the submitter from the API key.
5. `schema` identifies the document version.

## Tasks

0000  Export document fields
0001  Evaluation results in the API
0002  Suggested commands in evals status
0003  Reference style for evals text

## Dropped
