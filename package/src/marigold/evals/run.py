"""Run execution.

Steps:

    fetch     download the dataset file
    load      yield Documents and Rows
    prepare   load Documents into the application
    submit    send a Row and return the output
    score     return scores for an output
    log       receive the record of each row

A function of the same name in evals/evaluate.py overrides a step.
Arguments are injected by parameter name; see VALUES.

Results are stored in a folder named by run key. Finished runs are read
from storage, interrupted runs resume and failed rows are retried. See
results.py for the file layout.
"""

import contextlib
import csv
import fcntl
import importlib.util
import inspect
import json
import os
import statistics
import sys
import time
import traceback
import zipfile

from datetime import datetime, timezone
from pathlib import Path

import httpx

from marigold.evals.application import Application, RequestFailed, SetupError
from marigold.evals.fetch import ask
from marigold.evals.loaders import LOADERS
from marigold.evals.plan import sha256_of
from marigold.evals.records import Document, Row
from marigold.evals.results import WAITING, read_rows
from marigold.evals.scoring import find_score

VALUES = {
    "target": "fetch: where to put the file",
    "dataset": "the dataset's entry in data.toml, with path as the file on disk",
    "models": "the model for each alias, {alias: name}",
    "application": "the application: call(operation, **fields), model(type, name, **fields)",
    "key": "what names this case: the hash of the host, the application, the data and the models",
    "documents": "prepare: the dataset's Documents, as an iterator",
    "prepared": "submit: what prepare gave",
    "row": "submit and score: the Row",
    "output": "score: what submit returned, or the part of it that `output` names",
    "record": "log: the row's record, as it is in rows.jsonl",
}


# ---------------------------------------------------------------------------
# The steps
# ---------------------------------------------------------------------------

def fetch(dataset, target, application):
    ask(application.client, dataset["url"], dataset["sha256"], target)
    return target


def load(dataset):
    if dataset["format"] not in LOADERS:
        raise SetupError(
            f"no format '{dataset['format']}'; there are: {', '.join(LOADERS)}. "
            "A load function in evals/evaluate.py can read any other"
        )
    return LOADERS[dataset["format"]](dataset)


def prepare(documents, dataset):
    """Reject datasets with Documents.

    An override returns fields to add to every row, for example a collection
    name. A generator may yield them; code after the yield runs as cleanup.
    """
    if next(documents, None) is not None:
        raise SetupError(
            f"{dataset['name']} has documents to give the application first. "
            "Define prepare in evals/evaluate.py to store them"
        )


def submit(row, models, application, prepared, case):
    """Invoke the operation with the row's fields and one field per alias."""
    fields = {**(prepared or {}), **row.input}

    if case["operation"]:
        taken = application.accepts(case["operation"])
        fields.update((alias, name) for alias, name in models.items() if alias in taken)
        return application.call(case["operation"], **fields)

    if len(models) != 1:
        raise SetupError(
            f"a row goes to one model, and there are aliases for {', '.join(models)}. "
            "Define submit in evals/evaluate.py to use them together"
        )
    (alias,) = models
    return application.model(case["types"][alias], models[alias], **fields)


def score(output, row, dataset):
    return {name: find_score(name)(output, row.expected) for name in dataset["score"]}


def log(record):
    pass


STEPS = {f.__name__: f for f in (fetch, load, prepare, submit, score, log)}


