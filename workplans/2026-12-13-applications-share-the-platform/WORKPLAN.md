# Workplan 2026-12-13-applications-share-the-platform: applications share the platform

Fixes: starting one application leaves another application's services
running, and stopping an application removes the services it added.

## Goal

Starting one application leaves the others running. Services an
application adds to the platform, such as `webui`, belong to that
application and stop with it.

## Context

- `_start_platform` (cli/commands.py) brings the platform up with
  `up -d --remove-orphans`, using the host's `compose_files` plus those
  of the application being started
- an application's `[application] compose_files` add platform
  services: `chat` adds `webui`, which defines `open-webui`; they run
  in the platform project `marigold`
- `application stop` runs `down` on the application's own project,
  `marigold-<name>`; `platform stop` runs `down` on every application
  project, then on `marigold`
- compose file names map to packaged files in `COMPOSE_FILES`
  (cli/compose.py); PyYAML is a dependency

## Findings

- Starting `evals` while `chat` ran removed `open-webui`: the second
  start's file list has no `webui`, so `--remove-orphans` treats it as
  an orphan. 0000.
- `application stop chat` leaves `open-webui` running, because it
  belongs to the platform project. 0001.

## Decisions

1. The platform pass of `application start` adds services and removes
   none. Removal happens in `application stop` and `platform stop`.
2. An application's added services are those defined by its
   `compose_files` and by none of the host's `compose_files`. An
   overlay such as `gpu` adds no service, since it only changes
   `worker`.
3. `application stop` keeps an added service while another installed
   application that exists as a compose project adds it too.

## Tasks

0000  Platform start removes no service
0001  Application stop removes the services it added

## Dropped
