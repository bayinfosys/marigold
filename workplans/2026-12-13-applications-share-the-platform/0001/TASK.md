# Application stop removes the services it added

`application stop` removes the platform services the application
added, unless another application adds them too.

Effects:

- cli/compose.py: `compose_file_services(name)`, the service names
  a packaged compose file defines; `added_services(config)`, the
  services of the application's `compose_files` that none of the
  host's `compose_files` define
- `application stop chat` stops and removes `open-webui`, and
  prints the services it removes
- a service another installed application with a compose project adds
  is kept
- an application that adds no service, or a target that no longer
  resolves to an installed application, stops as before
- docs/architecture.md says an added service stops with the
  application that added it

Depends: 0000
Change: fix
Audience: users
