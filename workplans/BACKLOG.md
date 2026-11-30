# Backlog

Each `## ` heading is an item: a candidate workplan, named by its
heading as a slug. Under it, the first paragraph is the goal, `- `
lines are the tasks in view, and an optional trailer block, such as
`Depends: <item>`, ends it. The order of the items carries no meaning.

## Grasmere on a fresh install

From `pipx install bayis-marigold` on a host with no marigold state,
the Grasmere chat application installs from its published registry,
its models load, and it answers in Welsh through Open WebUI; the
getting-started commands are the ones that ran.

- run the getting-started commands for the grasmere-chat registry on a
  clean host, recording each failure
- the README quickstart and getting-started match the commands that ran
- grasmere-chat's README gives the registry install beside the
  from-a-clone steps
- release, once the run passes, so the registry commands reach PyPI

## Worker tables

The worker no longer creates tables at startup; the cache container
creates them.

- move the four table creations from the worker to the cache
  container's start

## Models assigned to workers

A host runs several workers, each loading only the models assigned to
it.

- decide where the assignment lives: models.yaml, the host config or
  the catalogue
- a worker claims only messages for its models

## Application, execution and run identifiers

Applications, executions and runs each carry an identifier of their
own, as pydantic types.

- define each term, and what produces each identifier, in a design note
- the types, and the requests and records that carry them

## Choice model type

A model type that takes a text and a list of candidate labels and
returns one label with a score, so a caller such as the workplan
router can ask marigold to choose.

- the request and response schemas
- a handler for a sequence-classification or cross-encoder model
