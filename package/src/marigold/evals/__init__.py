"""Evals: an application as a function of its models and its data.

An evaluation fixes the data and tries every combination of models. It
runs in a container of its own, from the marigold-evals image, and calls
the application as any other program does.

    python -m marigold.evals [options]

is the whole of it. The container is given:

    /application    marigold.toml, the models.yaml files and evals/ of the
                    application, read-only
    /results        where results are kept, and the one place it writes
    MARIGOLD_API_BASE, MARIGOLD_APPLICATION_NAME and
    MARIGOLD_APPLICATION_DIGEST

The options are those of `marigold application evaluate`, with the files
that the user adds as they are named in the container.

It exits 0 when every row was answered, and 1 otherwise.
"""

from marigold.evals.records import Document, Row

__all__ = ["Document", "Row"]
