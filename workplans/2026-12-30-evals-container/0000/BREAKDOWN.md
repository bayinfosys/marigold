# Breakdown

1. compose/Dockerfile, Makefile and publish.yaml: the target `evals`.
2. compose/docker-compose.evals.yaml: the container and its limits.
3. evals/plan.py: from cli/evals.py. evals/fetch.py: the fetch step.
   evals/__main__.py: the evaluation from start to end.
4. evals/run.py: the fetch step, and one evaluation of a case at a time.
5. cli/aliases.py moves to core/aliases.py, with EvalsSection.
6. cli/commands.py: application evaluate starts the container.
7. docs: evals, building and architecture.
