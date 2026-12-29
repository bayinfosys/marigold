# Workplan 2026-12-29-host-mcp-server: host MCP server

A new feature: language models use the applications running on a host as
tools, through one address.

## Goal

An MCP client given `/mcp` lists the operations that running
applications offer, and calls them.

## Context

From the backlog item:

- tool definitions derived from each application's description and
  OpenAPI document, for the operations its manifest lists
- `/mcp` lists and calls them, prefixed with the application name
- a hop count stops cycles
- the Origin header is checked
- acceptance: Open WebUI, given one connection, lists a tool from an
  application started afterwards and calls it

## Findings

- Applications can call each other through `/apps/<name>/api`, and two
  that do so in a circle run until something times out. 0000.
- MCP revision 2026-07-28 has no sessions; earlier clients open with a
  handshake. The official Python library answers both without keeping
  state between requests. 0001.
- An HTTP client collapses `..` in a path, so an argument of `..` could
  reach an operation that is not a tool. 0001 refuses it.
- Open WebUI reads its tool connections from the environment on its
  first start and keeps them in its own database afterwards. 0002.
- `/v1/chat/completions` carries tools and tool results already.

## Decisions

1. The API answers `/mcp`. An application describes its operations and
   runs no MCP server.
2. Nothing about tools is stored. Each listing reads the OpenAPI
   document of every running application that offers tools.
3. The protocol comes from the official `mcp` library, a dependency of
   the API image alone. Following each revision by hand would cost more.
4. Tools are named `<application>__<operation>`. Application names hold
   no underscore, so the first `__` is the separator.
5. Arguments are flat: parameters and body fields together. An operation
   whose body is not JSON is no tool, and the API's log says so.
6. A call has the limit of a forwarded request, 30 seconds. Longer work
   is two operations, one to submit and one to collect.
7. Pages from localhost may use `/mcp` and other websites may not.
   Who may call at all is the deployment's concern, as elsewhere.

8. An application offers every operation unless its manifest narrows
   them. Starting it is the host's consent, and its developer declares
   nothing. This replaces the earlier rule that nothing is offered by
   default. Limits by method or by role come later. 0003.

## Tasks

0000  Requests between applications end
0001  Applications as tools at /mcp
0002  Open WebUI starts with the connection
0003  Every operation is a tool unless the manifest says otherwise
0004  Test /mcp with curl and fastmcp

## Dropped
