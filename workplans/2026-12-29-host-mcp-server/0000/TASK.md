# Requests between applications end

The platform counts the applications a request goes through and stops it
after four.

Effects:

- a request to `/apps/<name>/api` reaches the application with
  `X-Marigold-Hops`, the count so far
- a request that has been through four applications is answered with 508
- docs/building.md says how one application calls another, and which two
  headers to pass on
- docs/api.md lists the status code

Depends: none
Change: feat
Audience: users
