# A Postgres driver in the executor images

Python applications can use `DATABASE_URL` in the images the project
publishes, and an example shows it.

Effects:

- `marigold-executor-python` and `marigold-executor-python-api` hold
  `psycopg`
- docs/building.md and docs/examples.md point to `hello-database`
- `hello-database` is a change to marigold-examples, committed there

Depends: 0000
Change: feat
Audience: users
