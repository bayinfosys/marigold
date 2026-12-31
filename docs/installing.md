---
title: Installing applications
description: Adding a registry, installing an application by name, downloading its models and running it.
nav_order: 6
---

# Installing applications

```sh
marigold registry add https://examples.marigold.run/
marigold application install chat
marigold cache populate chat
marigold application start chat
```

| Command | Action |
|---|---|
| `registry add` | record a registry in `marigold-host.toml` |
| `application install` | download, verify and extract an application |
| `cache populate` | download its models |
| `application start` | start the platform and the application |

`install` verifies the archive against the index sha256 before
extraction, and the files against the index [digest](manifests.md)
afterwards. It also accepts an archive file.

## Choosing a version

```sh
marigold application install chat@v0.0.2
```

Versions are registry tags. The default is the highest version.
Installing another version replaces the installed one.

## Dependencies

```toml
[application]
requires = ["texture-forge>=0.2", "npc-voice>=0.1"]
```

Requirements are recorded but not resolved. Install each required
application separately.

## Several registries

```sh
marigold registry add https://apps.example.org/
marigold registry add apps https://apps.example.org/     # with a label
marigold registry list
marigold registry remove https://apps.example.org/
```

Registries are searched in the order of their `[[registry]]` entries in
`marigold-host.toml`. The first registry that lists a name supplies it.

```toml
[[registry]]
url = "https://examples.marigold.run/"
name = "examples"                  # optional

[[registry]]
url = "https://apps.example.org/"
```

Names are labels only. Registries are accessed over HTTP(S) without
credentials.

## Models

```sh
marigold cache populate <name>            # download and register models
marigold cache populate <name> --prune    # also remove undeclared models
marigold cache list                       # cached model names
marigold cache inspect [model]            # size, revision, file count
marigold cache validate <name>            # validate models.yaml
```

Gated models require `HF_TOKEN` in the environment. Cached models are
shared by all applications and retained on uninstall. Requests for
models that are not cached fail.

## Managing installed applications

```sh
marigold application list                  # name, version, digest, registry
marigold application status <name>         # container status
marigold application logs <name>
marigold application stop <name>
marigold application verify [name]         # compare files with the digest
marigold application uninstall <name>
```

`marigold app` is an alias of `marigold application`.

`verify` checks one application, or all when no name is given. The exit
status is 1 if any file has changed.

## What to check first

Applications run their own code in a container with access to the
platform API. The checksum verifies that the archive matches the
registry. It does not verify the author. Review the application's
catalogue page, models and source before installing.
