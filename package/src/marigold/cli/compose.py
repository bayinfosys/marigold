"""Compose invocation: two kinds of project, two environments.

The platform (postgres, api, worker, cache-init) runs as project
'marigold': one per host, shared by every application. An
application's containers run as project 'marigold-<application>'.

Compose treats everything under a project name as one set, starting
what is missing and removing what a run no longer declares, which is
why these cannot share a name. They are joined by the
marigold-applications network, declared in docker-compose.core.yaml and
joined as external by the executor.

platform_env needs no application, which is what lets the platform
start, stop and be inspected on its own. compose_env adds what the
platform says of the application on top of it. The application's own
[environment] goes to its container, by run_application_compose.
"""

import json
import os
import re
import shlex
import subprocess
import tempfile

import yaml

from importlib.resources import files
from pathlib import Path

from marigold.core.instances import instance_host

from marigold.cli.applications import application_name
from marigold.cli.config import host_from_config, marigold_version, setting
from marigold.cli.databases import external_url
from marigold.cli.paths import cache_paths

COMPOSE_FILES = {
    "core": "docker-compose.core.yaml",
    "cpu": "docker-compose.cpu.yaml",
    "gpu": "docker-compose.gpu.yaml",
    "webui": "docker-compose.webui.yaml",
    "databases": "docker-compose.databases.yaml",
    "executor": "docker-compose.executor.yaml",
    "evals": "docker-compose.evals.yaml",
    "executor-database": "docker-compose.executor-database.yaml",
    "database-setup": "docker-compose.database-setup.yaml",
}

PLATFORM_PROJECT = "marigold"


DEFAULT_EXECUTION_IMAGE = "ghcr.io/bayinfosys/marigold-executor-python"
DEFAULT_EVALS_IMAGE = "ghcr.io/bayinfosys/marigold-evals"


def application_project(name: str) -> str:
    return f"{PLATFORM_PROJECT}-{name}"


def default_tag() -> str:
    """The image tag is the PyPI version, unprefixed.

    The Docker build takes its tag from the Python version, and PEP 440
    normalises away any 'v', so the two agree only when nothing adds one
    back.
    """
    return marigold_version()


def needs_database_server(config: dict) -> bool:
    """The application asks for a database, and none elsewhere is given."""
    return bool(setting(config, "application", "database")) and not external_url()


def platform_compose_files(config: dict) -> list[str]:
    """Compose files describing the platform, plus any an application adds.

    [platform].compose_files is the host's own list. An application's
    [application].compose_files are additions: an overlay it needs (gpu)
    or a service it brings (webui). Appended in order, so an overlay
    lands after the file it overlays. One that asks for a database adds
    the server that holds it.
    """
    names = list(config["platform"]["compose_files"])

    for name in setting(config, "application", "compose_files", []):
        if name not in names:
            names.append(name)

    if needs_database_server(config) and "databases" not in names:
        names.append("databases")

    return names


def application_compose_files(config: dict) -> list[str]:
    """Compose files describing one application's own containers.

    Not configurable: an application is one service definition,
    parameterised through the environment, with an overlay for each
    thing it asks the platform for.
    """
    names = ["executor"]

    if setting(config, "application", "database"):
        names.append("executor-database")

    if needs_database_server(config):
        names.append("database-setup")

    return names


def execution_command(config: dict) -> str | None:
    """[execution].command as a single string for compose.

    A list is the documented form; joined with shlex so arguments
    containing spaces survive. A plain string is passed through for
    anyone who writes one.
    """
    command = config.get("execution", {}).get("command")

    if not command:
        return None

    if isinstance(command, (list, tuple)):
        return shlex.join(str(part) for part in command)

    return str(command)


def execution_image(config: dict, tag: str) -> str:
    """The image an application runs in, tag included."""
    return tagged_image(str(config.get("execution", {}).get("image", DEFAULT_EXECUTION_IMAGE)), tag)


def evals_image(config: dict, tag: str) -> str:
    """The image an application's evals run in, tag included."""
    return tagged_image(str(config.get("evals", {}).get("image") or DEFAULT_EVALS_IMAGE), tag)


