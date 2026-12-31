# Evals status and export

`marigold application evals status <name>` shows how far each evaluation
has come and what failed. `marigold application evals export <name>`
prints every row as CSV, or as JSON with `--json`.

Effects:

- an evaluation says which step it is at, and how many rows it has left
- a problem that ended an evaluation is kept
- stored results have the time they were started and finished
- results that are stored already are read as they are

Change: feat
Audience: users
