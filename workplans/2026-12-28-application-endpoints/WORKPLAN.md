# Workplan 2026-12-28-application-endpoints: application endpoints

A new feature: an application's own HTTP API is reached through the
platform's, so applications can serve programs, agents and each other.

## Goal

An application declares the port it listens on, and programs reach it through the platform API.

## Context

From the backlog item:

- `[application.endpoint]` with `port`, `web`, `openapi` and `tools`
- the API forwards `/apps/<name>/api/...` to the running instance,
  with the prefix removed and sent as `X-Forwarded-Prefix`
- clear errors for an unknown application, one with no endpoint, and
  one that is stopped
- `GET /apps` lists applications: description, version, status, tools
- acceptance: two applications listening on the same container port
  both answer through the API at once

It comes first of the application features: host-mcp-server reads the
tools listed here and calls them through the forwarder.

## Findings

- `marigold.toml` has no key for a port, and unknown keys are errors.
  0000.
- The API cannot tell what the host runs. It mounts neither the
  applications directory nor the Docker socket, and an application
  started from a folder is absent from the installed index. 0001.
- Every application's compose service is called `executor`, so on the
  shared network that name belongs to all of them at once. 0001.
- The executor image holds `httpx` only, so an application that serves
  HTTP needs an image of its own. 0003.

## Decisions

1. The platform keeps no record of applications starting and stopping.
   The CLI runs them through Docker, and they reach the platform only
   through the API. 0004.
2. What the platform knows is what is installed. The cache container
   writes it to a catalogue, as it does for models, and is the only
   component that does. The CLI and applications write nothing to the
   database. 0004 replaces the record 0001 kept.
3. The status is checked when asked for, from Docker's name resolution
   and the port. A stored status would be wrong after a crash.
4. Each instance has a network name of its own, `app-<name>`.
5. The application's API sits under `/apps/<name>/api`, leaving the
   rest of `/apps/<name>` to the platform.
6. Forwarding is for quick answers, and gives up after 30 seconds of
   silence. Long work goes through the queue and is polled for, as model
   jobs are. A queue for work done by the application itself is
   application-runs, a later workplan.
7. Applications that serve HTTP get an image of their own,
   `marigold-executor-python-api`. The plain Python image stays as it is.
8. `web` is left out. Nothing reads it until application-proxy, which
   adds it.

## Tasks

0000  Endpoint section in the application manifest
0001  GET /apps lists applications
0002  Forward /apps/<name>/api to the instance
0003  hello-tools example and documentation
0004  Applications come from the catalogue

## Dropped
