# Evaluation results in the API

`GET /apps/<name>/evals` and `GET /apps/<name>/evals/export` return the
data of the CLI commands.

Effects:

- progress, failures and rows are available over HTTP
- the API container mounts the applications directory read-only

Depends: 0000
Change: feat
Audience: users
