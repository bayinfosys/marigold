# Breakdown

1. core/db_models.py: `ApplicationCatalogueItem` in place of
   `StartedApplication`. core/catalogue.py: `sync_applications`,
   `get_all_applications` and `get_application`.
2. tools/cache_cli.py: read the installed applications and write their
   rows in `populate`, before the handlers load.
3. api/routes/apps.py: read the catalogue; drop the start time.
4. cli/commands.py: drop the record at start and stop; print where the
   application's API is.
5. Remove tools/applications_cli.py.
6. docs/api.md, docs/architecture.md, docs/building.md.
