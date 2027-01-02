"""Command implementations.

The only layer that exits. Lower layers raise; commands map errors to
messages and exit codes.
"""

import contextlib
import json
import os
import subprocess
import sys
import tempfile

from datetime import datetime, timezone
from pathlib import Path
from typing import TypeVar

import httpx

from pydantic import TypeAdapter, ValidationError

from marigold.core import model_cache
from marigold.core.responses import (
    Hardware, ModelDetail, ModelSummary, Percentiles, PlatformStatus, QueueStatus, ServiceStatus, UsageTotals,
    WorkerReport,
)

from marigold.cli import applications, archives, databases, manifest, registries, registry
from marigold.cli.registry_config import REGISTRY_CONFIG_NAME, load_registry_config
from marigold.cli.compose import (
    PLATFORM_PROJECT,
    added_services,
    application_project,
    application_projects,
    compose_env,
    default_tag,
    evals_image,
    execution_command,
    execution_image,
    needs_database_server,
    platform_compose_files,
    platform_env,
    run_application_compose,
    run_compose,
    run_project_compose,
)
from marigold.cli.application_config import version_note
from marigold.evals import results
from marigold.cli.config import (
    APPLICATION_CONFIG_NAME,
    host_config_path,
    host_dict,
    host_keys_set,
    load_application_config,
    load_application_toml,
    load_config,
    load_host_config,
    load_platform_config,
    marigold_version,
    merge_config,
    setting,
)
from marigold.cli.host_config import APP_DATABASE_ENV, HOST_CONFIG_ENV, HOST_CONFIG_NAME
from marigold.cli.paths import (
    cache_dir_from_config,
    cache_dir_from_system_config,
    cache_paths,
    container_path,
    ensure_cache_layout,
)

T = TypeVar("T")


def _application(target: str) -> tuple[Path, dict, dict]:
    """Return (root, merged config, compose environment) for a target."""
    application_dir = applications.resolve_target(target)
    config = load_config(application_dir)

    return application_dir, config, compose_env(application_dir, config)


def _application_target(target: str) -> str:
    """Return the compose project of a target.

    Accepts the name of an uninstalled application whose containers remain,
    so that they can be stopped and inspected.
    """
    try:
        _, _, env = _application(target)
        return application_project(env["MARIGOLD_APPLICATION_NAME"])
    except FileNotFoundError:
        if not applications.NAME_RE.match(target):
            raise

        project = application_project(target)

        if project not in application_projects():
            raise

        return project


# ---------------------------------------------------------------------------
# config
# ---------------------------------------------------------------------------

def _host_config_source(path: Path | None) -> str:
    if path is None:
        return "none found: every value is a default"
    if os.environ.get(HOST_CONFIG_ENV):
        return f"{HOST_CONFIG_ENV} or --host-config"
    if path.parent.resolve() == Path.cwd().resolve():
        return "current directory"
    return "home directory"


def cmd_config_path(args):
    """Print the absolute path of the host config file."""
    path = host_config_path()

    if path is None:
        print(f"no {HOST_CONFIG_NAME} found: every value is a default")
        sys.exit(1)

    print(f"{path.resolve()}  ({_host_config_source(path)})")
    sys.exit(0)


def cmd_config_show(args):
    """Print the resolved host config and, optionally, an application's.

    Values are marked [host], [default] or [application].
    """
    path = host_config_path()
    host = load_host_config(path)
    set_keys = host_keys_set(path)

    print("sources")
    print(f"  host        : {path.resolve() if path else '(none)'}  ({_host_config_source(path)})")

    for section, values in host_dict(host).items():
        if section == "environment":
            continue

        if section == "registry":
            source = "host" if set_keys.get("registry") else "default"
            print(f"\n[[registry]]  [{source}]")
            for position, entry in enumerate(values, start=1):
                label = f" ({entry['name']})" if entry.get("name") else ""
                print(f"  {position}. {entry['url']}{label}")
            if not values:
                print("  (none)")
            continue

        print(f"\n[{section}]")
        for key, value in values.items():
            source = "host" if key in set_keys.get(section, set()) else "default"
            print(f"  {key:<14}: {value}  [{source}]")

    print(f"\n  marigold version : {marigold_version()}")

    application: dict = {}

    if args.target is not None:
        application_dir = applications.resolve_target(args.target)
        candidate = application_dir / APPLICATION_CONFIG_NAME
        application = load_application_toml(candidate) if candidate.exists() else {}
        merged = merge_config(host_dict(host), application)
        tag = host.platform.tag or default_tag()
        app_name = applications.declared_name(application_dir, merged)
        run_name = applications.application_name(application_dir, merged)
        _, app_digest = manifest.application_manifest(application_dir)

        print("\napplication")
        print(f"  config           : {candidate if candidate.exists() else '(none)'}")
        print(f"  name             : {app_name}")
        print(f"  digest           : {manifest.short(app_digest)}")
        print(f"  root             : {application_dir}")
        print(f"  models yaml      : {setting(merged, 'application', 'models_yaml', ['models.yaml'])}")
        print(f"  compose files    : {platform_compose_files(merged)}")
        print(f"  compose project  : {application_project(run_name)}")
        print(f"  image            : {execution_image(merged, tag)}")
        print(f"  command          : {execution_command(merged) or '(image default)'}")

    print("\ncache layout")
    for name, cache_path in cache_paths(host.storage.location).items():
        exists = "ok" if cache_path.exists() else "missing"
        print(f"  {name:<13}: {cache_path}  ({exists})")

    for title, environment in (
        ("environment, for the platform's containers", host.environment),
        ("environment, for the application's container", application.get("environment", {})),
    ):
        if environment:
            print(f"\n{title}")
            for key, value in sorted(environment.items()):
                print(f"  {key} = {value}")

    sys.exit(0)