def steps(folder: Path) -> dict:
    """Return the default steps, updated with overrides from evaluate.py."""
    path = folder / "evaluate.py"

    if not path.exists():
        return dict(STEPS)

    sys.path.insert(0, str(folder))     # allow imports from evals/
    spec = importlib.util.spec_from_file_location("evaluate", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["evaluate"] = module
    spec.loader.exec_module(module)

    own = {name: getattr(module, name) for name in STEPS if inspect.isfunction(getattr(module, name, None))}

    for name, function in own.items():
        if unknown := set(inspect.signature(function).parameters) - set(VALUES):
            raise SetupError(
                f"evaluate.py: {name} asks for {', '.join(sorted(unknown))}; there are: {', '.join(VALUES)}"
            )
    return {**STEPS, **own}


def run_step(function, values: dict):
    """Call a step with arguments selected by parameter name."""
    names = inspect.signature(function).parameters

    if absent := [name for name in names if name not in values]:
        raise SetupError(f"{function.__name__} has no {', '.join(absent)} at this step")
    return function(**{name: values[name] for name in names})


# ---------------------------------------------------------------------------
# One case
# ---------------------------------------------------------------------------

def part(value, path: str | None):
    """Select part of a response by path, for example "items.id" or "choices.0.content"."""
    for step in path.split(".") if path else []:
        if isinstance(value, list) and not step.isdigit():
            value = [item[step] for item in value]
        else:
            value = value[int(step) if isinstance(value, list) else step]
    return value


def earlier_rows(path: Path) -> dict[str, dict]:
    """Return the successful rows of an interrupted run."""
    return {record["id"]: record for record in read_rows(path) if record["error"] is None}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_whole(path: Path, content: dict) -> None:
    """Write a JSON file atomically."""
    part = path.with_suffix(".part")
    part.write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")
    part.rename(path)


class State:
    """Progress of a run, stored in state.json."""

    def __init__(self, case: dict, folder: Path):
        self.path = folder / "state.json"
        earlier = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        self.content = {**case, "total": earlier.get("total"), "started_at": earlier.get("started_at")}

    def write(self, stage: str, **more) -> None:
        """Store the stage: WAITING, fetching, preparing, answering or done."""
        self.content = {**self.content, "problem": None, **more, "stage": stage, "stage_at": now()}
        write_whole(self.path, self.content)


def data_file(dataset: dict, own_steps: dict, kept: Path, values: dict) -> str:
    """Return the path of a dataset file. Fetch it when absent and verify its sha256."""
    if dataset["path"]:
        return dataset["path"]

    file = target = kept / dataset["sha256"]
    placed = target.exists()

    if not placed:
        try:
            file = Path(run_step(own_steps["fetch"], {**values, "target": target}))
        except SetupError as e:
            about = [f"{key}: {dataset[key]}" for key in ("description", "notes") if dataset.get(key)]
            raise SetupError("\n".join([
                f"{dataset['name']}: {e}", *about,
                "The same file from anywhere else will do. Put it in the "
                f"results folder as {kept.name}/{dataset['sha256']}",
            ])) from None

    if (found := sha256_of(file)) != dataset["sha256"]:
        if file == target and not placed:
            target.unlink()
        raise SetupError(f"{dataset['name']}: the file has sha256 {found}, and data.toml says {dataset['sha256']}")

    return str(file)


def check(case: dict, own_steps: dict, application: Application):
    """Reject configurations with no scores, or with aliases the operation ignores."""
    dataset = case["dataset"]

    if own_steps["score"] is score:
        if not dataset["score"]:
            raise SetupError(f"{dataset['name']} names no score, and evaluate.py defines none")
        for name in dataset["score"]:
            find_score(name)

    if case["operation"] and own_steps["submit"] is submit and own_steps["prepare"] is prepare:
        if ignored := sorted(set(case["models"]) - application.accepts(case["operation"])):
            raise SetupError(
                f"{case['operation']} has no field for the alias {', '.join(ignored)}, so the application "
                "would use the same model each time. Name the alias as the field is named, or give "
                "the model to the application in prepare or submit, in evals/evaluate.py"
            )


def run_case(case: dict, own_steps: dict, application: Application, results: Path) -> dict:
    """Execute a run, or read a finished one. Return its summary."""
    folder = results / case["key"]
    finished = folder / "run.json"

    if finished.exists():
        return {**json.loads(finished.read_text())["summary"], "stored": True}

    folder.mkdir(parents=True, exist_ok=True)

    with alone(folder):
        state = State(case, folder)

        try:
            check(case, own_steps, application)
            summary = run_rows(case, own_steps, application, results, state)
        except Exception as e:
            state.write(state.content["stage"], problem=str(e) or type(e).__name__)
            raise

        if summary["errors"]:
            state.write("done")
        else:
            write_whole(finished, {
                **case, "total": summary["rows"], "summary": summary,
                "started_at": state.content["started_at"], "finished_at": now(),
            })
            state.path.unlink()

    return {**summary, "stored": False}


@contextlib.contextmanager
def alone(folder: Path):
    """Lock a run's folder. Raise SetupError when it is already locked.

    Concurrent runs with one key would overwrite rows and application data.
    """
    handle = os.open(folder, os.O_RDONLY)

    try:
        for attempt in range(10):
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:     # brief lock from `evals status`
                time.sleep(0.1)
        else:
            raise SetupError("another evaluation is running this one")
        yield
    finally:
        os.close(handle)


def run_rows(case: dict, own_steps: dict, application: Application, results: Path, state: State) -> dict:
    """Submit and score every row. Return the summary."""
    rows_file = results / case["key"] / "rows.jsonl"
    dataset = dict(case["dataset"])
    values = {"dataset": dataset, "models": case["models"], "application": application, "key": case["key"], "case": case}
    state.write("fetching", started_at=state.content["started_at"] or now())
    dataset["path"] = data_file(dataset, own_steps, results / "data", values)

    def records(kind):
        return (r for r in run_step(own_steps["load"], values) if isinstance(r, kind))

    total = sum(1 for _ in records(Row))
    state.write("preparing", total=min(total, dataset["limit"] or total))
    done = earlier_rows(rows_file)
    started = time.monotonic()

    # A generator resumes after the last row for cleanup.
    preparing = run_step(own_steps["prepare"], {**values, "documents": records(Document)})
    generator = preparing if inspect.isgenerator(preparing) else None
    values["prepared"] = next(generator, None) if generator else preparing
    prepare_seconds = time.monotonic() - started

    answered = []
    state.write("answering")

    try:
        with open(rows_file, "w", encoding="utf-8") as f:
            for record in done.values():        # preserve completed rows
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()

            seen = set()

            for number, row in enumerate(records(Row), 1):
                if dataset["limit"] and number > dataset["limit"]:
                    break
                if row.id in seen:
                    raise SetupError(f"{dataset['name']} has two rows with the id {row.id}")
                seen.add(row.id)

                if row.id in done:
                    answered.append(done[row.id])
                    continue

                record = run_row(row, case, own_steps, values)
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                f.flush()
                run_step(own_steps["log"], {**values, "record": record})
                answered.append(record)
                progress(number, answered)
    finally:
        if generator:
            next(generator, None)

    if not answered:
        raise SetupError(f"{dataset['name']} has no rows")

    return summarise(answered, prepare_seconds)


def run_row(row: Row, case: dict, own_steps: dict, values: dict) -> dict:
    record = {
        "id": row.id, "input": row.input, "expected": row.expected,
        "output": None, "scores": {}, "seconds": None, "usage": None, "error": None,
    }
    started = time.monotonic()

    try:
        answer = run_step(own_steps["submit"], {**values, "row": row})
        record["seconds"] = round(time.monotonic() - started, 4)

        # Usage is available from models only. Applications do not report it.
        if not case["operation"] and isinstance(answer, dict):
            record["usage"] = answer.get("usage")

        try:
            record["output"] = part(answer, case["output"])
        except (KeyError, IndexError, TypeError, ValueError):
            raise SetupError(
                f"output = \"{case['output']}\" is not in the answer: {json.dumps(answer)[:300]}"
            ) from None

        record["scores"] = {
            name: float(value)
            for name, value in run_step(
                own_steps["score"], {**values, "row": row, "output": record["output"]}
            ).items()
        }
        json.dumps(record["output"])
    except SetupError:
        raise
    except Exception as e:      # record per row and continue
        record["error"] = f"{type(e).__name__}: {e}"
        record["output"] = None
        record["scores"] = {}

    return record


def summarise(records: list[dict], prepare_seconds: float) -> dict:
    """Return mean scores and timings. Failed rows score 0."""
    names = list(dict.fromkeys(name for record in records for name in record["scores"]))
    times = [record["seconds"] for record in records if record["error"] is None]
    inference = [r["usage"]["inference"] for r in records if (r["usage"] or {}).get("inference") is not None]

    return {
        "rows": len(records),
        "errors": sum(record["error"] is not None for record in records),
        "scores": {name: sum(r["scores"].get(name, 0.0) for r in records) / len(records) for name in names},
        "median_seconds": statistics.median(times) if times else None,
        "median_inference_ms": statistics.median(inference) if inference else None,
        "prepare_seconds": round(prepare_seconds, 3),
    }


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def progress(number: int, results: list[dict]):
    if sys.stderr.isatty():
        failed = sum(r["error"] is not None for r in results)
        print(f"\r  row {number}, {failed} failed", end="", file=sys.stderr, flush=True)


def table(cases: list[dict]) -> list[list[str]]:
    """Return the result table of a dataset, sorted by its first score.

    Inference time is taken from model usage, which is stored with each
    output. Application response time is excluded: stored outputs distort it.
    """
    aliases = list(cases[0]["models"])
    names = list(dict.fromkeys(name for case in cases for name in case["summary"]["scores"]))
    ranked = sorted(cases, key=lambda c: [-c["summary"]["scores"].get(n, 0.0) for n in names])
    timed = any(case["summary"]["median_inference_ms"] is not None for case in cases)
    rows = [[*aliases, *names, *(["inference ms"] if timed else []), "errors", "results"]]

    for case in ranked:
        summary = case["summary"]
        inference = summary["median_inference_ms"]
        rows.append([
            *(case["models"][alias] for alias in aliases),
            *(f"{summary['scores'].get(name, 0.0):.3f}" for name in names),
            *(["-" if inference is None else f"{inference:.0f}"] if timed else []),
            f"{summary['errors']}/{summary['rows']}",
            case["key"][:12],
        ])
    return rows


def show(title: str, rows: list[list[str]]):
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    print(f"\n{title}\n")
    for row in rows:
        print("  " + "  ".join(value.ljust(width) for value, width in zip(row, widths)).rstrip())


def run(cases: list[dict], name: str, platform: str, evals: Path, results: Path) -> int:
    """Execute every run and print a table per dataset. Return the exit status.

    A run that ends with an error is reported, and the next one starts.
    """
    own_steps = steps(evals)

    for case in cases:
        folder = results / case["key"]

        if not (folder / "run.json").exists() and not (folder / "state.json").exists():
            folder.mkdir(parents=True, exist_ok=True)
            State(case, folder).write(WAITING)

    for number, case in enumerate(cases, 1):
        application = Application(platform, name, case["key"])
        models = ", ".join(f"{alias}={model}" for alias, model in case["models"].items())
        print(f"[{number}/{len(cases)}] {case['dataset']['name']}  {models}", file=sys.stderr, flush=True)

        try:
            case["summary"] = run_case(case, own_steps, application, results)
        except Exception as e:
            if not isinstance(e, (SetupError, RequestFailed, httpx.HTTPError, zipfile.BadZipFile)):
                traceback.print_exc()

            case["problem"] = str(e) or type(e).__name__
            print(f"  ended: {case['problem']}", file=sys.stderr, flush=True)
            continue

        if sys.stderr.isatty():
            print("\r", end="", file=sys.stderr)
        if case["summary"]["stored"]:
            print("  nothing has changed: read from the stored results", file=sys.stderr)

    with open(results / "summary.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        done = [case for case in cases if "summary" in case]

        for dataset in dict.fromkeys(case["dataset"]["name"] for case in done):
            rows = table([case for case in done if case["dataset"]["name"] == dataset])
            show(dataset, rows)
            writer.writerows([["dataset", *rows[0]], *([dataset, *row] for row in rows[1:])])

    if ended := [case for case in cases if "problem" in case]:
        print(f"\n{len(ended)} evaluation(s) ended with an error:", file=sys.stderr)
        for case in ended:
            print(f"  {case['key'][:12]}  {case['dataset']['name']}  {' '.join(case['models'].values())}", file=sys.stderr)
        print(f"marigold application evals status {name} shows the errors. Evaluate again to resume", file=sys.stderr)

    return 1 if ended or any(case["summary"]["errors"] for case in done) else 0
