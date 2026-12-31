---
title: Porting an application
description: "Replace an application's own model server and downloads with the platform API, with Open WebUI as an example."
nav_order: 4
---

# Porting an application

A port replaces an application's own model server and model downloads
with the platform API. The application then shares models and GPUs with
other applications on the host. Its code, interface and data are
unchanged.

## Equivalents

| Application | Marigold |
|---|---|
| model server (Ollama, llama.cpp, vLLM) | `/v1/chat/completions` and `/v1/embeddings` |
| machine-learning container (CLIP, captions, OCR) | `/models/{type}/{name}`; see [Model types](model-types.md) |
| model downloads at start | `models.yaml` and `marigold cache populate` |
| reserved GPU | none. Workers use the GPUs |
| own Postgres | `database = true`; see [Building](building.md#database) |
| file database, such as SQLite | the same file, in `/outputs` |

## Steps

1. Redirect model calls. Set the base URL of OpenAI-compatible clients to
   `$MARIGOLD_API_BASE/v1`. Convert other model calls to the typed routes;
   see [API](api.md).
2. Disable model downloads at start.
3. List every model in `models.yaml`, with the names the application
   requests.
4. Store application data under the cache directory.
5. Package the application with a `marigold.toml` and a README; see
   [Building](building.md) and [Publishing](publishing.md).

## Example: Open WebUI

Model calls:

```yaml
OPENAI_API_BASE_URL: http://api:8000/v1
RAG_EMBEDDING_ENGINE: openai
RAG_OPENAI_API_BASE_URL: http://api:8000/v1
RAG_EMBEDDING_MODEL: sentence-transformers/all-minilm-l6-v2
```

Downloads disabled:

```yaml
OFFLINE_MODE: "true"
HF_HUB_OFFLINE: "1"
RAG_EMBEDDING_MODEL_AUTO_UPDATE: "false"
RAG_RERANKING_MODEL_AUTO_UPDATE: "false"
```

Tools from other applications, over MCP:

```yaml
TOOL_SERVER_CONNECTIONS: '[{"type": "mcp", "url": "http://api:8000/mcp", ...}]'
```

Models:

```yaml
models:
  - { name: qwen/qwen3-8b, provider: huggingface, type: instruct }
  - { name: sentence-transformers/all-minilm-l6-v2, provider: huggingface, type: text-embedding }
```

Data: `data/webui` in the cache directory.

Package: the `chat` application in the [examples](examples.md) registry.
Its `marigold.toml` adds the `webui` service.

## Applications with a web interface

An application can serve pages at `/apps/<name>/`; see
[A web page](building.md#a-web-page). WebSocket connections are not
supported.

An application that requires its own published port must be added as a
platform service, as `webui` is. Open an issue on the
[marigold repository](https://github.com/bayinfosys/marigold). Services
supplied by the application are not yet implemented.

## Listing a port

Publish the port in a registry, then open an issue on the marigold
repository for inclusion in the [Showcase](showcase.md).
