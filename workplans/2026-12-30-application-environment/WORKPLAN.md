# Workplan 2026-12-30-application-environment: application environment

## Goal

What an application writes under `[environment]` in marigold.toml
reaches its container, as docs/building.md says, and nothing else.

## Findings

- A variable under `[environment]` never reached the application's
  container. A compose file passes on the variables that it names, and
  the executor's names none of an application's.
- The variables went into the environment of `docker compose` on the
  host instead. `PATH = "<a folder of the application>"` made the CLI run
  that folder's `docker`, as the user, on `application start`.
  `DOCKER_HOST` and `API_IMAGE` went the same way.
- One use is intended: simple-rag sets `RAG_EMBEDDING_MODEL` for the
  Open WebUI service that it adds.
- Docker's `proxies` setting, in `~/.docker/config.json`, reaches the
  containers of applications.

## Decisions

1. The host's `[environment]` and an application's are kept apart. The
   host's is for the platform's containers, as before.
2. An application's variables are written into an overlay for its own
   container, made for one command. Values are not interpreted.
3. An application that adds `webui` may set the variables which that
   compose file names. No other variable of an application's enters the
   environment that docker runs with.
4. An application cannot set a name that starts with `MARIGOLD_`. No
   other name is refused: they act inside its own container, where a
   PATH, for example, is its own business.
5. The application's database is `MARIGOLD_APPLICATION_DATABASE_URL`, in
   place of `DATABASE_URL`, so that it is one of the platform's names.
   `MARIGOLD_DATABASE_URL` stays the platform's own database, for the
   API, the worker and the cache container. Applications that read the
   old name have to change with this release.
6. The host gives its internet proxy to Docker, and Marigold has no
   setting for it.

## Tasks

0000  Variables for the application's container

## Dropped
