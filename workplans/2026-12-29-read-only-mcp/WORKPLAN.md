# Workplan 2026-12-29-read-only-mcp: read-only MCP

## Goal

Whoever sets an agent up can give it an address on which it reads and
changes nothing.

## Findings

- The HTTP method does not say whether an operation reads: a search is
  often a POST. The `readOnlyHint` was set for GET alone.
- `/mcp?apps=a` limited the list of tools and not the calls, so a client
  that knew a tool's name could call it.

## Decisions

1. An application tags its operations `read` or `write` in the OpenAPI
   document. With neither, a GET reads and anything else may write.
2. `/mcp?access=read` offers the tools that read. Each limit in the
   address holds for the list and for calls.
3. A parameter or value that is not understood is refused. A misspelt
   limit would otherwise be no limit.
4. This is a direction and enforces nothing against a caller who can
   choose another address. That needs an identity for each agent.

## Tasks

0000  An address that only reads

## Dropped
