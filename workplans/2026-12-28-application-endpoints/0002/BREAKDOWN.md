# Breakdown

1. api/routes/apps.py: `forward`, for `/apps/{name}/api` and every path
   under it, left out of the platform's own OpenAPI document. The path
   is taken as sent, so an encoded `/` stays encoded.
2. The same file: drop the headers a proxy does not pass on, and keep
   repeated ones such as `Set-Cookie`.
3. api/main.py: one HTTP client for the life of the API.
4. docs/api.md: the route, its four errors, and what to do when an
   answer waits on a model. docs/building.md: where the API is reached.
