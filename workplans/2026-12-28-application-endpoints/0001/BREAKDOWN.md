# Breakdown

1. core/db_models.py: `StartedApplication`. core/instances.py:
   `instance_host`.
2. tools/applications_cli.py: add, remove and clear rows, run inside the
   API container.
3. tools/cache_cli.py and api/main.py: create the table, as they create
   the others.
4. cli/compose.py and docker-compose.executor.yaml: the network alias,
   from `MARIGOLD_INSTANCE_HOST`.
5. cli/commands.py: add the row after a successful start; remove it at
   stop.
6. api/routes/apps.py: `GET /apps` and the status check.
7. docs/api.md, docs/architecture.md.
