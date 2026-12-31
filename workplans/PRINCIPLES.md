# Principles

Every task and every review holds to these.

- a task makes the change it states and nothing else
- interface functions take and return declared types, not dicts. API
  routes declare their response type. Exceptions: data whose fields are
  not known in advance, such as event payloads and model outputs
- documentation changes with the code, in the same task
- a change a task needs outside its scope, such as a refactoring or
  an unrelated fix, is raised for a later workplan
- every write goes through the maintainer: patches are reviewed and
  applied by hand
