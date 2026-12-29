# Endpoint section in the application manifest

An application states the port its HTTP API listens on, and which of
its operations it offers as tools, under `[application.endpoint]`.

Effects:

- `port` is required in the section; `openapi` defaults to
  `/openapi.json` and `tools` to none
- a port out of range, a path without a leading `/`, a malformed or
  repeated operation id, and an unknown key are errors that name the key
- a manifest without the section reads as before
- docs/building.md describes the section

Depends: none
Change: feat
Audience: users
