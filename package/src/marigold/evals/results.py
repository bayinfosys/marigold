"""Read and export stored evaluation results.

Files in each run's folder:

    rows.jsonl   one record per row
    state.json   configuration and progress of an unfinished run
    run.json     configuration and summary of a finished run

Used by the CLI on the host and by the API. Requires no running
platform.
"""

import csv
import fcntl
import json
import os

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

# Run states. An unfinished run that is not locked was interrupted.
# FAILED: every row was attempted and at least one returned an error.
FINISHED, FAILED, RUNNING, STOPPED, WAITING = "finished", "failed", "running", "stopped", "not started"


# Distinct error messages reported for a run.
MAX_ERRORS = 5

# Version of the export document.
SCHEMA = "marigold-evals/1"


@dataclass
class Run:
    key: str
    state: str
    case: dict = field(default_factory=dict)
    rows: list[dict] = field(default_factory=list)

    @property
    def total(self) -> int | None:
        return self.case.get("total") or self.case.get("summary", {}).get("rows")

    @property
    def failed(self) -> int:
        return sum(row["error"] is not None for row in self.rows)

    @property
    def errors(self) -> Counter:
        """Number of rows for each distinct error message."""
        return Counter(row["error"] for row in self.rows if row["error"] is not None)


def held(folder: Path) -> bool:
    """Return True if the run is locked by an active evaluation."""
    handle = os.open(folder, os.O_RDONLY)

    try:
        fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(handle)


def read_rows(path: Path) -> list[dict]:
    rows = []

    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass            # incomplete last line
    return rows


def read_run(folder: Path) -> Run | None:
    finished, state = folder / "run.json", folder / "state.json"

    if finished.exists():
        case = json.loads(finished.read_text(encoding="utf-8"))
        return Run(folder.name, FINISHED, case, read_rows(folder / "rows.jsonl"))

    if not state.exists() and not (folder / "rows.jsonl").exists():
        return None

    case = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
    stage = case.get("stage")
    now = RUNNING if held(folder) else {WAITING: WAITING, "done": FAILED}.get(stage, STOPPED)
    return Run(folder.name, now, case, read_rows(folder / "rows.jsonl"))


def read_runs(results: Path) -> list[Run]:
    """Return the runs in a results folder, ordered by start time."""
    if not results.is_dir():
        return []

    folders = [path for path in results.iterdir() if path.is_dir() and path.name != "data"]
    runs = [run for folder in folders if (run := read_run(folder))]
    return sorted(runs, key=lambda run: (run.case.get("started_at") or "", run.key))


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

def as_status(run: Run) -> dict:
    """Return the progress and failures of one run."""
    case = run.case

    return {
        "key": run.key,
        "state": run.state,
        "stage": case.get("stage") if run.state in (RUNNING, STOPPED) else None,
        "stage_at": case.get("stage_at"),
        "started_at": case.get("started_at"),
        "finished_at": case.get("finished_at"),
        "dataset": case.get("dataset", {}).get("name"),
        "limit": case.get("dataset", {}).get("limit"),
        "models": case.get("models", {}),
        "rows": len(run.rows),
        "total": run.total,
        "failed": run.failed,
        "errors": [{"message": message, "rows": rows} for message, rows in run.errors.most_common(MAX_ERRORS)],
        "problem": case.get("problem"),
    }


def present(value):
    """Remove null fields from nested dictionaries."""
    if isinstance(value, dict):
        return {key: present(item) for key, item in value.items() if item is not None}
    return value


def as_run(run: Run) -> dict:
    """Return one run as an export record, rows included."""
    case = run.case
    dataset = case.get("dataset", {})
    models, types = case.get("models", {}), case.get("types", {})
    request = present({"operation": case.get("operation"), "output_path": case.get("output")})

    return {
        **present({
            "key": run.key,
            "state": run.state,
            "started_at": case.get("started_at"),
            "finished_at": case.get("finished_at"),
            "application_digest": case.get("application"),
            "dataset": {
                key: dataset.get(key) for key in (
                    "name", "sha256", "url", "licence", "description", "notes", "format", "split", "limit",
                )
            },
            "models": {alias: {"type": types.get(alias), "name": name} for alias, name in models.items()},
            "request": request or None,
            "host": case.get("host"),
            "problem": case.get("problem"),
            "summary": case.get("summary"),
        }),
        "rows": run.rows,
    }


def as_document(application: str, runs: list[Run]) -> dict:
    """Return the export document. SCHEMA changes with its structure."""
    return {
        "schema": SCHEMA,
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "application": application,
        "runs": [as_run(run) for run in runs],
    }


def as_cell(value) -> object:
    return value if value is None or isinstance(value, (str, int, float)) else json.dumps(value, ensure_ascii=False)


def write_csv(runs: list[Run], file: TextIO) -> None:
    """Write one line per row.

    Columns of nested fields are prefixed: models., input., scores.
    """
    parts: dict[str, list[str]] = {"models": [], "input": [], "scores": []}
    lines = []

    for run in runs:
        dataset = run.case.get("dataset", {})

        for row in run.rows:
            line = {
                "run": run.key[:12], "state": run.state, "finished_at": run.case.get("finished_at"),
                "dataset": dataset.get("name"), "limit": dataset.get("limit"),
                "id": row["id"], "expected": row["expected"], "output": row["output"],
                "seconds": row["seconds"], "error": row["error"],
            }
            for part, values in (("models", run.case.get("models", {})), ("input", row["input"]), ("scores", row["scores"])):
                for name, value in values.items():
                    line[f"{part}.{name}"] = value
                    if name not in parts[part]:
                        parts[part].append(name)
            lines.append({name: as_cell(value) for name, value in line.items()})

    named = {part: [f"{part}.{name}" for name in names] for part, names in parts.items()}
    writer = csv.DictWriter(file, [
        "run", "state", "finished_at", "dataset", "limit", *named["models"],
        "id", *named["input"], *named["scores"], "expected", "output", "seconds", "error",
    ], lineterminator="\n")
    writer.writeheader()
    writer.writerows(lines)
