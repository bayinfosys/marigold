# Applications come from the catalogue

The platform learns of applications as it learns of models: the cache
container reads what is installed and writes the catalogue. Nothing
records an application starting or stopping, and the CLI writes nothing
to the database. This replaces the record 0001 kept.

Effects:

- the cache container writes a row per installed application, from the
  installed index and its marigold.toml, on `cache populate` and on
  every platform start; an uninstalled one leaves at the next of either
- `GET /apps` lists installed applications; the status is what the API
  sees on the network as it answers
- forwarding reads the endpoint from the catalogue
- an application started from a folder and not installed has no API on
  the platform, and `application start` says how to give it one
- `cache populate` accepts an application with `models_yaml = []`; it
  took the empty list to mean `models.yaml` and failed
- tools/applications_cli.py is gone

Depends: 0002
Change: refactor
Audience: users
