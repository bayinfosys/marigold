# Changelog

## v0.9.3 (2026-12-31)

### Added

- Evals ask the fetch application (evals fetch, 2026-12-30-evals-fetch/0000)
- Say what a dataset is when it cannot be fetched (evals notes, 2026-12-30-evals-notes/0000)

### Fixed

- Variables for the application's container (application environment, 2026-12-30-application-environment/0000)

## v0.9.2 (2026-12-30)

### Added

- Report what the platform is running on (status resource, 2026-12-30-status-resource/0000)
- Evals in a container of their own (evals container, 2026-12-30-evals-container/0000)

## v0.9.1 (2026-12-30)

### Added

- An address that only reads (read-only MCP, 2026-12-29-read-only-mcp/0000)
- A page at the application's address (application page, 2026-12-29-application-page/0000)
- Run an evaluation (application evals, 2026-12-30-application-evals/0000)
- The evaluate command (application evals, 2026-12-30-application-evals/0001)

### Changed

- Building starts from the template (application docs, 2026-12-29-application-docs/0000)

## v0.9.0 (2026-12-29)

### Breaking

- marigold platform stop no longer takes --applications (model configuration and monitoring, 2026-11-19/0002)
- a models.yaml entry using extra_env loses those settings until they move to settings: (model configuration and monitoring, 2026-11-19/0003)
- an [environment] table that sets a variable the platform sets is refused (findings, layers and settings, 2026-11-23/0003)
- handler settings no longer reach the process environment (findings, layers and settings, 2026-11-23/0014)
- every module is imported as marigold.<name>, and an editable install from the old layout needs reinstalling (one import package, 2026-11-24/0000)
- code importing marigold.shared imports marigold.core instead (shared to core, 2026-12-14-shared-to-core/0000)
- submissions go to /models/{type}/{name} and results are at /outputs/{message_id}; /gen, /embed, /eval and /output are gone (models and outputs, 2026-12-29-models-and-outputs/0001)

### Added

- Model settings in models.yaml (model configuration and monitoring, 2026-11-19/0003)
- Host model settings (model configuration and monitoring, 2026-11-19/0004)
- Stored lifecycle events (model configuration and monitoring, 2026-11-19/0005)
- Model detail from the API (model configuration and monitoring, 2026-11-19/0006)
- marigold models inspect (model configuration and monitoring, 2026-11-19/0007)
- Model usage summary (model configuration and monitoring, 2026-11-19/0008)
- Endpoint section in the application manifest (application endpoints, 2026-12-28-application-endpoints/0000)
- GET /apps lists applications (application endpoints, 2026-12-28-application-endpoints/0001)
- Forward /apps/<name>/api to the instance (application endpoints, 2026-12-28-application-endpoints/0002)
- hello-tools example and documentation (application endpoints, 2026-12-28-application-endpoints/0003)
- A database for an application that asks for one (application database, 2026-12-29-application-database/0000)
- The host supplies an application's database (application database, 2026-12-29-application-database/0001)
- A Postgres driver in the executor images (application database, 2026-12-29-application-database/0002)
- Requests between applications end (host MCP server, 2026-12-29-host-mcp-server/0000)
- Applications as tools at /mcp (host MCP server, 2026-12-29-host-mcp-server/0001)
- Open WebUI starts with the connection (host MCP server, 2026-12-29-host-mcp-server/0002)
- Every operation is a tool unless the manifest says otherwise (host MCP server, 2026-12-29-host-mcp-server/0003)
- Inference routes from the table (generated inference routes, 2026-12-29-generated-inference-routes/0001)
- The catalogue names each model's route (generated inference routes, 2026-12-29-generated-inference-routes/0002)
- One address per model, and outputs (models and outputs, 2026-12-29-models-and-outputs/0001)
- An application may state its marigold version (models and outputs, 2026-12-29-models-and-outputs/0002)

### Fixed

