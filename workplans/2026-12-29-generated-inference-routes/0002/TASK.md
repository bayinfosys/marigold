# The catalogue names each model's route

Effects:

- every model in `GET /models` has `route`, null for a type with none
- `GET /models/{model_type}/{model_name}` adds `request`, the JSON
  Schema of the body that route takes
- docs/api.md describes both

Depends: 0001
Change: feat
Audience: users