def _print_platform_config(config: dict, env: dict):
    path = host_config_path()

    print("marigold: platform configuration", file=sys.stderr)
    print(f"  host config      : {path.resolve() if path else '(none: defaults)'}", file=sys.stderr)
    print(f"  marigold version : {marigold_version()}", file=sys.stderr)
    print(f"  image tag        : {env.get('TAG')}", file=sys.stderr)
    print(f"  compose files    : {platform_compose_files(config)}", file=sys.stderr)
    print(f"  cache dir        : {env.get('MARIGOLD_CACHE_DIR')}", file=sys.stderr)
    print(f"  api              : {env.get('MARIGOLD_BIND')}:{env.get('MARIGOLD_API_PORT')}", file=sys.stderr)


def _print_effective_config(application_dir: Path, config: dict, env: dict):
    """Print the current config to stderr.

    TODO: move to a `config` command.
    """
    _print_platform_config(config, env)

    name = env["MARIGOLD_APPLICATION_NAME"]

    print(f"  application root : {application_dir}", file=sys.stderr)
    print(f"  application name : {name}", file=sys.stderr)
    print(f"  compose project  : {application_project(name)}", file=sys.stderr)
    print(f"  image            : {env.get('MARIGOLD_EXECUTION_IMAGE')}", file=sys.stderr)
    print(f"  command          : {env.get('MARIGOLD_EXECUTION_COMMAND', '(image default)')}", file=sys.stderr)

    if setting(config, "application", "database"):
        source = (
            f"the one in {APP_DATABASE_ENV}" if databases.external_url()
            else f"'{setting(config, 'application', 'name')}' on this host"
        )
        print(f"  database         : {source}", file=sys.stderr)

    if "HF_TOKEN" in env:
        print("  HF_TOKEN         : from environment", file=sys.stderr)


# ---------------------------------------------------------------------------
# platform
# ---------------------------------------------------------------------------

def _start_platform(application_dir: Path | None, config: dict, env: dict) -> int:
    """Start the platform and wait until it is healthy.

    Runs compose twice: once to create services, once to wait. Services
    added by an application join a running platform. No service is removed;
    COMPOSE_IGNORE_ORPHANS suppresses the warning about services from other
    applications.
    """
    cache_dir = cache_dir_from_config(config)
    ensure_cache_layout(cache_dir)

    names = platform_compose_files(config)
    env = {**env, "COMPOSE_IGNORE_ORPHANS": "true"}

    if "databases" in names:
        env.update(databases.server_env(cache_dir))

    returncode = run_compose(
        application_dir, config, ["up", "-d"],
        env=env, compose_file_names=names,
    )

    if returncode != 0:
        return returncode

    return run_compose(
        application_dir, config,
        ["up", "-d", "--wait", "--wait-timeout", "120"],
        env=env, compose_file_names=names,
    )


def cmd_platform_start(args):
    """Start the platform.

    Configured by marigold-host.toml. A target adds that application's
    compose files.
    """
    if args.target:
        application_dir, config, env = _application(args.target)
        _print_effective_config(application_dir, config, env)
    else:
        application_dir, config = None, load_platform_config()
        env = platform_env(config)
        _print_platform_config(config, env)

    sys.exit(_start_platform(application_dir, config, env))


def cmd_platform_stop(args):
    """Stop every application, then the platform.

    Applications are stopped first because the platform project owns the
    applications network.
    """
    returncode = 0

    for project in application_projects():
        print(f"marigold: stopping {project}", file=sys.stderr)
        returncode |= run_project_compose(project, ["down"])

    sys.exit(returncode | run_project_compose(PLATFORM_PROJECT, ["down"]))


def cmd_platform_logs(args):
    """Tail platform logs."""
    extra = ["logs"] if args.no_follow else ["logs", "-f"]

    if args.service:
        extra.append(args.service)

    sys.exit(run_project_compose(PLATFORM_PROJECT, extra))


# ---------------------------------------------------------------------------
# status
# ---------------------------------------------------------------------------

def cmd_status_platform(args):
    """Print containers, version, model settings and workers."""
    # TODO: after printing ps, compare running image tags against the
    # resolved tag and print a line per service that differs
    returncode = run_project_compose(PLATFORM_PROJECT, ["ps", "-a"])
    _print_status(load_host_config().api_url())

    for project in application_projects():
        print(f"\n{project}", file=sys.stderr)
        returncode |= run_project_compose(project, ["ps", "-a"])

    sys.exit(returncode)


