---
title: Deployment
description: Running Marigold from a laptop to your own cloud account -- the bundled platform, managed Postgres, GPU worker hosts and object storage on S3 or Azure.
nav_order: 13
---

# Deployment

Applications are identical in every deployment. `marigold-host.toml`
sets the locations of the database, outputs and workers.

## Typical deployments

| Deployment | Database | Workers | Outputs |
|---|---|---|---|
| Single machine | bundled Postgres | local GPU or CPU | cache directory |
| Small team | managed Postgres, such as Supabase | rented GPU instances | S3 bucket |
| Institution | AWS RDS or Azure Database for PostgreSQL | GPU instances in its own account | S3 or Azure Blob Storage |

## Components

| Component | Content | Location |
|---|---|---|
| Database | job queue, results, catalogue, usage | bundled Postgres, or any Postgres 17 |
| API | HTTP entry point | any host with access to the database |
| Worker | model execution, one loaded model per worker | any host with access to the database |
| Model cache | model weights | one per worker host |
| Object storage | image, audio and video outputs | cache directory, S3 or Azure Blob Storage |

Workers take jobs from the queue in the database. Additional workers
increase throughput without other changes.

## Single machine

The default. See [Getting started](getting-started.md).

## External database

```toml
# marigold-host.toml on every host
[database]
url = "postgresql://marigold:<password>@db.example.internal:5432/marigold"
```

The bundled Postgres is not started when `url` is set.

| Service | Notes |
|---|---|
| Supabase | use the direct connection string. The transaction pooler does not support the workers' long-lived connections |
| AWS RDS for PostgreSQL | in your own VPC |
| Azure Database for PostgreSQL, flexible server | in your own virtual network |

Restrict access to the network of the API and the workers.

The API opens 10 connections, and each worker 4. Both reconnect after an
outage. A worker waits for the database and keeps its model loaded. A
request whose result could not be stored is repeated after 5 minutes.

## Object storage

Required when several hosts share outputs. The worker writes objects and
the API reads them.

### S3

```toml
# marigold-host.toml
[storage]
outputs = "s3"
bucket = "marigold-outputs"        # must already exist
region = "eu-west-2"
# endpoint = "http://..."          # an S3-compatible service; unset for AWS S3
```

On AWS, assign an IAM role with read and write access to the bucket.

### Azure Blob Storage

```toml
# marigold-host.toml
[storage]
outputs = "azure"
container = "marigold-outputs"     # must already exist
```

Set `AZURE_STORAGE_ACCOUNT=<account>` in the shell environment. Assign a
managed identity with the role Storage Blob Data Contributor on the
container.

See [Configuration](configuration.md#output-storage) for all keys, and
[Secrets](configuration.md#secrets) for credentials.

## GPU worker hosts

```toml
# marigold-host.toml on a worker host
[platform]
compose_files = ["cpu", "gpu"]      # a worker only: no API, no Postgres

[database]
url = "postgresql://marigold:<password>@db.example.internal:5432/marigold"

[storage]
location = "/data/marigold"
```

```sh
marigold cache populate <application>
marigold platform start
```

Each host serves the models in its own cache. Assign models to hosts by
populating each cache separately.

## The API host

Set `compose_files = ["core"]`, with the same `[database]` and
`[storage]` settings. Applications run on this host, or on any host with
access to it.

Marigold does not authenticate requests. Outside a private network,
place an authenticating proxy in front of the API; see
[Authentication](configuration.md#authentication).

## Restricting instances

`[resources]` limits memory, CPUs and processes; see
[Resource limits](configuration.md#resource-limits). Marigold does not
restrict outbound network access: both platform networks are Docker
bridges. To restrict it, use:

- a security group, network ACL or host firewall, with exceptions for
  model downloads and object storage
- private endpoints for object storage and the database (AWS VPC
  endpoints, Azure Private Link)
- Docker's `DOCKER-USER` iptables chain, for container traffic only

`[network] bind` controls inbound access: `127.0.0.1` (default) accepts
connections from the host only, and `0.0.0.0` from any host.

## Air gaps

1. Copy the container images to an internal registry.
2. Populate the model caches.
3. Block outbound access.

Workers make no outbound connections.

## Support

Bay Information Systems provides application development, internal
registries and mirrors, and deployment on your own servers or cloud
account. See [Services](https://marigold.run/services.html).
