# One key for a database, in both files

`database` means the same in both config files: the application says it
needs one, and the host may say which.

Effects:

- marigold.toml: `database = true`
- marigold-host.toml: `[applications.<name>] database = "postgresql://..."`,
  in place of `database_url`
- a connection string in marigold.toml is refused, with where it goes
- a host value that is no Postgres address is refused, without being
  printed
- an application name is at most 59 characters, so that `app-<name>` is
  a valid host name and the database's name is not cut short

Depends: 0001
Change: refactor
Audience: users
