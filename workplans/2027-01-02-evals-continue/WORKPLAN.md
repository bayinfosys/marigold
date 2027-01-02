# Workplan 2027-01-02-evals-continue: evals continue

## Goal

An evaluation continues after an error, and the remaining runs are executed.

## Findings

- The evaluation client repeated a request after 429, 503 and 504 only. A 502 or a lost connection ended the evaluation.
- run() had no error handling for a run. The first error ended the evaluation, and the remaining runs were not started.
- An error of a type that main() does not list, such as RuntimeError from a prepare step, ended the evaluation with a traceback.
- Row errors, such as a 409 for a model that failed to load, were recorded and the evaluation continued. This is unchanged.

## Decisions

1. A request is repeated for up to 120 s after a 502 or a lost connection. It may be executed twice.
2. Requests before the first run are not repeated. An application that is not running is reported at once.
3. An error ends its run only. The run is stored as stopped with its problem, and the next one starts.
4. Runs that ended with an error are listed at the end, and the exit status is 1.
5. The next evaluation resumes these runs and reads the finished ones from storage.

## Tasks

0000  Continue after an error

## Dropped
