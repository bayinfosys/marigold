# Workplan 2026-12-14-shared-to-core: shared to core

A packaging refactoring: the layer-0 package takes the name the
declared layering gives it.

## Goal

Rename the marigold.shared package to marigold.core, with no change in
behaviour.

## Context

- package/src/marigold/shared/: enums, the model_spec registry, schemas,
  the catalogue, the queue and notification interfaces, the database,
  outputs, usage, settings and storage
- 215 import lines in 54 Python files name marigold.shared; no relative
  or bare imports of it
- four module docstrings name their own file as shared/<file>:
  core/db_models.py, core/schedule_models.py, core/model_cache.py,
  core/database.py
- package/src/marigold/__init__.py lists the subpackages
- README.md holds the package tree; docs/model-types.md links
  shared/enums.py and names marigold.shared.registry;
  backend/messaging/README.md names shared/messaging.py
- pyproject.toml finds packages with include = ["marigold*"], so the
  new name needs no packaging change

## Findings

- The 2026-11-20 layering declares core, adapters (backend), services
  as peers (api, models) and entry points (cli, tools). The five file
  moves from 2026-11-23 are in, and the import check reports no
  violations; the layer-0 package still carries the name shared.
  0000, 0001

## Decisions

1. The new name is marigold.core.
2. Workplan history under workplans/ keeps the names it was written
   with.
3. tools/model_cache_shared.py keeps its name: there "shared" means
   code common to the cache providers.

## Tasks

0000  Rename marigold.shared to marigold.core
0001  Name marigold.core in the documentation

## Dropped
