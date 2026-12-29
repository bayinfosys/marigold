# Breakdown

1. cli/host_config.py: `ApplicationSettings`, and `applications` by name.
2. cli/compose.py: `host_database_url` and `needs_database_server`.
   cli/commands.py: pass the address.
3. scripts/config_doc.py: a table for a section keyed by name.
4. docs/configuration.md, docs/building.md.
