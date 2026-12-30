# Evals in a container of their own

`marigold application evaluate` starts a container from the image
marigold-evals, which does the whole evaluation.

Effects:

- `make build/evals` builds the image, and the release publishes it
- an application's image holds nothing for its evals
- the CLI downloads no data
- keys include the workers' hardware as the platform reports it, so
  results from before are computed again
- `evals/evaluate.py` can define `fetch`
- a second evaluation with the same key is refused while one runs

Change: feat
Audience: users
