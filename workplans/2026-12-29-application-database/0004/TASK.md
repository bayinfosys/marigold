# The shell chooses a database elsewhere

An application's database elsewhere is given in the shell, as
`MARIGOLD_APP_DATABASE`, where the project keeps its other secrets. This
replaces the host config key that 0001 added and 0003 renamed.

Effects:

- `database = true` with `MARIGOLD_APP_DATABASE` set: the application
  receives that connection string, and the platform starts no server for
  it and creates nothing
- `database = true` with it unset or empty: a database on this host
- without `database = true`: no database, whatever the shell holds
- `application start` prints which was used, never the string itself
- a value that is no Postgres address stops the start
- `[applications.<name>]` is gone from marigold-host.toml, and
  `[environment]` may not set the variable

Depends: 0003
Change: refactor
Audience: users