def tagged_image(image: str, tag: str) -> str:
    """An image reference with its tag.

    A reference carrying a tag or a digest is taken as written: an
    application pinning marigold-executor-node:1.4 means that version,
    whatever the platform is running. An untagged reference gets the
    platform's tag, which keeps the default image in step with the rest
    of the platform without anyone declaring it.
    """
    if "@" in image:
        return image

    # A colon in the last path segment is a tag; one before that is a
    # registry port (registry:5000/marigold-executor-python).
    if ":" in image.rsplit("/", 1)[-1]:
        return image

    return f"{image}:{tag}"


def compose_base_cmd(
    project: str,
    compose_file_names: list[str],
    project_directory: Path | None = None,
) -> list[str]:
    compose_dir = files("marigold.compose")
    cmd = ["docker", "compose", "-p", project]

    if project_directory is not None:
        cmd += ["--project-directory", str(project_directory)]

    for name in compose_file_names:
        filename = COMPOSE_FILES.get(name)
        if filename is None:
            raise ValueError(
                f"unknown compose file '{name}' "
                f"(known: {', '.join(sorted(COMPOSE_FILES))})"
            )
        cmd += ["-f", str(compose_dir / filename)]

    return cmd


def platform_env(config: dict) -> dict:
    """Everything the platform's compose files read.

    The host's values come from HostConfig.compose_env(), the one place
    host settings become variables. The shell environment is kept for
    secrets (HF_TOKEN, AWS_*, AZURE_*) and for docker itself.

    No application: nothing in the platform's services reads one. The
    cache container mounts the applications directory, which is where an
    installed application lives, and is told which one to read when
    `cache populate` runs it.
    """
    host = host_from_config(config)
    tag = host.platform.tag or default_tag()

    env = dict(os.environ)
    env.update(host.compose_env(tag))
    env.update(webui_variables(config))

    # MARIGOLD_MODELS_DIR, MARIGOLD_TMP_DIR, MARIGOLD_OUTPUTS_DIR,
    # MARIGOLD_APPLICATIONS_DIR: one per entry in paths.CACHE_SUBDIRS.
    for name, path in cache_paths(host.storage.location).items():
        env[f"MARIGOLD_{name.upper()}_DIR"] = str(path)

    # The cache container, the worker and each instance run as the host
    # user, so the files they write under the cache belong to whoever
    # runs marigold. Postgres and Open WebUI own their data directories.
    env["MARIGOLD_USER"] = f"{os.getuid()}:{os.getgid()}"

    return env


def webui_variables(config: dict) -> dict[str, str]:
    """What an application that adds Open WebUI sets for it: those of its
    variables that the compose file names, such as RAG_EMBEDDING_MODEL.

    No other variable of an application's enters this environment. It is
    the one docker runs with on the host, where PATH chooses the program.
    """
    if "webui" not in setting(config, "application", "compose_files", []):
        return {}

    text = (files("marigold.compose") / COMPOSE_FILES["webui"]).read_text(encoding="utf-8")
    named = set(re.findall(r"\$\{(\w+)", text))

    return {key: value for key, value in application_variables(config).items() if key in named}


def application_variables(config: dict) -> dict[str, str]:
    """An application's [environment] as text, true and false as TOML has them."""
    return {
        key: str(value).lower() if isinstance(value, bool) else str(value)
        for key, value in config.get("application_environment", {}).items()
    }


def compose_env(application_dir: Path, config: dict) -> dict:
    """The platform environment, plus the application's own variables."""
    env = platform_env(config)

    env["MARIGOLD_APPLICATION_DIR"] = str(application_dir)

    # MARIGOLD_APPLICATION_ID is the name while an application runs one
    # instance; instance expansion appends a suffix to it and leaves
    # MARIGOLD_APPLICATION_NAME alone, so code and usage rows can group
    # by application either way.
    name = application_name(application_dir, config)
    env["MARIGOLD_APPLICATION_NAME"] = name
    env["MARIGOLD_APPLICATION_ID"] = name
    env["MARIGOLD_INSTANCE_HOST"] = instance_host(name)
    env["MARIGOLD_EXECUTION_IMAGE"] = execution_image(config, env["TAG"])

    command = execution_command(config)
    if command:
        env["MARIGOLD_EXECUTION_COMMAND"] = command

    return env


