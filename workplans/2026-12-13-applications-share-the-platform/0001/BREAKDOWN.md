# Breakdown

1. cli/compose.py: `compose_file_services(name) -> set[str]` reads
   the packaged file with PyYAML; `added_services(config) -> set[str]`.
2. cli/commands.py: `_services_to_remove(target, project)` resolves
   the target, takes its added services, and subtracts those added by
   the other application projects that resolve.
3. `cmd_application_stop`: `down` on the application project, then
   `rm --stop --force` on the platform project for the services to
   remove.
4. docs/architecture.md, Instance: the added services.
