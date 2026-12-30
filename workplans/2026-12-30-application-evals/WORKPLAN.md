# Workplan 2026-12-30-application-evals: application evals

## Goal

`marigold application evaluate <name>` scores an application on data
with known answers, with every combination of its models.

## Findings

- Three applications (grasmere-chat's evals, benchmark-llm and
  benchmark-image-gen) each have a runner, scores and a results format
  of their own.
- The executor images hold Python, httpx and psycopg, and no marigold.
- An API made with FastAPI ignores a field it does not know. A model
  sent in a field of the wrong name would leave every score the same.
- The platform knows a request by its model's name and its body. After a
  change of `[models]` on the host it returns the stored output.

## Decisions

1. An application is a function of its models and its data. An alias is a
   model it takes as a parameter, declared under `[aliases]` in
   marigold.toml with an initial value. The cases are the product of the
   aliases' models, as pytest makes them of parameters.
2. The application is called, through its own API. Rows go straight to
   models for an application that has no API, since it is its models.
3. An operation that has no field for an alias is refused, unless the
   application's own code gives it the model.
4. Loaders are functions that yield Rows and Documents, listed by format.
   One `submit` sends a Row, whatever it was loaded from.
5. The five steps are functions, and evals/evaluate.py replaces any by
   its name. A function takes the values that its parameters name.
6. marigold/evals is mounted into the application's container, and
   imports httpx and the standard library alone.
7. A result is known by the hash of host, application, data and models.
   The same hash is read and not computed. The hash is the `nonce` of
   requests that go straight to models.
8. An installed application is read-only. `--add-data` and
   `--add-models` add the user's files.
9. A dataset with a url needs its sha256.
10. Results are files in the cache. Storing them in the database waits
    for the platform to report the host.
11. An application's usage is unknown until its model calls can be traced
    to the request that caused them. Its times are kept in the results
    and left out of the table, since stored outputs shorten them.

12. An alias takes the place of the placeholder designed in October 2026.
    models.yaml lists models and does not hold aliases.
13. A value is a model, a model type, or type/name, by the same rules in
    marigold.toml and on the command line. A type is the application's
    models of that type, and the platform's when it lists none.
14. An evaluation tries every model of the alias's type. `[evals.aliases]`
    lists others: semantic-search has a text-embedding model, CLIP's,
    that is for finding images.
15. Values at `application start` stay in the backlog's Model
    placeholders.

## Tasks

0000  Run an evaluation
0001  The evaluate command

## Dropped