def run_compose(
    application_dir: Path | None,
    config: dict,
    extra_args: list[str],
    env: dict | None = None,
    project: str = PLATFORM_PROJECT,
    compose_file_names: list[str] | None = None,
    overlay: dict | None = None,
) -> int:
    """Run one docker compose command.

    project and compose_file_names default to the platform. Application
    calls pass both, since an application is a different set of
    containers described by a different file. overlay is one more
    compose file, made for this command.
    """
    if env is None:
        env = compose_env(application_dir, config) if application_dir else platform_env(config)

    names = compose_file_names or platform_compose_files(config)
    cmd = compose_base_cmd(project, names, project_directory=application_dir)

    if not overlay:
        return subprocess.run(cmd + extra_args, env=env).returncode

    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "docker-compose.overlay.json"
        file.write_text(json.dumps(overlay), encoding="utf-8")
        return subprocess.run([*cmd, "-f", str(file), *extra_args], env=env).returncode


def run_application_compose(
    application_dir: Path,
    config: dict,
    extra_args: list[str],
    env: dict | None = None,
) -> int:
    """Run one docker compose command against this application's containers.

    Its [environment] is written into an overlay, since a compose file
    has to name each variable that a container receives.
    """
    name = application_name(application_dir, config)

    # Compose would read a $ as a variable of its own.
    variables = {key: value.replace("$", "$$") for key, value in application_variables(config).items()}

    return run_compose(
        application_dir, config, extra_args,
        env=env,
        project=application_project(name),
        compose_file_names=application_compose_files(config),
        overlay={"services": {"executor": {"environment": variables}}} if variables else None,
    )


def run_project_compose(project: str, extra_args: list[str]) -> int:
    """Run compose against a project by name, with no compose files.

    down, ps and logs resolve what they act on from container labels,
    so they need neither the files nor the environment. This is what
    lets the platform, and an application that has since been
    uninstalled, be stopped and inspected.
    """
    return subprocess.run(["docker", "compose", "-p", project] + extra_args).returncode


def application_projects() -> list[str]:
    """Application compose projects that exist, running or not.

    Reads `docker compose ls`, filtered on the platform prefix. The
    platform project itself is excluded: it is not an application.
    """
    result = subprocess.run(
        ["docker", "compose", "ls", "--format", "json", "--all"],
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        return []

    try:
        entries = json.loads(result.stdout)
    except json.JSONDecodeError:
        return []

    prefix = f"{PLATFORM_PROJECT}-"

    return sorted(
        entry["Name"] for entry in entries
        if entry.get("Name", "").startswith(prefix)
    )


def compose_file_services(name: str) -> set[str]:
    """The services a packaged compose file defines.

    An overlay names the services it changes: docker-compose.gpu.yaml
    names `worker`, which docker-compose.cpu.yaml defines.
    """
    filename = COMPOSE_FILES.get(name)

    if filename is None:
        raise ValueError(
            f"unknown compose file '{name}' "
            f"(known: {', '.join(sorted(COMPOSE_FILES))})"
        )

    data = yaml.safe_load((files("marigold.compose") / filename).read_text()) or {}

    return set(data.get("services") or {})


def added_services(config: dict) -> set[str]:
    """Platform services an application adds.

    The services of its [application].compose_files that none of the
    host's [platform].compose_files define. An overlay of a host
    service, such as gpu over cpu's worker, adds none.
    """
    host_names = list(config["platform"]["compose_files"])
    host_services = set().union(*(compose_file_services(n) for n in host_names))

    added = set()

    for name in setting(config, "application", "compose_files", []):
        if name not in host_names:
            added |= compose_file_services(name)

    return added - host_services
