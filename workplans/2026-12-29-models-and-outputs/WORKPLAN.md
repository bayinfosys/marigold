# Workplan 2026-12-29-models-and-outputs: models and outputs

A new feature: a model has one address, for reading about it and for
sending it work, and results have a root of their own.

## Goal

`POST /models/{model_type}/{model_name}` submits, `/outputs/{message_id}`
holds what came of it, and no other inference route exists beside `/v1`.

## Context

- `/gen`, `/embed` and `/eval` grouped model types by a mode that only
  the paths used, with a path fragment per type written by hand.
- `/output/{mode}/{task}/{message_id}` ignored its mode and task.
- There are no outside users, so paths may change without aliases.

## Findings

- The content hash held the model's name and not its type. Several types
  take one image as their whole body, so a model listed under two types
  could be given the other type's stored output. 0000.
- The hash cannot see a change of weights or settings under one name.
  models.yaml has no revision to include. docs/api.md says so. 0001.

## Decisions

1. This replaces the decision of 2026-12-14 to keep three fixed roots
   and to leave the model's name out of the path.
2. Model types come from `ModelType`; the mode and the path fragment go.
3. A model's name holds slashes, so it ends the path, and outputs cannot
   sit beneath it. `/outputs` names what is there: data.
4. The submission that is hashed, queued and stored always holds the
   model's name. The path supplies it; a body that names another model
   is refused.
5. One submission route per type, so the published schema shows the body
   each takes.
6. `marigold_version` is optional and only warns. A refusal would stop
   development builds, whose version is lower than the one they become.

## Tasks

0000  The content hash includes the model type
0001  One address per model, and outputs
0002  An application may state its marigold version

## Dropped
