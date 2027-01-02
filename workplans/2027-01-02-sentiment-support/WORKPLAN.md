# Workplan 2027-01-02-sentiment-support: sentiment support

## Goal

The platform state that the sentiment application and its evals require, and a queue status that always shows every model.

## Findings

- marigold status queues omitted models without requests in the last 5
  minutes, and printed no table when there were none.
- text-eval models that classify a whole text were loaded as token
  classifiers, and returned wrong scores without an error.
- The evals container had evals/, marigold.toml and models.yaml of an
  application. evaluate.py could not use the application's prompts.

## Decisions

1. status queues lists every model of the catalogue. Counts for a period
   and the remaining time are removed, with --period and --all.
2. The class of a text-eval model is selected by its configuration.
3. The application's folder is mounted read-only in the evals container.
   evaluate.py can import the application's modules. Installed packages
   have precedence.

## Tasks

0000  Current state in status queues
0001  Load classifiers by declared architecture
0002  Application files in the evals container

## Dropped
