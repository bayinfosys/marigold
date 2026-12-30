# Workplan 2026-12-30-status-resource: status resource

## Goal

The platform says what it is running on, so that an evaluation in a
container can record the host its results came from.

## Findings

- A worker writes a WorkerEnvironment at each start: GPUs, memory,
  driver, CUDA and library versions. Nothing served it.
- A worker's id is its container's id unless MARIGOLD_WORKER_ID is set,
  so records of workers that are gone cannot be told from running ones.

## Decisions

1. A worker reports once a minute, and when it takes up or puts down a
   model. Rows are appended, as decided on 2026-12-16, and hold only the
   ids, the time and the model.
2. A worker counts as running for three minutes after its last report.
3. `GET /status/system` leaves out what names a worker or a start of it.
   The same machine gives the same answer after a restart.
4. The machine's CPU and memory join the worker's record.
5. Compose files are not reported, as decided on 2026-12-16.
6. The api's healthcheck stays in the backlog. An interval short enough
   to keep `platform start` quick fills the log with requests.

## Tasks

0000  Report what the platform is running on

## Dropped
