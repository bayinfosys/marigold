# Breakdown

1. cli/databases.py: `external_url`, read from the shell.
2. cli/compose.py, cli/commands.py: use it; print the source at start.
3. cli/host_config.py, cli/config.py, scripts/config_doc.py: remove
   `[applications.<name>]`; reserve the variable.
4. docs/configuration.md, docs/building.md.
