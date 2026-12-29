# GET /apps lists applications

The API lists the applications started on this host, with the state of
each as it answers.

Effects:

- `application start` adds a row to the `applications` table;
  `application stop` and `platform stop` remove it
- `GET /apps` returns name, version, description, status, start time and
  tools for each; the version is `local` for one started from a folder
- the status is `running`, `unavailable` or `stopped`, and is right
  after a container is killed
- when the row cannot be written, `application start` says so, names the
  image tag, and exits non-zero
- each instance answers on the applications network as `app-<name>`
- docs/api.md and docs/architecture.md describe the result

Depends: 0000
Change: feat
Audience: users