def _print_status(base: str):
    """Print version, host model settings and workers from the API."""
    try:
        status = _api_get(base, "/status", ServiceStatus)
        platform = _api_get(base, "/status/platform", PlatformStatus)
        workers = _api_get(base, "/status/workers", list[WorkerReport])
    except httpx.HTTPError:
        print(f"\nthe platform does not answer at {base}")
        return

    print(f"\nmarigold {status.version}, since {status.started_at}")

    if platform.models:
        print(f"  [models] {json.dumps(platform.models)}")

    for worker in workers:
        details = worker.environment or Hardware()
        devices = ", ".join(details.device_names) or details.cpu or "unknown hardware"
        held = f"holds {worker.model.type.value}/{worker.model.name}" if worker.model else "holds no model"
        print(f"  worker {worker.worker_id}: {devices}; {held}")

    if not workers:
        print("  no worker has reported in the last few minutes")


def cmd_status_queues(args):
    """Print the waiting and running requests of each model."""
    queues = _api_get(load_host_config().api_url(), "/status/queues", list[QueueStatus], period=args.period)
    shown = [q for q in queues if args.all or q.waiting or q.running or q.queued or q.completed or q.failed]

    if not shown:
        print(f"no requests in the last {_duration(args.period)}")
        return

    lines = [[
        "model", "type", "waiting", "running", "oldest", "last queued", "last dequeued",
        "queued", "completed", "failed", "remaining",
    ]]
    for q in shown:
        lines.append([
            q.model_name, q.model_type, str(q.waiting), str(q.running),
            *(_since(time) if time else "-" for time in (q.oldest_at, q.last_queued_at, q.last_dequeued_at)),
            str(q.queued), str(q.completed), str(q.failed),
            "load failed" if q.failed_reason else "?" if q.remaining_seconds is None else _duration(q.remaining_seconds),
        ])
    _print_table(lines)
    print(f"\nqueued, completed and failed: last {_duration(args.period)}")


def _usage_filters(args) -> dict:
    given = {name: getattr(args, name) for name in ("model", "application", "since", "until")}
    return {name: value for name, value in given.items() if value is not None}


def cmd_status_usage(args):
    """Print usage totals for each model and application."""
    totals = _api_get(load_host_config().api_url(), "/status/usage", list[UsageTotals], **_usage_filters(args))

    if not totals:
        print("no usage records")
        return

    lines = [[
        "model", "type", "application", "requests", "input", "output", "p50 ms", "p90 ms", "p99 ms",
        "peak VRAM", "mean W", "peak W",
    ]]
    for item in totals:
        duration = item.duration_ms or Percentiles(p50=0, p90=0, p99=0)
        lines.append([
            item.model_name, item.model_type, item.application_id or "-", str(item.requests),
            str(item.input_tokens), str(item.output_tokens),
            *(str(value) for value in (duration.p50, duration.p90, duration.p99)),
            _gb(item.vram_bytes_peak or 0), f"{item.power_watts_mean or 0:.0f}", f"{item.power_watts_peak or 0:.0f}",
        ])
    _print_table(lines)


def cmd_status_usage_export(args):
    """Write one record per request to standard output."""
    base = load_host_config().api_url()
    query = {**_usage_filters(args), "format": "json" if args.json else "csv"}

    try:
        with httpx.stream("GET", f"{base}/status/usage/export", params=query, timeout=60) as response:
            if response.is_error:
                response.read()
                sys.exit(f"marigold: {base}/status/usage/export returned HTTP {response.status_code}: {response.text}")

            for block in response.iter_bytes():
                sys.stdout.buffer.write(block)
            sys.stdout.buffer.flush()
    except httpx.HTTPError as e:
        sys.exit(f"marigold: export incomplete: no response from {base} ({e})")


# ---------------------------------------------------------------------------
# application: runtime
# ---------------------------------------------------------------------------

def _start_application(application_dir: Path, config: dict, env: dict) -> int:
    """Start the application's containers."""
    name = env["MARIGOLD_APPLICATION_NAME"]
    outputs = Path(env["MARIGOLD_APPLICATIONS_DIR"]) / name / "outputs"
    outputs.mkdir(parents=True, exist_ok=True)

    if needs_database_server(config):
        env = {**env, **databases.application_env(
            cache_dir_from_config(config), setting(config, "application", "name")
        )}
    elif setting(config, "application", "database"):
        env = {**env, "MARIGOLD_APPLICATION_DATABASE_URL": databases.external_url()}

    print(f"\nmarigold: starting application '{name}'", file=sys.stderr)

    return run_application_compose(
        application_dir, config, ["up", "-d", "--remove-orphans"], env=env
    )


def _print_endpoint(name: str, installed_name: str) -> None:
    """Print the address of the application's API.

    Only installed applications are served. Prints the reason when no
    address is available.
    """
    if installed_name in applications.load_installed():
        print(f"\n  its API is served at /apps/{name}/api")
        return

    print(
        f"\nmarigold: '{installed_name}' is not installed, so the platform does not "
        "serve its API. Install it, then run: marigold cache populate " + installed_name,
        file=sys.stderr,
    )


