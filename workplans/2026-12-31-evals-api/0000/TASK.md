# Export document fields

The JSON export has a versioned structure without null fields.

Effects:

- `schema`, `exported_at`, `started_at` and `finished_at` are added
- null fields of a run are omitted. Rows keep a fixed set of fields
- `application` in a run is `application_digest`
- `operation` and `output` in a run are `request.operation` and
  `request.output_path`
- `models` includes the model type

Change: feat
Audience: users
