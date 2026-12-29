# One address per model, and outputs

Effects:

- `POST /models/{model_type}/{model_name}` submits; the body may leave
  out `model`
- `GET /models/{model_type}` lists the models of one type
- `GET` and `DELETE /outputs/{message_id}`, and
  `GET /outputs/{message_id}/{field}` for binary data
- `/gen`, `/embed`, `/eval`, `/output` and the `route` field are gone
- docs/api.md, docs/model-types.md, docs/architecture.md,
  docs/configuration.md and docs/porting.md describe it

Depends: 0000
Change: feat
Audience: users
Breaking: submissions go to /models/{type}/{name} and results are at /outputs/{message_id}; /gen, /embed, /eval and /output are gone
