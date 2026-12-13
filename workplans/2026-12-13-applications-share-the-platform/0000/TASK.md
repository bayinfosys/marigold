# Platform start removes no service

The platform pass of `application start` and `platform start` adds
services and removes none, so starting one application leaves the
services another added.

Effects:

- `_start_platform` runs `up -d` without `--remove-orphans`
- with `chat` running, `application start evals` leaves
  `open-webui` running
- compose prints no orphan warning on start: the platform pass sets
  `COMPOSE_IGNORE_ORPHANS`
- the docstring of `_start_platform` says removal belongs to
  `application stop` and `platform stop`

Depends: none
Change: fix
Audience: users