- Worker load failures (model configuration and monitoring, 2026-11-19/0000)
- Catalogue failures and the results cache (model configuration and monitoring, 2026-11-19/0001)
- Platform stop, compose checks and verify (model configuration and monitoring, 2026-11-19/0002)
- [environment] keys the platform sets (findings, layers and settings, 2026-11-23/0003)
- Loader errors carry their cause (findings, layers and settings, 2026-11-23/0004)
- QueueRunner sleeps between empty polls (findings, layers and settings, 2026-11-23/0005)
- VRAM check for handlers without an nn.Module (findings, layers and settings, 2026-11-23/0006)
- /v1/embeddings answers with the submission's status (findings, layers and settings, 2026-11-23/0007)
- Find a model's last load with a query of its own (The last load in models inspect, 2026-11-30-last-load/0000)
- Platform start removes no service (applications share the platform, 2026-12-13-applications-share-the-platform/0000)
- Application stop removes the services it added (applications share the platform, 2026-12-13-applications-share-the-platform/0001)
- The content hash includes the model type (models and outputs, 2026-12-29-models-and-outputs/0000)

### Changed

- Data directories and reset (model configuration and monitoring, 2026-11-19/0009)
- The process in tasks/README.md (findings, layers and settings, 2026-11-23/0000)
- [environment] as compose variables (findings, layers and settings, 2026-11-23/0002)
- Request and response schemas in shared/ (findings, layers and settings, 2026-11-23/0008)
- The catalogue in shared/ (findings, layers and settings, 2026-11-23/0009)
- Queue and notification interfaces in shared/ (findings, layers and settings, 2026-11-23/0010)
- Worker utilities in models/ (findings, layers and settings, 2026-11-23/0011)
- Declared layers and a check (findings, layers and settings, 2026-11-23/0012)
- Loaders receive their settings (findings, layers and settings, 2026-11-23/0013)
- Handlers read their settings (findings, layers and settings, 2026-11-23/0014)
- One import package, marigold (one import package, 2026-11-24/0000)
- Module names under marigold in the text (one import package, 2026-11-24/0001)
- The CLI in an environment of its own (one import package, 2026-11-24/0002)
- workplans/ files from workplan 0.8.2 (workplan 0.8 and the board, 2026-12-12-board/0000)
- The board in the README (workplan 0.8 and the board, 2026-12-12-board/0001)
- Rename marigold.shared to marigold.core (shared to core, 2026-12-14-shared-to-core/0000)
- Name marigold.core in the documentation (shared to core, 2026-12-14-shared-to-core/0001)
- Benchmarks in place of Evaluation records (benchmarks backlog, 2026-12-14-benchmarks-backlog/0000)
- Four platform items in BACKLOG.md (benchmarks backlog, 2026-12-14-benchmarks-backlog/0001)
- Applications come from the catalogue (application endpoints, 2026-12-28-application-endpoints/0004)
- One key for a database, in both files (application database, 2026-12-29-application-database/0003)
- The shell chooses a database elsewhere (application database, 2026-12-29-application-database/0004)
- Test /mcp with curl and fastmcp (host MCP server, 2026-12-29-host-mcp-server/0004)
- One table of model types (generated inference routes, 2026-12-29-generated-inference-routes/0000)

## 0.7.0

The platform, application and instance split.

- The platform (postgres, api, worker, cache container) runs once per
  host and is shared by every application. `marigold platform
  start|stop|status|logs`.
- Applications are built into archives, installed into the cache by
  name, and run in their own containers: `marigold application
  create|install|list|uninstall|start|stop|status|logs`.
- The cache container is the only component that downloads weights,
  creates tables and writes the catalogue. The worker makes no outbound
  calls. Postgres publishes no port.

Breaking changes:

- `marigold deployment` and `marigold package` are removed; every verb
  is under `marigold application`.
- `[package]` and `[deployment]` in `marigold.toml` are rejected; use
  `[application]`. `name` and `version` are required to build or
  install an archive.
- Host sections (`[platform]`, `[cache]`, `[database]`) are rejected in
  an application config.
- The workflow feature and all AWS code are removed.
- Cache layout: archives and the installed index move under
  `data/applications` (`_archives/`, `installed.json`). Reinstall
  applications installed by earlier versions.
