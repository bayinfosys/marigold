# Workplan 2027-01-01-worker-database: worker database

## Goal

The worker survives a restart of the database, with its model loaded.

## Findings

- The worker held three psycopg2 connections: scheduler and heartbeat, status reports, usage records. None was replaced after a loss.
- After a restart of the database the model was unloaded and the worker exited with status 1. Docker restarts it at most 3 times.
- A message was deleted after processing, also when its result was not stored.

## Decisions

1. The worker uses Database of the workplan api-database, which must be applied first.
2. Database has the option wait. Without an open connection, cursor() tries again every wait seconds.
3. A statement is not repeated after a lost connection. A request whose result was not stored stays in the queue, and is delivered again after the visibility timeout. It has two usage records when the first was stored.
4. Status reports do not wait. A failed report is logged, as before.
5. The body of the scheduling loop moves to ModelScheduler._sweep(), without other changes.

## Tasks

0000  Reconnect the worker to the database

## Dropped
