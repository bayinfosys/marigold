---
title: Publishing applications
description: Registries, marigold-registry.toml, building a registry, and publishing it with GitHub Pages or any static host.
nav_order: 5
---

# Publishing applications

A registry is a directory of static files:

```
marigold-applications.json              index
applications/<name>-<tag>.tar.gz        archives
applications/<name>/                    catalogue pages
llms.txt, sitemap.xml                   discovery
```

Installation requires the index and archives only.

## A registry repository

Template:
[marigold-application-template](https://github.com/bayinfosys/marigold-application-template).

```
my-registry/
  marigold-registry.toml
  first-app/
    marigold.toml
    ...
  second-app/
    marigold.toml
    ...
```

Every `<root>/<name>/marigold.toml` is published. A `marigold.toml` at
another depth, or at the root, is an error.

### marigold-registry.toml

```toml
[registry]
title = "My applications"
description = "Description of this registry."

[registry.urls]
repository = "https://github.com/<owner>/<repo>"
```

| Key | Required | Description |
|---|---|---|
| `title` | yes | shown on every catalogue page |
| `description` | yes | shown on the front page and in `llms.txt` |
| `urls` | no | links in the navigation bar and footer |
| `front_page` | no | Markdown file for the front page |
| `site` | no | template directory laid over the default |

## Building

```sh
cd my-registry
marigold registry build                    # writes dist/
python -m http.server 8080 -d dist         # test installation locally
```

Builds are reproducible. Catalogue pages are Jekyll source. To render
them:

```sh
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$PWD/dist":/site ghcr.io/bayinfosys/jekyll-site-builder:v0.0.2
python -m http.server 8080 -d dist/_site
```

`dist` must exist before it is mounted; otherwise Docker creates it
owned by root.

## Publishing with GitHub Pages

Repository settings:

1. Settings, Pages, Source: **GitHub Actions**.
2. Settings, Environments, `github-pages`, Deployment branches and tags:
   add a **tag** rule for `v*`.

Add `.github/workflows/publish.yaml`:

<!-- {% raw %} Liquid raw block, so marigold.run renders the expressions below as written -->
```yaml
name: registry

on:
  push:
    branches: ["**"]
    tags: ["v*"]
  workflow_dispatch:

permissions:
  contents: read
  pages: write
  id-token: write

concurrency:
  group: pages
  cancel-in-progress: false

jobs:
  registry:
    # Both versions must be the same release of marigold.
    uses: bayinfosys/marigold/.github/workflows/registry.yml@v0.9.3
    with:
      marigold-version: "0.9.3"
      site-builder: ghcr.io/bayinfosys/jekyll-site-builder:v0.0.2
      deploy: ${{ startsWith(github.ref, 'refs/tags/v') }}
```
<!-- {% endraw %} -->

The two versions must match, and must be a release that supports the
keys used in your `marigold.toml` files. The `permissions` block is
required.

Every push builds and checks the registry. A `v*` tag publishes it:

```sh
git tag v1.0.0 && git push origin v1.0.0
```

The tag is the version of every application in the registry. Unchanged
applications keep the same [digest](manifests.md). To build manually:

```sh
marigold registry build . --version v1.0.0
```

A re-run uses the workflow file of the original tag. Push a new tag
after changing the workflow.

For a custom domain, set Settings, Pages, Custom domain, add a `CNAME`
record for `<owner>.github.io`, and enable **Enforce HTTPS**. Absolute
links are written at build time: push a new tag after changing these
settings.

## Publishing elsewhere

Copy `dist/` to any static host. Installation works without rendering
the catalogue. To render in GitHub Actions and deploy elsewhere, set
`deploy: false` and use the `github-pages` artifact.

## The index

```json
{
  "protocol": 1,
  "applications": {
    "my-app": {
      "versions": {
        "v1.0.0": {
          "archive": "applications/my-app-v1.0.0.tar.gz",
          "sha256": "...",
          "digest": "...",
          "description": "...",
          "requires": []
        }
      }
    }
  }
}
```

| Field | Description |
|---|---|
| `archive` | path relative to the index |
| `sha256` | checksum of the archive, verified before extraction |
| `digest` | [manifest](manifests.md) digest of the files, verified after extraction |
| `requires` | required applications |

The index is generated from the archives.

## Customising the catalogue

Files in the `site` directory replace the default templates at the same
path: layouts, stylesheet, front page, `llms.txt` and `sitemap.xml`. The
defaults and their data are in
[package/src/marigold/cli/site](https://github.com/bayinfosys/marigold/tree/master/package/src/marigold/cli/site).
