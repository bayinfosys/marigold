# Workplan 2026-12-31-evals-status-export: evals status and export

## Goal

See how far an evaluation has come and what went wrong in it, and take
its rows elsewhere for analysis.

## Findings

- Rows are stored as they are answered. Nothing said how many there would
  be, or that a run was still preparing. The first run with real models
  spent its time there, with no sign of it outside its own terminal.
- A problem that ends an evaluation was printed and not kept.
- `GET /status/workers` and `GET /models` say which model each worker
  holds and which failed to load.

## Decisions

1. `application evals status` is about the work: rows answered, rows
   failed, errors, and the state of the workers and models. It says
   nothing of quality.
2. `application evals export` gives every stored row, as CSV or, with
   `--json`, as one document. Analysis happens downstream of it.
3. The CLI reads the results folder on the host. Both commands work with
   the platform stopped, and neither can start an evaluation.
4. The runner keeps state.json for an unfinished run: its case, step,
   number of rows, and the problem that ended it. A lock on the folder
   says whether the run is alive, so a killed one shows as stopped.
5. In the CSV, aliases, inputs and scores have the prefix of their JSON
   field, since an alias and an input may share a name.
6. Sending results to an address is a later option of export, `--url`,
   for the JSON document. It is in the backlog.

## Tasks

0000  Evals status and export

## Dropped
