# Workplan 2027-01-01-api-database: api database

## Goal

The API keeps answering while the database is slow, and reconnects after the database restarts.

## Findings

- The API held one psycopg2 connection and called the database on the
  event loop. A slow statement stopped every request.
- An evaluation of semantic-search ended with a 502 on 2027-01-01. The
  API had forwarded nothing to the application for 5.4 s, during a
  summary of the usage table. The application closes an idle connection
  after 5 s. The next request was sent on that connection.
- A lost connection was not replaced. After a restart of the database
  every route that used the connection returned 500 until the API was
  restarted.
- Identical submissions created one job because the event loop processed
  one submission at a time.

## Decisions

1. psycopg2 is kept. Its ThreadedConnectionPool holds the connections.
2. Database has the cursor() and commit() of a connection. PostgresBackend
   of dynawrap and PostgresQueueBackend accept it without changes.
3. Database calls run in the thread pool of FastAPI.
4. A lock holds a submission from the check for a stored job until the job
   is queued.
5. A statement is not repeated after a lost connection. The request
   returns 503.
6. The worker keeps its single connection. A change for it is a separate
   workplan.

## Tasks

0000  Pool of database connections
0001  Database calls in threads

## Dropped
