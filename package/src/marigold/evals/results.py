"""What is stored of an application's evaluations, for a reader.

Each case has a folder named by its key:

    rows.jsonl   a line for each row that was answered
    state.json   how far it has come, until every row is answered
    run.json     the case and its summary, once every row is answered

The runner writes them in the container, and the CLI reads them on the
host. Nothing here needs the platform.
"""

import csv
import fcntl
import json
import os

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

# A case is one of these. The runner holds a case's folder while it runs
# it, so one that is unfinished and not held was stopped. FAILED went
# through every row, and some gave an error: they are tried again by the
# next evaluation.
FINISHED, FAILED, RUNNING, STOPPED, WAITING = "finished", "failed", "running", "stopped", "not started"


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
        """{message: how many rows have it}"""
        return Counter(row["error"] for row in self.rows if row["error"] is not None)


def held(folder: Path) -> bool:
    """Whether an evaluation is running this case now."""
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
                pass            # the line being written now, or when it stopped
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
    """Every case in an application's results folder, the oldest first."""
    if not results.is_dir():
        return []

    folders = [path for path in results.iterdir() if path.is_dir() and path.name != "data"]
    runs = [run for folder in folders if (run := read_run(folder))]
    return sorted(runs, key=lambda run: (run.case.get("started_at") or "", run.key))


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

def as_document(application: str, runs: list[Run]) -> dict:
    """Everything that is stored, with each run's rows in it."""
    return {
        "application": application,
        "runs": [
            {
                **run.case, "key": run.key, "state": run.state,
                # Where the file was in the container says nothing elsewhere.
                "dataset": {k: v for k, v in run.case.get("dataset", {}).items() if k != "path"},
                "rows": run.rows,
            }
            for run in runs
        ],
    }


def as_cell(value) -> object:
    return value if value is None or isinstance(value, (str, int, float)) else json.dumps(value, ensure_ascii=False)


def write_csv(runs: list[Run], file: TextIO) -> None:
    """A line for each row. A column with a dot in its name is a part of
    the JSON field before the dot, so that an alias, an input and a score
    of one name stay apart."""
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
