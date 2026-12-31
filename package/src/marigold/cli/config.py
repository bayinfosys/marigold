"""Configuration loading and merging.

    marigold-host.toml   host settings (marigold.cli.host_config)
    marigold.toml        application settings (marigold.cli.application_config)

Host sections: [platform], [storage], [database], [registry], [network],
[resources], [models]. They are rejected in an application config.
[environment] is valid in both and applies to different containers.

All settings are read through these models, or through the merged
dictionary returned by load_config(). Functions raise on error and never
exit.
"""

import tomllib

# PackageNotFoundError refers to the Python distribution package.
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from marigold.cli.application_config import ApplicationConfig, validate_application_config
from marigold.cli.host_config import HostConfig, host_config_path, load_host_config

APPLICATION_CONFIG_NAME = "marigold.toml"

# Host sections, rejected in an application config.
HOST_SECTIONS = tuple(name for name in HostConfig.model_fields if name != "environment")


def marigold_version() -> str:
    """Return the installed marigold version, also the default image tag."""
    try:
        return version("bayis-marigold")
    except PackageNotFoundError:
        return "0.0.0-dev"


def check_application_config(data: dict, path) -> dict:
    """Raise if an application config contains host sections."""
    host = [f"[{s}]" for s in HOST_SECTIONS if s in data]

    if host:
        raise ValueError(
            f"{path}: {', '.join(host)} must be set in marigold-host.toml, "
            "not in an application. An application adds platform services "
            "with [application].compose_files."
        )

    return data


def parse_application_config(text: str, source) -> ApplicationConfig:
    """Parse and validate marigold.toml content. source names it in errors."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"cannot parse {source}: {e}") from e

    check_application_config(data, source)
    return validate_application_config(data, source)


def load_application_config(path: Path) -> ApplicationConfig:
    """Return the validated marigold.toml. A missing file is treated as empty."""
    if not path.exists():
        return ApplicationConfig()

    return parse_application_config(path.read_text(encoding="utf-8"), path)


def load_application_toml(path: Path) -> dict:
    """Return the keys set in an application's marigold.toml."""
    return load_application_config(path).model_dump(exclude_unset=True)


def host_dict(host: HostConfig) -> dict:
    """Return the host config as a dictionary, including defaults."""
    return host.model_dump(mode="json")


def merge_config(host: dict, application: dict) -> dict:
    """Merge host and application sections into one dictionary.

    The host's [environment] is stored as "environment" and the
    application's as "application_environment". They must stay separate: host
    variables enter the docker compose process, where names such as PATH and
    DOCKER_HOST affect the host.
    """
    return {
        **application, **host,
        "application_environment": application.get("environment", {}),
    }


def host_from_config(config: dict) -> HostConfig:
    """Return the HostConfig of a merged config."""
    data = {section: config[section] for section in HOST_SECTIONS if section in config}
    data["environment"] = config.get("environment", {})
    return HostConfig.model_validate(data)


def setting(config: dict, section: str, key: str, default=None):
    """Return a value from a merged config, or the default."""
    return config.get(section, {}).get(key, default)


def load_config(application_dir: Path) -> dict:
    """Return the merged config of an application."""
    application_config_path = application_dir / APPLICATION_CONFIG_NAME

    if not application_config_path.exists():
        raise FileNotFoundError(
            f"no {APPLICATION_CONFIG_NAME} found in {application_dir} "
            "-- doesn't look like a marigold application"
        )

    host = host_dict(load_host_config())
    application = load_application_toml(application_config_path)

    return merge_config(host, application)


def load_platform_config() -> dict:
    """Return the host config as a merged config without an application."""
    return host_dict(load_host_config())


def host_keys_set(path: Path | None) -> dict[str, set[str]]:
    """Return the keys set in the host config file, by section."""
    if path is None:
        return {}

    host = load_host_config(path)
    keys = {}

    for section in HostConfig.model_fields:
        value = getattr(host, section)
        if isinstance(value, dict):
            keys[section] = set(value)
        elif isinstance(value, list):
            keys[section] = {"entries"} if section in host.model_fields_set else set()
        else:
            keys[section] = set(value.model_fields_set)

    return keys


__all__ = [
    "APPLICATION_CONFIG_NAME",
    "HOST_SECTIONS",
    "HostConfig",
    "check_application_config",
    "host_config_path",
    "host_dict",
    "host_from_config",
    "host_keys_set",
    "load_application_config",
    "load_application_toml",
    "load_config",
    "load_host_config",
    "load_platform_config",
    "marigold_version",
    "merge_config",
    "parse_application_config",
    "setting",
]
