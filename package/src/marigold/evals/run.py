"""Run execution.

A run evaluates one model on one dataset. It has two parts:

    send       submit one request per Row and Document to the model's queue
    collect    read the results, score each Row and store the run

send() stores the message IDs and returns. A later evaluation collects.

Steps:

    fetch      download the dataset file
    load       yield Documents and Rows
    request    return the request fields of a Document or Row
    outputs    yield the output of each Row, from the models' results
    score      return scores for an output

A function of the same name in evals/evaluate.py overrides a step.
Arguments are injected by parameter name; see VALUES.

Results are stored in a folder named by run key. See results.py for the
file layout.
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

from marigold.evals.client import Lost, Pending, Platform, RequestFailed, SetupError, parallel
from marigold.evals.fetch import ask
from marigold.evals.loaders import LOADERS
from marigold.evals.plan import sha256_of
from marigold.evals.records import Document, Row
from marigold.evals.results import QUEUED, WAITING, read_rows
from marigold.evals.scoring import cut_off, find_score

VALUES = {
    "target": "fetch: path of the file to store",
    "dataset": "the dataset's entry in data.toml, with path as the file on disk",
    "model": "the model's {type, name}",
    "client": "httpx.Client with the platform's address",
    "record": "request: a Document or Row",
    "rows": "outputs: list of (Row, result)",
    "documents": "outputs: list of Documents",
    "results": "outputs: iterator over the results of the Documents, in the same order",
    "row": "score: the Row",
    "output": "score: the Row's output",
}

EMBEDDINGS = {"text-embedding"}


# ---------------------------------------------------------------------------
# The steps
# ---------------------------------------------------------------------------

def fetch(dataset, target, client):
    ask(client, dataset["url"], dataset["sha256"], target)
    return target


def load(dataset):
    if dataset["format"] not in LOADERS:
        raise SetupError(
            f"no format '{dataset['format']}'; there are: {', '.join(LOADERS)}. "
            "A load function in evals/evaluate.py can read any other"
        )
    return LOADERS[dataset["format"]](dataset)


def request(record, model):
    """Return the request fields, or None to omit a Document.

    text-embedding takes the title and the text, separated by a space.
    instruct takes the prompt as one user message.
    """
    fields = dict(record.data if isinstance(record, Document) else record.input)

    if model["type"] in EMBEDDINGS and "input" not in fields:
        text = " ".join(filter(None, [fields.get("title"), fields.get("text")])).strip()
        return {"input": text} if text else None

    if model["type"] == "instruct" and "prompt" in fields:
        fields["messages"] = [{"role": "user", "content": fields.pop("prompt")}]
    return fields


def outputs(rows, documents, results, dataset, model):
    """Yield one output per Row.

    Without Documents: the result, or the part of it that `output` names.
    With Documents: the ids of the nearest Documents, by embedding.
    """
    if not documents:
        for _, result in rows:
            yield part(result, dataset["output"])
        return

    from marigold.evals.ranking import nearest

    yield from nearest(
        [result["embedding"] for _, result in rows], (result["embedding"] for result in results),
        [document.id for document in documents], cut_off(dataset["score"]),
    )


def score(output, row, dataset):
    return {name: find_score(name)(output, row.expected) for name in dataset["score"]}


STEPS = {f.__name__: f for f in (fetch, load, request, outputs, score)}


def steps(folder: Path) -> dict:
    """Return the default steps, updated with overrides from evaluate.py."""
    path = folder / "evaluate.py"

    if not path.exists():
        return dict(STEPS)

    # Allow imports from evals/ and from the application. Installed packages
    # have precedence over the application's modules.
    sys.path.insert(0, str(folder))
    sys.path.append(str(folder.parent))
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
# One run
# ---------------------------------------------------------------------------

def part(value, path: str | None):
    """Select part of a result by path, for example "label" or "choices.0.content"."""
    try:
        for step in path.split(".") if path else []:
            value = value[int(step) if isinstance(value, list) else step]
    except (KeyError, IndexError, TypeError, ValueError):
        raise SetupError(f'output = "{path}" is not in the result: {json.dumps(value)[:300]}') from None
    return value


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_whole(path: Path, content: str) -> None:
    """Write a file atomically."""
    part = path.with_suffix(".part")
    part.write_text(content, encoding="utf-8")
    part.rename(path)


def as_lines(records: list[dict]) -> str:
    return "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)


class State:
    """Progress of a run, stored in state.json."""

    def __init__(self, case: dict, folder: Path):
        self.path = folder / "state.json"
        earlier = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        self.content = {
            **case, "stage": earlier.get("stage", WAITING),
            "total": earlier.get("total"), "started_at": earlier.get("started_at"),
        }

    def write(self, stage: str, **more) -> None:
        """Store the stage: WAITING, fetching, sending, QUEUED, scoring or done."""
        self.content = {**self.content, "problem": None, **more, "stage": stage, "stage_at": now()}
        write_whole(self.path, json.dumps(self.content, indent=2, ensure_ascii=False))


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


def check(case: dict, own_steps: dict) -> None:
    """Reject a dataset without scores."""
    dataset = case["dataset"]

    if own_steps["score"] is score:
        if not dataset["score"]:
            raise SetupError(f"{dataset['name']} names no score, and evaluate.py defines none")
        for name in dataset["score"]:
            find_score(name)


def read_records(own_steps: dict, values: dict) -> tuple[list[Row], list[Document]]:
    """Return the dataset's Rows, up to its limit, and its Documents."""
    dataset, rows, documents = values["dataset"], [], []

    for record in run_step(own_steps["load"], values):
        (rows if isinstance(record, Row) else documents).append(record)

    rows = rows[:dataset["limit"]]

    for kind, records in (("rows", rows), ("documents", documents)):
        if len({record.id for record in records}) != len(records):
            raise SetupError(f"{dataset['name']} has two {kind} with the same id")
    if not rows:
        raise SetupError(f"{dataset['name']} has no rows")
    if documents and own_steps["outputs"] is outputs and values["model"]["type"] not in EMBEDDINGS:
        raise SetupError(
            f"{dataset['name']} has documents, and {values['model']['type']} gives no embeddings. "
            "An outputs function in evals/evaluate.py can use them"
        )
    return rows, documents


