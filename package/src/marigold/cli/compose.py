"""Docker Compose invocation.

Projects:

    marigold                 platform: postgres, api, worker, cache-init
    marigold-<application>   containers of one application

Projects are separate because compose removes services that a project no
longer declares. They share the marigold-applications network, declared
in docker-compose.core.yaml.

platform_env() builds the platform environment and requires no
application. compose_env() adds the application's identity. An
application's [environment] is passed to its container only, by
run_application_compose().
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
    """Return the default image tag: the package version, without a 'v' prefix."""
    return marigold_version()


def needs_database_server(config: dict) -> bool:
    """Return True if the application requires the local database server."""
    return bool(setting(config, "application", "database")) and not external_url()


def platform_compose_files(config: dict) -> list[str]:
    """Return the platform's compose files.

    [platform].compose_files, then the application's
    [application].compose_files, then the database server if required. Order
    is significant: overlays follow the files they modify.
    """
    names = list(config["platform"]["compose_files"])

    for name in setting(config, "application", "compose_files", []):
        if name not in names:
            names.append(name)

    if needs_database_server(config) and "databases" not in names:
        names.append("databases")

    return names


def application_compose_files(config: dict) -> list[str]:
    """Return the compose files of an application's containers. Not configurable."""
    names = ["executor"]

    if setting(config, "application", "database"):
        names.append("executor-database")

    if needs_database_server(config):
        names.append("database-setup")

    return names


def execution_command(config: dict) -> str | None:
    """Return [execution].command as a string. Lists are joined with shell quoting."""
    command = config.get("execution", {}).get("command")

    if not command:
        return None

    if isinstance(command, (list, tuple)):
        return shlex.join(str(part) for part in command)

    return str(command)


def execution_image(config: dict, tag: str) -> str:
    """Return the application image reference, including tag."""
    return tagged_image(str(config.get("execution", {}).get("image", DEFAULT_EXECUTION_IMAGE)), tag)


def evals_image(config: dict, tag: str) -> str:
    """Return the evals image reference, including tag."""
    return tagged_image(str(config.get("evals", {}).get("image") or DEFAULT_EVALS_IMAGE), tag)


def tagged_image(image: str, tag: str) -> str:
    """Add the platform tag to an image reference.

    References that already have a tag or digest are returned unchanged.
    """
    if "@" in image:
        return image

    # A colon in the last path segment separates a tag; elsewhere, a port
    # (registry:5000/marigold-executor-python).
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
    """Return the environment for the platform's compose files.

    Host settings come from HostConfig.compose_env(). The shell environment
    is retained for secrets (HF_TOKEN, AWS_*, AZURE_*) and for docker.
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

    # Containers run as the host user, which owns the files they write.
    # Postgres and Open WebUI use their own users.
    env["MARIGOLD_USER"] = f"{os.getuid()}:{os.getgid()}"

    return env


def webui_variables(config: dict) -> dict[str, str]:
    """Return the application's variables for Open WebUI.

    Limited to variables named in the webui compose file. Other application
    variables must not enter this environment: docker runs with it on the
    host, where PATH selects the executable.
    """
    if "webui" not in setting(config, "application", "compose_files", []):
        return {}

    text = (files("marigold.compose") / COMPOSE_FILES["webui"]).read_text(encoding="utf-8")
    named = set(re.findall(r"\$\{(\w+)", text))

    return {key: value for key, value in application_variables(config).items() if key in named}


def application_variables(config: dict) -> dict[str, str]:
    """Return the application's [environment] as strings. Booleans are lowercase."""
    return {
        key: str(value).lower() if isinstance(value, bool) else str(value)
        for key, value in config.get("application_environment", {}).items()
    }


def compose_env(application_dir: Path, config: dict) -> dict:
    """Return the platform environment with the application's identity added."""
    env = platform_env(config)

    env["MARIGOLD_APPLICATION_DIR"] = str(application_dir)

    # MARIGOLD_APPLICATION_ID identifies the instance. It equals the name
    # while each application has one instance.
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
    """Run a docker compose command and return its exit status.

    project              default: platform
    compose_file_names   default: platform files
    overlay              additional compose configuration for this command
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
    """Run a docker compose command on the application's containers.

    [environment] is passed in an overlay, because compose files must name
    each variable a container receives.
    """
    name = application_name(application_dir, config)

    # Escape $ to prevent interpolation by compose.
    variables = {key: value.replace("$", "$$") for key, value in application_variables(config).items()}

    return run_compose(
        application_dir, config, extra_args,
        env=env,
        project=application_project(name),
        compose_file_names=application_compose_files(config),
        overlay={"services": {"executor": {"environment": variables}}} if variables else None,
    )


def run_project_compose(project: str, extra_args: list[str]) -> int:
    """Run a docker compose command on a project by name.

    Requires no compose files or environment: down, ps and logs identify
    containers by label. Works for uninstalled applications.
    """
    return subprocess.run(["docker", "compose", "-p", project] + extra_args).returncode


def application_projects() -> list[str]:
    """Return the names of existing application projects, running or stopped."""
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
    """Return the service names in a packaged compose file."""
    filename = COMPOSE_FILES.get(name)

    if filename is None:
        raise ValueError(
            f"unknown compose file '{name}' "
            f"(known: {', '.join(sorted(COMPOSE_FILES))})"
        )

    data = yaml.safe_load((files("marigold.compose") / filename).read_text()) or {}

    return set(data.get("services") or {})


def added_services(config: dict) -> set[str]:
    """Return the platform services an application adds.

    Excludes services defined by the host's own compose files.
    """
    host_names = list(config["platform"]["compose_files"])
    host_services = set().union(*(compose_file_services(n) for n in host_names))

    added = set()

    for name in setting(config, "application", "compose_files", []):
        if name not in host_names:
            added |= compose_file_services(name)

    return added - host_services
