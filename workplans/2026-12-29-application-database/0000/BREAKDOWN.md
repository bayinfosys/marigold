# Breakdown

1. docker-compose.databases.yaml: the server.
2. docker-compose.database-setup.yaml: the one-shot container, and the
   executor's wait for it. docker-compose.executor-database.yaml: pass
   `DATABASE_URL`.
3. cli/databases.py: the key and the passwords made from it.
4. cli/application_config.py: `database`, which needs `name`.
5. cli/compose.py: add the compose files for an application that asks.
   cli/commands.py: hand over the passwords at start.
6. cli/host_config.py: `[resources.databases]`. cli/paths.py:
   `data/databases`.
7. Docs; run scripts/config_doc.py.