def send(records: list, case: dict, own_steps: dict, values: dict, platform: Platform) -> list[dict]:
    """Submit a request per record. Return {id, kind, message_id, error} for each.

    Requests rejected as invalid have an error and no message ID. Omitted
    Documents are not returned.
    """
    model = values["model"]
    requests = ((record, run_step(own_steps["request"], {**values, "record": record})) for record in records)

    def submit(pair) -> dict:
        record, fields = pair
        entry = {"id": record.id, "kind": type(record).__name__, "message_id": None, "error": None}
        try:
            entry["message_id"] = platform.submit(model["type"], model["name"], {
                **fields, "application_id": case["name"], "nonce": case["nonce"],
            })
        except RequestFailed as e:
            if e.status_code != 422:
                raise
            entry["error"] = str(e)
        return entry

    sent = list(parallel(submit, ((record, fields) for record, fields in requests if fields is not None)))

    if missing := {r.id for r in records if isinstance(r, Row)} - {e["id"] for e in sent if e["kind"] == "Row"}:
        raise SetupError(f"request() returned nothing for the row {min(missing)}")
    return sent


def collect(
    rows: list[Row], documents: list[Document], sent: list[dict], own_steps: dict, values: dict, platform: Platform,
) -> list[dict]:
    """Return the scored record of every Row. Raises Pending while results are missing."""
    # Queues are in order of submission: the last result is the last to arrive.
    if last := next((entry for entry in reversed(sent) if entry["message_id"]), None):
        platform.result(last["message_id"])

    def answer(entry: dict) -> tuple[dict | None, str | None]:
        """Return (result, error)."""
        if entry["error"]:
            return None, entry["error"]
        answer = platform.result(entry["message_id"])
        if answer["status"] == "complete":
            return answer["result"], None
        return None, str((answer.get("result") or {}).get("error") or "the model failed")

    of = {(entry["kind"], entry["id"]): entry for entry in sent}
    answers = list(parallel(answer, [of["Row", row.id] for row in rows]))
    good = [(row, result) for row, (result, error) in zip(rows, answers) if error is None]
    used = [document for document in documents if ("Document", document.id) in of]

    def embedded():
        for document, (result, error) in zip(used, parallel(answer, [of["Document", d.id] for d in used])):
            if error:
                raise SetupError(f"document {document.id}: {error}")
            yield result

    given = iter(run_step(own_steps["outputs"], {**values, "rows": good, "documents": used, "results": embedded()}) if good else ())
    records = []

    for row, (result, error) in zip(rows, answers):
        usage = (result or {}).get("usage")
        record = {
            "id": row.id, "input": row.input, "expected": row.expected, "output": None, "scores": {},
            "seconds": usage["duration"] / 1000 if usage else None, "usage": usage, "error": error,
        }
        if error is None:
            output = next(given)
            try:
                record["scores"] = {
                    name: float(value)
                    for name, value in run_step(own_steps["score"], {**values, "row": row, "output": output}).items()
                }
                json.dumps(output)
                record["output"] = output
            except Exception as e:      # recorded per row
                record.update(error=f"{type(e).__name__}: {e}", scores={})
        records.append(record)

    return records


