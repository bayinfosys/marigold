# Workplan 2026-12-29-application-database: application database

A new feature: an application keeps its data in a Postgres database of
its own.

## Goal

An application that asks for a database receives `DATABASE_URL`.

## Context

From the backlog item:

- `database = true` under `[application]`
- a second Postgres server for applications, in its own compose file,
  started when first needed; the platform's server stays off the
  application network
- one database and one role per application, with no access to others
- a `database_url` set by the host for an application takes precedence
- pgvector is available
- acceptance: two applications each keep data across a stop and start,
  and neither can read the other's

## Findings

- An application can keep files under `/outputs` and nothing else. The
  platform's Postgres is on `marigold-core`, out of reach, and stays
  there. 0000.
- Every host setting belongs to the platform as a whole; none is for one
  application. 0001.
- The executor images hold no Postgres driver, so `DATABASE_URL` would
  be of no use in them. 0002.

## Decisions

1. The server is a separate container, `databases`, on the applications
   network. Its load, crashes and restarts leave the platform's alone.
2. A one-shot container, `database-setup`, creates the role and the
   database before the application starts. The CLI starts containers and
   runs no SQL.
3. The database is named after `[application].name`, which `database =
   true` therefore requires. Every instance of the application shares it.
4. Passwords are derived from one key kept in the cache, so there is no
   list of them. An application is given its own and no other.
5. The server stays until `platform stop`. Stopping it with the last
   application that uses it would need the platform to know which
   applications started from a folder still do.
6. Uninstalling an application keeps its database. Removing data is left
   to the user, by hand.

7. A database elsewhere is given in the shell, as
   `MARIGOLD_APP_DATABASE`, for the application being started. It holds a
   password, marigold.toml is published, and secrets stay out of
   marigold-host.toml. 0004 replaces what 0001 and 0003 did.

## Tasks

0000  A database for an application that asks for one
0001  The host supplies an application's database
0002  A Postgres driver in the executor images
0003  One key for a database, in both files
0004  The shell chooses a database elsewhere

## Dropped
