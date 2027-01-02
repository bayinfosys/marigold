# Workplan 2027-01-02-status-queues: status queues

## Goal

marigold status queues shows the waiting and running requests of each model, its throughput, and the time remaining.

## Findings

- No command or route reports the queues. The worker reads their depth to select a model.
- Each queue table stores the time of each message and whether it is claimed.
- The events table stores REQUEST_QUEUED, REQUEST_DEQUEUED, REQUEST_COMPLETE and REQUEST_ERROR for every request, indexed by model and time.

## Decisions

1. Route GET /status/queues, command marigold status queues, with the same fields.
2. Read-only. No new records and no changed types.
3. Counts cover a period, 300 s by default.
4. The remaining time uses the rate since the first request claimed in the period. It is null without a rate.
5. Requests are counted by model. The events do not store the application.

## Tasks

0000  Status of the queues

## Dropped