def run_case(case: dict, own_steps: dict, platform: Platform, results: Path) -> str:
    """Take a run as far as possible. Return "stored", "scored" or QUEUED.

    Sets case["summary"] when the run is complete.
    """
    folder = results / case["key"]
    finished, requests = folder / "run.json", folder / "requests.jsonl"

    if finished.exists():
        case["summary"] = json.loads(finished.read_text(encoding="utf-8"))["summary"]
        return "stored"

    folder.mkdir(parents=True, exist_ok=True)

    with alone(folder):
        state = State(case, folder)

        try:
            check(case, own_steps)
            dataset = dict(case["dataset"])
            (alias,) = case["models"]
            values = {
                "dataset": dataset, "client": platform.client,
                "model": {"type": case["types"][alias], "name": case["models"][alias]},
            }
            if not requests.exists():
                state.write("fetching", started_at=now())
            dataset["path"] = data_file(dataset, own_steps, results / "data", values)
            rows, documents = read_records(own_steps, values)

            for attempt in (1, 2):
                if not requests.exists():
                    state.write("sending", total=len(rows))
                    write_whole(requests, as_lines(send([*documents, *rows], case, own_steps, values, platform)))
                    state.write(QUEUED)
                try:
                    records = collect(rows, documents, read_rows(requests), own_steps, values, platform)
                    break
                except Pending:
                    return QUEUED
                except Lost:            # expired, or another database
                    requests.unlink()
                    if attempt == 2:
                        raise SetupError("the platform does not keep the results") from None
        except Exception as e:
            requests.unlink(missing_ok=True)        # sent again by the next evaluation
            state.write(state.content["stage"], problem=str(e) or type(e).__name__)
            raise

        write_whole(folder / "rows.jsonl", as_lines(records))
        case["summary"] = summary = summarise(records)
        requests.unlink()

        if summary["errors"]:
            state.write("done")
        else:
            write_whole(finished, json.dumps({
                **case, "total": summary["rows"],
                "started_at": state.content["started_at"], "finished_at": now(),
            }, indent=2, ensure_ascii=False))
            state.path.unlink()

    return "scored"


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


def summarise(records: list[dict]) -> dict:
    """Return mean scores and timings. Failed rows score 0."""
    names = list(dict.fromkeys(name for record in records for name in record["scores"]))
    times = [record["seconds"] for record in records if record["seconds"] is not None]
    inference = [r["usage"]["inference"] for r in records if (r["usage"] or {}).get("inference") is not None]

    return {
        "rows": len(records),
        "errors": sum(record["error"] is not None for record in records),
        "scores": {name: sum(r["scores"].get(name, 0.0) for r in records) / len(records) for name in names},
        "median_seconds": statistics.median(times) if times else None,
        "median_inference_ms": statistics.median(inference) if inference else None,
    }


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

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


def run(cases: list[dict], name: str, platform: Platform, evals: Path, results: Path) -> int:
    """Take every run as far as possible and print a table per dataset. Return the exit status.

    A run that ends with an error is reported, and the next one starts.
    """
    own_steps = steps(evals)
    done, queued, ended = [], [], []

    for case in cases:
        folder = results / case["key"]

        if not (folder / "run.json").exists() and not (folder / "state.json").exists():
            folder.mkdir(parents=True, exist_ok=True)
            State(case, folder).write(WAITING)

    for number, case in enumerate(cases, 1):
        print(
            f"[{number}/{len(cases)}] {case['dataset']['name']}  {' '.join(case['models'].values())}: ",
            end="", file=sys.stderr, flush=True,
        )
        try:
            progress = run_case(case, own_steps, platform, results)
        except Exception as e:
            print(f"ended: {str(e) or type(e).__name__}", file=sys.stderr, flush=True)
            if not isinstance(e, (SetupError, RequestFailed, httpx.HTTPError, zipfile.BadZipFile)):
                traceback.print_exc()
            ended.append(case)
            continue

        print(progress, file=sys.stderr, flush=True)
        (queued if progress == QUEUED else done).append(case)

    with open(results / "summary.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        for dataset in dict.fromkeys(case["dataset"]["name"] for case in done):
            rows = table([case for case in done if case["dataset"]["name"] == dataset])
            show(dataset, rows)
            writer.writerows([["dataset", *rows[0]], *([dataset, *row] for row in rows[1:])])

    if queued:
        print(
            f"\n{len(queued)} evaluation(s) queued: marigold status queues\n"
            "Evaluate again to collect the results", file=sys.stderr,
        )
    if ended:
        print(
            f"\n{len(ended)} evaluation(s) ended with an error: marigold application evals status {name}\n"
            "Evaluate again to resume them", file=sys.stderr,
        )
    return 1 if ended or any(case["summary"]["errors"] for case in done) else 0
