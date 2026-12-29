# The host supplies an application's database

`[applications.<name>] database_url` in marigold-host.toml gives an
application a database elsewhere, such as a managed Postgres.

Effects:

- the address reaches the application as `DATABASE_URL`, as written
- the platform then starts no server for that application and creates
  nothing
- removing the setting returns the application to its database on the
  platform's server, data intact
- an application that sets `[applications]` in marigold.toml is refused
- docs/configuration.md describes the setting

Depends: 0000
Change: feat
Audience: users
