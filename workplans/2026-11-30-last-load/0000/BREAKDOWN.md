# Breakdown

1. api/routes/catalogue.py: a function `last_load(conn, table,
   model_hash)` that runs one query on the events table: rows whose pk
   is `WorkerEvent.format_key(WorkerEvent.pk_pattern,
   model_hash=model_hash)` and whose `data->>'event_type'` is
   MODEL_LOADED or MODEL_LOAD_FAILED, ordered by sk descending, limit 1.
   It returns the event's timestamp, event_type, message_id and
   payload, or None.
2. `model_detail`: `content["last_load"]` from `last_load`, with
   `request.app.state.connection` and `request.app.state.events_table`.
3. cli/commands.py, `_print_model`: read `model["last_load"]` in place
   of scanning `model["events"]`; print it as now, and "none recorded"
   when it is None.
4. docs/api.md: a `last_load` bullet beside `events`.
