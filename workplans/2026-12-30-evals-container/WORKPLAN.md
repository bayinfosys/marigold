# Workplan 2026-12-30-evals-container: evals container

## Goal

An application's evals run in an image of their own, beside the
application, for an application in any language.

## Findings

- `marigold application evaluate` ran marigold.evals in the application's
  own image, so the image had to hold Python and httpx. An application in
  Go would have had to be built on it.
- The CLI read data.toml, chose the models, looked at the host's hardware
  and downloaded datasets. The platform does not download data.
- `GET /status/system` gives the hardware and libraries of the workers.
- Two evaluations with the same key at one time replaced and deleted each
  other's data. In a test with SciFact, 29 of the 31 rows answered after
  the second one started were wrong, and most had no error. One earlier
  SciFact table had 19 wrong scores from this.

## Decisions

1. The image is `marigold-evals`: the target `evals` on `base` in the
   Dockerfile, as `api` is. It has no PyTorch.
2. The CLI starts the container and does nothing before or after. It
   checks that the application is the installed one and is running, and
   passes on the application's digest.
3. The container sees marigold.toml, the models.yaml files and evals/,
   and what the user adds, all read-only. It writes to the results
   folder alone.
4. The application is reached over HTTP and in no other way.
5. The options of the container are those of the command.
6. The host's part of the key is `GET /status/system`. Without a worker
   there is none, and the evaluation is refused.
7. `fetch` is a step like the others. By default it downloads the url
   inside this container, until the `fetch` application provides that.
   A file placed by hand in the results folder is used as it is.
8. An evaluation holds the folder of the case it is running. A second one
   with the same key is refused.
9. `[evals].image` names another image, for an evaluate.py that needs a
   library.
10. marigold.core.aliases holds what the CLI and marigold.evals share.

## Tasks

0000  Evals in a container of their own

## Dropped
