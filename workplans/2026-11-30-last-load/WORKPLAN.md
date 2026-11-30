# Workplan 2026-11-30-last-load: The last load in models inspect

## Goal

`marigold models inspect <model>` reports the model's last load however
many events have followed it.

## Context

- package/src/marigold/api/routes/catalogue.py: `model_detail` returns
  the catalogue entry with `settings`, `events` and `usage`; `events`
  is the model's RECENT_EVENTS (50) newest events, read with
  `table_backend.query(events_table, WorkerEvent, model_hash=...,
  limit=RECENT_EVENTS, reverse=True)`
- package/src/marigold/cli/commands.py: `_print_model` finds the last
  load by scanning `model["events"]` for MODEL_LOADED or
  MODEL_LOAD_FAILED, and prints "none in the N most recent events"
  when the scan finds none
- package/src/marigold/shared/db_models.py: `WorkerEvent` rows have
  `pk_pattern = "WORKER#{model_hash}"` and
  `sk_pattern = "EVENT#{timestamp}#{event_type}"`; the row's fields are
  in a JSONB column, `data`
- package/src/marigold/shared/schedule_models.py: `EventType`, with
  MODEL_LOADED and MODEL_LOAD_FAILED
- package/src/marigold/shared/usage.py: `model_usage_summary` queries
  its table with SQL over `data` on `app.state.connection`, the
  precedent for a query dynawrap does not offer
- package/src/marigold/api/main.py: `app.state.connection` and
  `app.state.events_table`
- docs/api.md: the fields of `GET /models/{model_type}/{model_name}`

## Findings

- a model serving many requests records several events per request,
  so its last load leaves the 50 most recent events and inspect
  reports none (0000)
- dynawrap queries by partition key and sort-key prefix; the sort key
  starts with the timestamp, so the event type cannot narrow the query
  (0000)

## Decisions

1. The detail route reads the last load with one SQL query on the
   events table: the model's partition key, `data->>'event_type'` one
   of the two load events, newest sort key first, one row.
2. The detail gains a field, `last_load`; `events` stays the 50 most
   recent.
3. No index or schema change: one model's partition is small enough to
   filter.

## Tasks

0000  Find a model's last load with a query of its own

## Dropped
