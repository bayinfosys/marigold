"""Carry out the cases of a plan, each one dataset with one combination of
models. A case goes through six steps:

    fetch     returns the dataset's file, when data.toml gives a url
    load      yields the dataset's Documents and Rows
    prepare   gives the application the Documents
    submit    sends one Row to the application, and returns its output
    score     compares an output with what was expected
    log       is given each row's record

Each has a default below, which works for every dataset and application.
A function of the same name in the application's evals/evaluate.py takes
its place. As with pytest's fixtures, a function names the values it
wants as its parameters; VALUES lists them.

A case's results are in a folder named by the case's key: rows.jsonl, a
line per row, state.json while it is unfinished, and run.json once every
row has been answered. A finished case is read and not run again. An
unfinished one resumes. results.py reads them.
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

from datetime import datetime, timezone
from pathlib import Path

from marigold.evals.application import Application, SetupError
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
    """Nothing, for a dataset without Documents.

    An application that needs them defines this. What it returns is
    added to the fields of every row, such as the name of the collection
    the documents went in. It may yield that in place of returning it:
    what follows the yield runs once the rows are done.
    """
    if next(documents, None) is not None:
        raise SetupError(
            f"{dataset['name']} has documents to give the application first. "
            "Define prepare in evals/evaluate.py to store them"
        )


def submit(row, models, application, prepared, case):
    """Call the operation with the row's fields and the models, each model
    in the field that has the name of its alias."""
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
    """The default steps, with those of the application's evals folder in
    their place."""
    path = folder / "evaluate.py"

    if not path.exists():
        return dict(STEPS)

    sys.path.insert(0, str(folder))     # evaluate.py can import what is beside it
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
    """Call a step with the values its parameters name."""
    names = inspect.signature(function).parameters

    if absent := [name for name in names if name not in values]:
        raise SetupError(f"{function.__name__} has no {', '.join(absent)} at this step")
    return function(**{name: values[name] for name in names})


# ---------------------------------------------------------------------------
# One case
# ---------------------------------------------------------------------------

def part(value, path: str | None):
    """The part of an answer that a path names: "items.id" is the id of
    every item, "choices.0.content" the first choice's content."""
    for step in path.split(".") if path else []:
        if isinstance(value, list) and not step.isdigit():
            value = [item[step] for item in value]
        else:
            value = value[int(step) if isinstance(value, list) else step]
    return value


def earlier_rows(path: Path) -> dict[str, dict]:
    """What an interrupted run left. Rows that failed are tried again."""
    return {record["id"]: record for record in read_rows(path) if record["error"] is None}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_whole(path: Path, content: dict) -> None:
    """So that a reader never finds half of it."""
    part = path.with_suffix(".part")
    part.write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")
    part.rename(path)


class State:
    """How far a case has come, kept in its state.json for others to read."""

    def __init__(self, case: dict, folder: Path):
        self.path = folder / "state.json"
        earlier = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        self.content = {**case, "total": earlier.get("total"), "started_at": earlier.get("started_at")}

    def write(self, stage: str, **more) -> None:
        """stage is WAITING, fetching, preparing, answering or done."""
        self.content = {**self.content, "problem": None, **more, "stage": stage, "stage_at": now()}
        write_whole(self.path, self.content)


def data_file(dataset: dict, own_steps: dict, kept: Path, values: dict) -> str:
    """Where a dataset's file is, fetched if it is not there yet. It is
    kept by its sha256, so it may also be put there by hand."""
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
    """Refuse what would run and mean nothing."""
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
    """Run one case, or read it when it is finished. Returns its summary."""
    folder = results / case["key"]
    finished = folder / "run.json"

    if finished.exists():
        return {**json.loads(finished.read_text())["summary"], "stored": True}

    folder.mkdir(parents=True, exist_ok=True)

    with alone(folder):
        state = State(case, folder)

        try:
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
    """Hold a case's folder. Two evaluations with the same key would write
    the same rows, and what prepare stores under the key they would
    replace and delete for each other. The hold ends with the process."""
    handle = os.open(folder, os.O_RDONLY)

    try:
        for attempt in range(10):
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:     # `evals status` holds it for an instant
                time.sleep(0.1)
        else:
            raise SetupError("another evaluation is running this one")
        yield
    finally:
        os.close(handle)


def run_rows(case: dict, own_steps: dict, application: Application, results: Path, state: State) -> dict:
    """Answer and score every row of a case. Returns the summary."""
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

    # prepare may be a generator, whose code after the yield tidies up.
    preparing = run_step(own_steps["prepare"], {**values, "documents": records(Document)})
    generator = preparing if inspect.isgenerator(preparing) else None
    values["prepared"] = next(generator, None) if generator else preparing
    prepare_seconds = time.monotonic() - started

    answered = []
    state.write("answering")

    try:
        with open(rows_file, "w", encoding="utf-8") as f:
            for record in done.values():        # kept, should this stop again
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

        # A model says what it used. An application's own answer does not
        # cover the calls it made, so its usage is unknown.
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
    except Exception as e:      # one row's trouble, whatever code it is in
        record["error"] = f"{type(e).__name__}: {e}"
        record["output"] = None
        record["scores"] = {}

    return record


def summarise(records: list[dict], prepare_seconds: float) -> dict:
    """Means over the rows. A row that failed scores 0."""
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
    """One dataset's cases, the best first by its first score.

    The time shown is the model's own, from the usage kept with each
    output, so it holds when the output was stored earlier. How long an
    application took is in the results, and does not compare: a stored
    output answers the next combination that asks a model the same.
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
    """Run every case, print a table for each dataset, and return the
    exit code."""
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

        check(case, own_steps, application)
        case["summary"] = run_case(case, own_steps, application, results)

        if sys.stderr.isatty():
            print("\r", end="", file=sys.stderr)
        if case["summary"]["stored"]:
            print("  nothing has changed: read from the stored results", file=sys.stderr)

    with open(results / "summary.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        for dataset in dict.fromkeys(case["dataset"]["name"] for case in cases):
            rows = table([case for case in cases if case["dataset"]["name"] == dataset])
            show(dataset, rows)
            writer.writerows([["dataset", *rows[0]], *([dataset, *row] for row in rows[1:])])

    return 1 if any(case["summary"]["errors"] for case in cases) else 0
