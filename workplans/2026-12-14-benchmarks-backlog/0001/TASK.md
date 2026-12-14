# Four platform items in BACKLOG.md

Generated inference routes, Provider plugins, Slim API and Stub models
are added at the end of BACKLOG.md.

Effects:

- Generated inference routes: a route table in core, routes generated
  per model type, `/output` removed, the six unrouted types served
- Provider plugins: an entry-point group, providers by name, plugins in
  a derived worker image
- Slim API: accounts, the benchmarks collector and the indexes at
  api.marigold.run; Depends: benchmarks
- Stub models: a stub provider and an end-to-end CI test
- every Depends name resolves to an item; the file is ASCII

Depends: 0000
Change: docs
Audience: internal
