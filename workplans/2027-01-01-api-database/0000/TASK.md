# Pool of database connections

Add Database to core/database.py: a pool of 10 connections that replaces
those closed by the server. The API uses it in place of one connection.
Return 503 when the database is unavailable.

Change: fix
Audience: users
