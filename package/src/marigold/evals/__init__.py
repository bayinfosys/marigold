"""Evaluate an application on datasets with reference answers.

Synopsis:

    python -m marigold.evals [options]

Runs in the marigold-evals container and calls the application over
HTTP. Options are those of `marigold application evaluate`, with
container paths.

Mounts:

    /application    marigold.toml, models.yaml files and evals/; read-only
    /added          files from --add-data and --add-models; read-only
    /results        results; read-write

Environment:

    MARIGOLD_API_BASE             platform address
    MARIGOLD_APPLICATION_NAME     application name
    MARIGOLD_APPLICATION_DIGEST   application digest

Exit status: 0 when every row succeeded, otherwise 1.
"""

from marigold.evals.records import Document, Row

__all__ = ["Document", "Row"]
