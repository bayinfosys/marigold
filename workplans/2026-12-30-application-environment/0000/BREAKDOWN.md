# Breakdown

1. cli/config.py: merge_config keeps the two sections apart.
2. cli/compose.py: an overlay with the variables, and what Open WebUI
   may be given.
3. cli/application_config.py: the names that are refused.
4. cli/commands.py: `config show` lists them by container.
5. compose/docker-compose.executor-database.yaml: the database's name.
6. docs: building, configuration and porting.
