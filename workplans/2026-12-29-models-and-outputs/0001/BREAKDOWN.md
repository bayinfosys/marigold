# Breakdown

1. api/routes/inference.py: the routes; `_submit.py` moves in.
2. api/routes/outputs.py, from output.py.
3. api/routes/catalogue.py: the list of one type.
4. core/model_types.py, core/enums.py: mode and task go.
5. core/schemas.py: `model` may be left out of a body.
6. The documentation.
