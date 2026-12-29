# Forward /apps/<name>/api to the instance

The API passes a request under `/apps/<name>/api` to the application's
endpoint, and the answer back.

Effects:

- two applications listening on the same container port both answer
  through the API at once
- the path, query, body and headers arrive as sent; the removed prefix
  arrives as `X-Forwarded-Prefix`, and one sent by the caller is replaced
- bodies stream in both directions, server-sent events included
- 404 for an application that is not started, 501 for one with no
  endpoint, 502 for one that is not reachable, 504 for one that sends
  nothing for 30 seconds
- `GET /apps` gives each application's `api` path
- docs/api.md, docs/building.md and docs/architecture.md describe the
  result

Depends: 0001
Change: feat
Audience: users
