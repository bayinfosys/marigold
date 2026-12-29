# hello-tools example and documentation

Applications that serve HTTP have an executor image of their own, and
the documentation names an example that uses it.

Effects:

- `marigold-executor-python-api` holds what `marigold-executor-python`
  holds, with FastAPI and uvicorn
- in it, `uvicorn main:app` listens on port 8080 and knows the prefix
  the platform serves the application under
- `make build` and the release workflow build and push it
- docs/building.md describes both images; it and docs/examples.md point
  to `hello-tools`
- `hello-tools` changes to the new image in marigold-examples

Depends: 0002
Change: feat
Audience: users
