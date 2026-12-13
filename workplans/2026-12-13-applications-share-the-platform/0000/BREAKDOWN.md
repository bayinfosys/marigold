# Breakdown

1. cli/commands.py `_start_platform`: drop `--remove-orphans` from
   the first compose call; set `COMPOSE_IGNORE_ORPHANS=true` in the
   environment of both calls; extend the docstring.
