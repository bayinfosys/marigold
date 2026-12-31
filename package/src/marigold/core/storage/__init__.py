"""Binary object storage.

Objects are addressed by key, a relative path such as
"outputs/txt2img/<id>_image.png". Configuration is read from the
environment.

    MARIGOLD_STORAGE           fs (default) | s3
    MARIGOLD_STORAGE_ROOT      fs: root directory (default /data)
    MARIGOLD_STORAGE_BUCKET    s3: existing bucket
    MARIGOLD_STORAGE_ENDPOINT  s3: endpoint URL (default: AWS S3)

s3 credentials and region are resolved by boto3.
"""

import os
from functools import lru_cache

from marigold.core.storage.base import (
    InvalidKey, ObjectNotFound, ObjectStat, SavedObject, Storage, StorageError,
)

__all__ = [
    "get_storage", "Storage", "SavedObject", "ObjectStat",
    "StorageError", "ObjectNotFound", "InvalidKey",
]


@lru_cache(maxsize=1)
def get_storage() -> Storage:
    backend = os.environ.get("MARIGOLD_STORAGE", "fs")

    if backend == "fs":
        from marigold.core.storage.fs import FilesystemStorage
        return FilesystemStorage(os.environ.get("MARIGOLD_STORAGE_ROOT", "/data"))

    if backend == "s3":
        from marigold.core.storage.s3 import S3Storage   # boto3 is imported only here
        return S3Storage(
            bucket=os.environ.get("MARIGOLD_STORAGE_BUCKET", ""),
            endpoint_url=os.environ.get("MARIGOLD_STORAGE_ENDPOINT") or None,
        )

    raise StorageError(f"unknown MARIGOLD_STORAGE backend: {backend}")
