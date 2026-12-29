# A database for an application that asks for one

`database = true` in marigold.toml gives an application its own Postgres
database, with its address in `DATABASE_URL`.

Effects:

- the `databases` server joins the platform when the first such
  application starts, with pgvector; other applications start none
- the database exists before the application's code runs, and keeps its
  data across an application stop and a platform stop
- an application's role connects to its own database and is refused by
  every other, the server's own included; it is no administrator
- when the setup fails, `application start` fails, and `application
  logs` gives the reason
- `[resources.databases]` limits the server
- docs/building.md, docs/architecture.md, docs/porting.md and
  docs/configuration.md describe the result

Depends: none
Change: feat
Audience: users
