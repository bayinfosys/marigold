# Suggested commands in evals status

`application evals status` prints commands for investigation.

Effects:

- failed rows, unfinished runs, failed model loads and missing workers
  each produce a command
- a run waiting for a model that no worker has loaded is reported

Depends: 0001
Change: feat
Audience: users
