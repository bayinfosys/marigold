"""Evals: an application as a function of its models and its data.

An evaluation fixes the data and tries every combination of models. The
CLI plans it (marigold.cli.evals); run.py carries the plan out in a
container beside the application.

This package is mounted into that container, whose image holds Python
and httpx alone. It imports those, itself, and nothing else of marigold.
"""

from marigold.evals.records import Document, Row

__all__ = ["Document", "Row"]