def cmd_application_start(args):
    """Start the platform and the application."""
    application_dir, config, env = _application(args.target)
    _print_effective_config(application_dir, config, env)

    returncode = _start_platform(application_dir, config, env)

    if returncode != 0:
        sys.exit(returncode)

    returncode = _start_application(application_dir, config, env)

    if returncode == 0:
        name = env["MARIGOLD_APPLICATION_NAME"]
        print(f"\nmarigold: application started ({name})")
        print(f"  marigold application logs {name}     -- follow application logs")
        print(f"  marigold application status {name}   -- check container state")
        print("  marigold platform logs               -- follow platform logs")

        if setting(config, "application", "endpoint"):
            _print_endpoint(name, setting(config, "application", "name", name))

    sys.exit(returncode)


def _services_to_remove(target: str, project: str) -> tuple[dict | None, list[str]]:
    """Return (config, services): platform services to stop with the application.

    Includes services the application added, except those another installed
    application also adds. Empty if the target cannot be resolved.
    """
    try:
        _, config, _ = _application(target)
    except (FileNotFoundError, ValueError):
        return None, []

    services = added_services(config)

    if not services:
        return config, []

    prefix = f"{PLATFORM_PROJECT}-"

    for other in application_projects():
        if other == project:
            continue

        try:
            _, other_config, _ = _application(other[len(prefix):])
        except (FileNotFoundError, ValueError):
            continue

        services -= added_services(other_config)

    return config, sorted(services)


def cmd_application_stop(args):
    """Stop the application and the platform services it added.

    Services shared with another application, and the platform itself, are
    not stopped.
    """
    project = _application_target(args.target)
    returncode = run_project_compose(project, ["down"])

    config, services = _services_to_remove(args.target, project)

    if services:
        print(f"marigold: removing {', '.join(services)}", file=sys.stderr)
        returncode |= run_compose(
            None, config, ["rm", "--stop", "--force", *services],
            compose_file_names=platform_compose_files(config),
        )

    sys.exit(returncode)


def cmd_application_status(args):
    sys.exit(run_project_compose(_application_target(args.target), ["ps", "-a"]))


def cmd_application_logs(args):
    """Tail application logs."""
    extra = ["logs"] if args.no_follow else ["logs", "-f"]

    if args.service:
        extra.append(args.service)

    sys.exit(run_project_compose(_application_target(args.target), extra))


# ---------------------------------------------------------------------------
# application: build and install
# ---------------------------------------------------------------------------

def _existing_file(name: str) -> Path:
    path = Path(name).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"no file {name}")
    return path


def _check_running(application_dir: Path, installed_name: str):
    """Raise unless the folder matches the installed application."""
    record = applications.load_installed().get(installed_name)

    if record is None:
        raise LookupError(f"'{installed_name}' has an API and is not installed, so the platform does not serve it")

    if manifest.manifest_text(Path(record["root"])) != manifest.manifest_text(application_dir):
        raise ValueError(
            f"{application_dir} differs from the installed '{installed_name}', which is the one "
            "that runs. Install it and start it again first"
        )


def _evals_run(application_dir: Path, config: dict, args) -> tuple[list[str], list[str]]:
    """Return (mounts, options) for the evals container.

    Mounts are read-only. Files from --add-data are mounted with their
    folder, since their paths are relative to it.
    """
    shown = [application_dir / "marigold.toml", application_dir / "evals"]

    if setting(config, "application", "models_yaml") or (application_dir / "models.yaml").exists():
        shown += applications.models_yaml_paths(application_dir, config)

    mounts = {f"/application/{path.relative_to(application_dir)}": path for path in shown if path.exists()}
    options = []

    for option, values in (("--dataset", args.dataset), ("--alias", args.alias)):
        options += [part for value in values for part in (option, value)]

    if args.limit is not None:
        options += ["--limit", str(args.limit)]

    for number, name in enumerate(args.add_data):
        file = _existing_file(name)
        mounts[f"/added/data/{number}"] = file.parent
        options += ["--add-data", f"/added/data/{number}/{file.name}"]

    for number, name in enumerate(args.add_models):
        mounts[f"/added/models/{number}.yaml"] = _existing_file(name)
        options += ["--add-models", f"/added/models/{number}.yaml"]

    return [part for inside, path in mounts.items() for part in ("-v", f"{path}:{inside}:ro")], options


def _evals_results(config: dict, name: str) -> Path:
    return cache_paths(cache_dir_from_config(config))["applications"] / name / "evals"


def cmd_application_evaluate(args):
    """Run the evals container and return its exit status.

    The application must be running, unless it has no API.
    """
    application_dir, config, env = _application(args.target)
    name = env["MARIGOLD_APPLICATION_NAME"]

    if setting(config, "application", "endpoint"):
        _check_running(application_dir, setting(config, "application", "name", name))

    mounts, options = _evals_run(application_dir, config, args)
    folder = _evals_results(config, name)
    folder.mkdir(parents=True, exist_ok=True)

    returncode = run_compose(
        application_dir, config,
        ["run", "--rm", "--no-deps", *mounts, "evals", *options],
        env={
            **env,
            "MARIGOLD_EVALS_IMAGE": evals_image(config, env["TAG"]),
            "MARIGOLD_APPLICATION_DIGEST": manifest.text_digest(manifest.manifest_text(application_dir)),
            # The application's containers are in this project too.
            "COMPOSE_IGNORE_ORPHANS": "true",
        },
        project=application_project(name),
        compose_file_names=["evals"],
    )

    print(f"\nmarigold: results are in {folder}", file=sys.stderr)
    sys.exit(returncode)


