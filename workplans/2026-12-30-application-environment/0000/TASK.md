# Variables for the application's container

`[environment]` in marigold.toml sets variables in the application's own
container, and no longer in the environment of docker on the host.

Effects:

- an installed application cannot choose the program or the images that
  the CLI runs on the host
- the application's variables arrive as written
- names that start with `MARIGOLD_` are refused there
- an application with `database = true` reads its address from
  `MARIGOLD_APPLICATION_DATABASE_URL`, and no longer from `DATABASE_URL`
- docs/configuration.md says how to give containers a proxy

Change: fix
Audience: users
