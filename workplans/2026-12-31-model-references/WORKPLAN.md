# Workplan 2026-12-31-model-references: model references

## Goal

Model references are a datatype, and an alias accepts models of any type.

## Findings

- Aliases have no type. The evals runner compared the type of each model
  with that of the alias's initial model, and rejected others.
- A model name with several types was rejected without a type.
- Values were parsed from strings at each use.

## Decisions

1. ModelReference (type, name, or both) is parsed and validated when
   marigold.toml or the command line is read.
2. A reference selects every model it matches. Removed: the comparison of
   types, and the rejection of names with several types.
3. The default is unchanged: every model of the type of the alias's
   initial model.
4. The keys of stored runs are unchanged.

## Tasks

0000  Model references as a datatype

## Dropped