def cmd_evals_status(args):
    """Print the progress, failures and suggested commands for investigation."""
    _, config, env = _application(args.target)
    name = env["MARIGOLD_APPLICATION_NAME"]
    runs = [results.as_status(run) for run in results.read_runs(_evals_results(config, name))]

    if not runs:
        print(f"no stored evaluations for '{name}'")

    else:
        lines = [["run", "dataset", "models", "state", "rows", "failed"]]

        for run in runs:
            state = run.state
            if run.stage:
                state += f" ({run.stage}"
                state += f", {_since(run.stage_at)})" if state.startswith(results.RUNNING) else ")"

            lines.append([
                run.key[:12],
                run.dataset or "?",
                " ".join(f"{alias}={model}" for alias, model in run.models.items()) or "-",
                state,
                f"{run.rows}/{run.total or '?'}",
                str(run.failed),
            ])

        _print_table(lines)

    for run in runs:
        problems = [run.problem] if run.problem else []
        problems += [f"{error.rows} row(s): {error.message}" for error in run.errors]

        if problems:
            print(f"\n{run.key[:12]}")
            print("\n".join(f"  {line}" for problem in problems for line in problem.splitlines()))

    print()
    suggestions = _evals_suggestions(name, runs) | _print_platform(load_host_config().api_url(), runs)

    if suggestions:
        print("\nsuggested commands")
        _print_table([[command, reason] for command, reason in suggestions.items()])

    sys.exit(0)


def _evals_suggestions(name: str, runs: list[results.EvaluationStatus]) -> dict[str, str]:
    """Return {command: reason} for the state of the runs."""
    states = {run.state for run in runs}
    suggestions = {}

    if any(run.failed for run in runs):
        suggestions[f"marigold application logs {name}"] = "application errors for failed rows"

    if not runs:
        suggestions[f"marigold application evaluate {name}"] = "run the evaluations"
    elif results.RUNNING not in states and states != {results.FINISHED}:
        suggestions[f"marigold application evaluate {name}"] = "resume unfinished runs, retry failed rows"

    return suggestions


def _since(when: str) -> str:
    return _duration((datetime.now(timezone.utc) - datetime.fromisoformat(when)).total_seconds())


