---
title: Finding applications
description: Registries, their catalogues, and the machine-readable index and llms.txt for tools and agents.
nav_order: 7
---

# Finding applications

A registry is a set of static files at a URL, built with
`marigold registry build` ([Publishing](publishing.md)).

## Registries

| Registry | Address | Content |
|---|---|---|
| Standard library | [stdlib.marigold.run](https://stdlib.marigold.run/) | services for other applications, with HTTP APIs and tools |
| Examples | [examples.marigold.run](https://examples.marigold.run/) | platform tests, benchmarks and small applications ([Examples](examples.md)) |
| Demos | [demos.marigold.run](https://demos.marigold.run/) | complete applications ([Showcase](showcase.md)) |

## Community registries

None are listed. To add a registry, open an issue on
[bayinfosys/marigold](https://github.com/bayinfosys/marigold/issues)
with its URL and a one-line description.

## Types of registry

| Type | Operated by | Purpose |
|---|---|---|
| Public | a project or person | general distribution |
| Internal | an organisation | private applications on its own network |
| Mirror | a security or platform team | approved copies; list it first |
| Client | a consultancy or partner | applications for one client |
| Air-gapped | any | registry files copied to an isolated network |

Names that a mirror does not list are supplied by the next registry. See
[Several registries](installing.md#several-registries).

## Catalogue pages

| Page | Content |
|---|---|
| Application | README, version, archive, sha256, source links, install commands |
| Models | declared models with type, provider and model card, and `models.yaml` |

## Machine-readable files

| File | Content |
|---|---|
| `marigold-applications.json` | index: applications, versions, archives, checksums |
| `llms.txt` | registry description, install commands and applications as plain text |
| `sitemap.xml` | catalogue pages |

Catalogue pages link to the index and include schema.org
`SoftwareApplication` data.
