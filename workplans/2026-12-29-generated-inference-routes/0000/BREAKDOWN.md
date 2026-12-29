# Breakdown

1. core/model_types.py: `ModelTypeSpec` and `MODEL_TYPES`; `OutputField`
   moves here.
2. core/registry.py: `model_spec` reads the table.
3. models/*.py: the shorter decorator, unused imports removed.