def _duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds} s" if seconds < 120 else f"{seconds // 60} min" if seconds < 7200 else f"{seconds // 3600} h"


def _print_table(lines: list[list[str]]) -> None:
    widths = [max(map(len, column)) for column in zip(*lines)]
    for line in lines:
        print("  " + "  ".join(value.ljust(width) for value, width in zip(line, widths)).rstrip())


def _print_platform(base: str, runs: list[results.EvaluationStatus]) -> dict[str, str]:
    """Print worker and model state. Return {command: reason} for faults."""
    try:
        workers = _api_get(base, "/status/workers", list[WorkerReport])
        models = _api_get(base, "/models", list[ModelSummary])
    except httpx.HTTPError as e:
        print(f"platform: no response from {base} ({e})")
        return {"marigold status platform": "container state"}

    suggestions = {}

    if not workers:
        print("worker: none running")
        suggestions["marigold status platform"] = "container state"
        suggestions["marigold platform logs worker"] = "worker errors"

    for worker in workers:
        held = f"{worker.model.name} ({worker.model.type.value})" if worker.model else "no model loaded"
        print(f"worker {worker.worker_id}: {held}, last report {_since(worker.seen_at)} ago")

    # No worker has loaded a model the run requires.
    needed = {model for run in runs if run.state == results.RUNNING for model in run.models.values()}
    loaded = {worker.model.name for worker in workers if worker.model}

    if needed and loaded and not needed & loaded:
        print(f"running evaluation is waiting for: {', '.join(sorted(needed))}")
        suggestions["marigold platform logs worker"] = "model loads and queue activity"

    for model in models:
        if model.failed_reason:
            print(f"model {model.name} ({model.type.value}): load failed: {model.failed_reason}")
            suggestions[f"marigold models inspect {model.name}"] = "settings, last load and events"
            suggestions["marigold platform logs worker"] = "model load errors"

    return suggestions


def cmd_evals_export(args):
    """Print every stored row as CSV or JSON."""
    _, config, env = _application(args.target)
    name = env["MARIGOLD_APPLICATION_NAME"]
    runs = results.read_runs(_evals_results(config, name))

    if not runs:
        raise LookupError(f"'{name}' has not been evaluated: marigold application evaluate {name}")

    if args.json:
        print(results.as_document(name, runs).model_dump_json(by_alias=True, indent=2))
    else:
        results.write_csv(runs, sys.stdout)

    print(f"marigold: {sum(len(run.rows) for run in runs)} row(s) of {len(runs)} run(s)", file=sys.stderr)
    sys.exit(0)


def cmd_application_create(args):
    """Build an application archive from a directory."""
    source = Path(args.target).resolve()
    config_path = source / APPLICATION_CONFIG_NAME

    if not config_path.exists():
        raise FileNotFoundError(f"no {APPLICATION_CONFIG_NAME} in {source}")

    config = load_application_toml(config_path)

    for yaml_name in setting(config, "application", "models_yaml", ["models.yaml"]):
        if not (source / yaml_name).exists():
            print(f"marigold: warning: {yaml_name} declared but not present", file=sys.stderr)

    archive, count, digest = applications.build_archive(
        source, Path(args.output).resolve(), args.version
    )

    print(f"{archive}  ({count} files, {archive.stat().st_size / 1e6:.2f} MB)")
    print(f"  digest : {manifest.short(digest)}")
    sys.exit(0)


def cmd_application_install(args):
    """Install an application from an archive file or a registry.

    A target that is not a file is resolved as name or name@version in the
    configured registries, in order.
    """
    path = Path(args.target)

    if path.is_file():
        if not archives.is_archive(args.target):
            raise ValueError(
                f"'{args.target}' is not an application archive "
                f"({', '.join(archives.ARCHIVE_SUFFIXES)})"
            )
        name, root, record, previous = applications.install(path.resolve(), args.version)
    else:
        with registries.temporary_directory() as tmp:
            archive, url, version, entry = registries.fetch(
                args.target, load_host_config().registry, Path(tmp)
            )
            print(f"marigold: {Path(entry['archive']).name} from {url}", file=sys.stderr)
            name, root, record, previous = applications.install(
                archive, version, expected_manifest=entry["digest"], registry=url
            )


    if previous and previous.get("manifest") != record["manifest"]:
        print(
            f"marigold: replaced {name} {previous['version']} "
            f"({manifest.short(previous.get('manifest', ''))})",
            file=sys.stderr,
        )

    config = load_application_config(root / APPLICATION_CONFIG_NAME)
    note = version_note(config.application.marigold_version, marigold_version())

    if note:
        print(f"marigold: warning: {name} is {note}", file=sys.stderr)

    print(f"installed {name} {record['version']}")
    if record.get("registry"):
        print(f"  from   : {record['registry']}")
    print(f"  digest : {manifest.short(record['manifest'])}")
    print(f"  root   : {root}")
    print(f"  run    : marigold application start {name}")
    sys.exit(0)


def cmd_application_list(args):
    """List installed applications."""
    index = applications.load_installed()

    if not index:
        print("no applications installed")
        sys.exit(0)

    for name in sorted(index):
        record = index[name]
        root = Path(record["root"])
        state = "ok" if (root / APPLICATION_CONFIG_NAME).exists() else "MISSING"
        source = record.get("registry") or "local"
        print(f"  {name:<30} {record['version']:<12} {manifest.short(record.get('manifest', '-')):<12}  {state:<8} {source}")

    print(f"\n{len(index)} application(s), index at {applications.installed_index_path()}")
    sys.exit(0)


def cmd_application_verify(args):
    """Verify installed files against the recorded digests.

    Exit status 1 if any application has changed. Checks every installed
    application when no name is given.
    """
    names = [args.name] if args.name else sorted(applications.load_installed())
    changed = 0

    for name in names:
        record, digest = applications.verify(name)

        if digest == record["manifest"]:
            print(f"{name} {record['version']}: ok ({manifest.short(digest)})")
            continue

        changed += 1
        print(
            f"{name} {record['version']}: files changed since install "
            f"(recorded {manifest.short(record['manifest'])}, now {manifest.short(digest)})"
        )

    sys.exit(1 if changed else 0)


def _diff_side(target: str, stack: contextlib.ExitStack) -> tuple[str, Path]:
    """Yield (label, application directory) for one side of a diff.

    Accepts an installed name, a directory or an archive. Archives are
    extracted to a temporary directory.
    """
    path = Path(target)

    if archives.is_archive(target) and path.is_file():
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        return target, archives.extract_to(path.resolve(), tmp)

    return target, applications.resolve_target(target)


def cmd_application_diff(args):
    """Compare the manifests of two applications."""
    with contextlib.ExitStack() as stack:
        (label_a, root_a), (label_b, root_b) = (
            _diff_side(args.old, stack),
            _diff_side(args.new, stack),
        )
        text_a, digest_a = manifest.application_manifest(root_a)
        text_b, digest_b = manifest.application_manifest(root_b)

        print(f"--- {label_a}  {manifest.short(digest_a)}")
        print(f"+++ {label_b}  {manifest.short(digest_b)}")

        if digest_a == digest_b:
            print("identical")
            sys.exit(0)

        changes = manifest.compare(text_a, text_b)

        for mark, key in (("A", "added"), ("D", "removed"), ("M", "changed")):
            for path in changes[key]:
                print(f"{mark}  {path}")

        if args.content:
            for path in changes["changed"]:
                sys.stdout.flush()
                subprocess.run([
                    "diff", "-u",
                    "--label", f"{label_a}/{path}", "--label", f"{label_b}/{path}",
                    str(root_a / path), str(root_b / path),
                ])

    sys.exit(1)


def cmd_application_uninstall(args):
    """Remove an installed application. Cached models and catalogue are retained."""
    record = applications.uninstall(args.name)

    print(f"uninstalled {args.name} {record['version']}")
    sys.exit(0)


# ---------------------------------------------------------------------------
# cache
# ---------------------------------------------------------------------------

def cmd_cache_init(args):
    """Create the cache layout."""
    cache_dir = cache_dir_from_system_config()
    paths = ensure_cache_layout(cache_dir)

    print(f"cache root: {cache_dir}")
    for name, path in paths.items():
        print(f"  {name:<13}: {path}")

    sys.exit(0)


def cmd_cache_validate(args):
    """Validate an application's models.yaml files. Runs in-process, without a container."""
    application_dir = applications.resolve_target(args.target)
    config = load_config(application_dir)

    items = applications.application_models(application_dir, config)

    for item in items:
        print(f"  {item.type.value:<16} {item.name}")

    print(f"\n{len(items)} models declared by {application_dir}")
    sys.exit(0)


def cmd_cache_populate(args):
    """Download and register the models of an installed application.

    Runs the cache container, which reads the application from the mounted
    applications directory.
    """
    application_dir, config, env = _application(args.target)
    cache_dir = cache_dir_from_config(config)
    ensure_cache_layout(cache_dir)

    application_in_container = container_path(application_dir, cache_dir)

    print(f"marigold: cache dir   = {cache_dir}", file=sys.stderr)
    print(f"marigold: application = {application_dir}", file=sys.stderr)
    print(f"marigold: image tag   = {env['TAG']}", file=sys.stderr)

    command = [
        "python3", "-m", "marigold.tools.cache_cli", "populate",
        "--application", application_in_container,
    ]

    # Mount each file individually.
    mounts = []

    for number, name in enumerate(args.add_models):
        inside = f"/added/{number}/models.yaml"
        mounts += ["-v", f"{_existing_file(name)}:{inside}:ro"]
        command += ["--models", inside]

    if args.prune:
        print("marigold: pruning models absent from this application", file=sys.stderr)
        command.append("--prune")

    sys.exit(run_compose(
        application_dir, config,
        ["run", "--rm", *mounts, "cache-init", *command],
        env=env,
    ))


def _models_dir() -> Path:
    """Return the model cache directory. Raise if it does not exist."""
    models_dir = cache_paths(cache_dir_from_system_config())["models"]

    if not models_dir.is_dir():
        raise FileNotFoundError(f"no model cache at {models_dir}; run marigold cache init")

    return models_dir


def cmd_cache_list(args):
    """Print cached model names, one per line."""
    for name in model_cache.cached_models(_models_dir()):
        print(name)

    sys.exit(0)


def cmd_cache_inspect(args):
    """Print size, revision and file count per cached model.

    Model sizes include shared blobs. The total counts each blob once.
    """
    models_dir = _models_dir()
    models = model_cache.cached_models(models_dir)

    if args.name is not None:
        if args.name not in models:
            raise FileNotFoundError(f"'{args.name}' is not in the cache at {models_dir}")
        models = {args.name: models[args.name]}

    print(f"cache location: {models_dir}\n")
    print(f"  {'model':<55} {'GB':>8}  {'revision':<12}  files")

    for name, path in models.items():
        size = model_cache.model_bytes(name, models_dir) / model_cache.GB
        revision = (model_cache.model_revision(name, models_dir) or "-")[:12]
        files = model_cache.model_files(name, models_dir)
        print(f"  {name:<55} {size:>8.2f}  {revision:<12}  {files}")
        if args.name is not None:
            print(f"\n  {path}")

    if args.name is None:
        total = model_cache.files_bytes(models_dir) / model_cache.GB
        print(f"\n{len(models)} model(s), {total:.2f} GB on disk")

    sys.exit(0)


def cmd_cache_stub(args):
    print(f"marigold cache {args.cache_command}: not yet implemented")
    sys.exit(1)


# ---------------------------------------------------------------------------
# models
# ---------------------------------------------------------------------------

def _api_get(base: str, path: str, kind: type[T], **query) -> T:
    """Return an API response as kind.

    Raises httpx.HTTPError when the request fails, and ValueError when the
    response is not of that type.
    """
    response = httpx.get(f"{base}{path}", params=query, timeout=60)

    if response.is_error:
        raise httpx.HTTPStatusError(
            f"{base}{path} returned HTTP {response.status_code}: {response.text[:500]}",
            request=response.request, response=response,
        )

    try:
        return TypeAdapter(kind).validate_json(response.content)
    except ValidationError as e:
        raise ValueError(f"{base}{path}: unexpected response. The CLI and API versions may differ\n{e}") from None


def _model_applications(source_file: str) -> str:
    """Return the installed applications that declare a model.

    Resolved from the digest directory in source_file. Returns the directory
    name if the application is not installed on this host.
    """
    directory = Path(source_file).parent

    names = sorted(
        name for name, record in applications.load_installed().items()
        if Path(record["root"]).name == directory.name
    )

    return ", ".join(names) or str(directory)


def _gb(value: int) -> str:
    return f"{value / 1e9:.2f} GB"


def _print_model(model: ModelDetail) -> None:
    """Print a model's status, settings, last load, usage and recent events."""
    print(f"{model.name} ({model.type.value})")
    print(f"  application : {_model_applications(model.source_file)}")
    print(f"  status      : {'failed' if model.failed_reason else 'ok'}")
    if model.failed_reason:
        print(f"  reason      : {model.failed_reason}")

    print("\nsettings")
    for name, setting in sorted(model.settings.items()):
        print(f"  {name:<28} {json.dumps(setting.value):<12} [{setting.source}]")

    events = model.events
    load = model.last_load

    print("\nlast load")
    if load:
        payload = load.payload
        print(f"  {load.timestamp}  {load.event_type}  on {payload.get('worker_id', '-')}")
        if "footprint_bytes" in payload:
            print(f"  footprint : {_gb(payload['footprint_bytes'])}  dtype: {payload.get('dtype') or '-'}")
        if "placement" in payload:
            print("  placement : " + ", ".join(f"{d} {_gb(n)}" for d, n in sorted(payload["placement"].items())))
        if "error" in payload:
            print(f"  error     : {payload['error']}")
    else:
        print("  none recorded")

    usage = model.usage

    print("\nusage")
    if usage.requests and (duration := usage.duration_ms):
        print(f"  requests  : {usage.requests}")
        print(f"  tokens    : {usage.input_tokens} in, {usage.output_tokens} out")
        print(f"  duration  : p50 {duration.p50 / 1000:.2f}s  p90 {duration.p90 / 1000:.2f}s  p99 {duration.p99 / 1000:.2f}s")
        print(f"  load time : {(usage.load_time_ms_mean or 0) / 1000:.1f}s mean")
        print(f"  peak VRAM : {_gb(usage.vram_bytes_peak or 0)}")
        print(f"  power     : {usage.power_watts_mean or 0:.0f} W mean, {usage.power_watts_peak or 0:.0f} W peak")
    else:
        print("  none recorded")

    print("\nrecent events")
    for event in reversed(events):
        detail = event.message_id or ""
        if "error" in event.payload:
            detail = f"{detail} {event.payload['error']}".strip()
        print(f"  {event.timestamp}  {event.event_type:<20} {detail}")
    if not events:
        print("  (none)")


def cmd_models_inspect(args):
    """Print the model catalogue, or details of one model, from the API.

    Details: settings and their sources, status, failure reason, last load,
    usage summary and recent events.
    """
    base = load_host_config().api_url()
    catalogue = _api_get(base, "/models", list[ModelSummary])

    if args.name is None:
        print(f"  {'model':<50} {'type':<16} {'status':<8} application")
        for model in sorted(catalogue, key=lambda m: (m.name, m.type.value)):
            status = "failed" if model.failed_reason else "ok"
            print(f"  {model.name:<50} {model.type.value:<16} {status:<8} {_model_applications(model.source_file)}")
        print(f"\n{len(catalogue)} model(s) at {base}")
        sys.exit(0)

    matches = [m for m in catalogue if m.name == args.name]

    if not matches:
        raise LookupError(f"no model named '{args.name}' in the catalogue at {base}")

    for position, match in enumerate(matches):
        if position:
            print()
        _print_model(_api_get(base, f"/models/{match.type.value}/{match.name}", ModelDetail))

    sys.exit(0)


# ---------------------------------------------------------------------------
# registry
# ---------------------------------------------------------------------------

def cmd_registry_add(args):
    """Append a registry to marigold-host.toml: registry add [NAME] URL."""
    if len(args.args) == 1:
        name, url = None, args.args[0]
    elif len(args.args) == 2:
        name, url = args.args
    else:
        raise ValueError("usage: marigold registry add [NAME] URL")

    path, entry = registries.add(url, name)
    label = f" ({entry.name})" if entry.name else ""
    print(f"added {entry.url}{label} to {path}")
    sys.exit(0)


def cmd_registry_list(args):
    """List registries in search order."""
    entries = load_host_config().registry

    if not entries:
        print("no registries; marigold registry add [NAME] URL", file=sys.stderr)

    for position, entry in enumerate(entries, start=1):
        label = f"  ({entry.name})" if entry.name else ""
        print(f"{position}. {entry.url}{label}")

    sys.exit(0)


def cmd_registry_remove(args):
    """Remove a registry by name or URL."""
    path, removed = registries.remove(args.key)
    print(f"removed {removed['url']} from {path}")
    sys.exit(0)


def cmd_registry_build(args):
    """Build a static registry from the applications under a root.

    Requires marigold-registry.toml at the root. Paths in it are relative to
    the root.
    """
    root = Path(args.root).resolve()
    section = load_registry_config(root / REGISTRY_CONFIG_NAME).registry

    def from_root(value: str | None) -> Path | None:
        return root / value if value else None

    front_page = Path(args.front_page) if args.front_page else from_root(section.front_page)
    site = Path(args.site) if args.site else from_root(section.site)
    out = Path(args.out) if args.out else root / "dist"

    if front_page is not None and not front_page.is_file():
        raise FileNotFoundError(f"front page not found: {front_page}")

    index, warnings = registry.build(
        root,
        out,
        version=args.version,
        title=section.title,
        description=section.description,
        urls=section.urls,
        front_page=front_page,
        site=site,
    )

    for warning in warnings:
        print(f"marigold: warning: {warning}", file=sys.stderr)

    count = 0

    for name, application in sorted(index["applications"].items()):
        for version, entry in sorted(application["versions"].items()):
            print(f"  {name:<30} {version:<12} {manifest.short(entry['digest'])}")
            count += 1

    print(f"\n{count} application(s), index at {out.resolve() / registry.INDEX_NAME}")
    sys.exit(0)
