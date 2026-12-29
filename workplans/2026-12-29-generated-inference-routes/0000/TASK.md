# One table of model types

core/model_types.py holds each type's mode, task, description, schemas
and output fields. Handlers name their type and their loader.

Effects:

- `@model_spec` takes a model type and a loader
- a handler for a type with no entry in the table fails at import

Depends: none
Change: refactor
Audience: developers
