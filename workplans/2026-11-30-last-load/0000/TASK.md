# Find a model's last load with a query of its own

The model detail route reads the model's latest MODEL_LOADED or
MODEL_LOAD_FAILED event with a query of its own and returns it as
`last_load`; `marigold models inspect <model>` prints that field in
place of searching the recent events.

Effects:

- `GET /models/{model_type}/{model_name}` returns `last_load`: the
  latest load event, with `timestamp`, `event_type`, `message_id` and
  `payload`, or null when the model has none
- `marigold models inspect <model>` shows the last load however many
  events have followed it, and "none recorded" when there is none
- docs/api.md describes `last_load`

Depends: none
Change: fix
Audience: users
