"""marigold command-line interface.

Terms:

platform      postgres, api, worker, cache-init. One per host, configured
              by marigold-host.toml.
application   directory or archive with marigold.toml, models.yaml files
              and code. Installed into the cache by name.
instance      running containers of an application, in compose project
              'marigold-<application>'.

'marigold app' is an alias of 'marigold application'.

Modules:

main.py                argument parser
commands.py            command implementations; the only layer that exits
application_config.py  marigold.toml schema
host_config.py         marigold-host.toml schema
config.py              merged configuration
applications.py        identity, installation, resolution
archives.py            archive creation and extraction
manifest.py            file manifests and digests
compose.py             compose projects and environment
databases.py           application databases
paths.py               cache layout
registries.py          registry lookup and download
registry.py            static registry build
registry_config.py     marigold-registry.toml schema

The CLI does not import torch or run models.
"""

import argparse
import logging
import os
import sys

import httpx

from marigold.cli import commands
from marigold.cli.config import marigold_version
from marigold.cli.host_config import HOST_CONFIG_ENV, HOST_CONFIG_NAME
from marigold.cli.paths import CacheNotWritable


logging.getLogger("httpx").setLevel(logging.WARNING)


TARGET_HELP = "installed application name, directory, or archive"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="marigold")
    parser.add_argument(
        "--version", action="version", version=f"marigold {marigold_version()}"
    )
    parser.add_argument(
        "--host-config", metavar="PATH", default=None,
        help=f"host config file; sets ${HOST_CONFIG_ENV}. Default: ./{HOST_CONFIG_NAME}, "
        f"then ~/.marigold/{HOST_CONFIG_NAME}",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # platform
    plat = sub.add_parser("platform", help="manage the shared platform")
    plat_sub = plat.add_subparsers(dest="platform_command", required=True)

    plat_start_p = plat_sub.add_parser("start", help="start the platform")
    plat_start_p.add_argument(
        "target", nargs="?", default=None,
        help=f"optional application whose compose files to add ({TARGET_HELP})",
    )
    plat_start_p.set_defaults(func=commands.cmd_platform_start)

    plat_stop_p = plat_sub.add_parser("stop", help="stop every application, then the platform")
    plat_stop_p.set_defaults(func=commands.cmd_platform_stop)

    plat_logs_p = plat_sub.add_parser("logs", help="tail platform logs")
    plat_logs_p.add_argument("service", nargs="?", default=None, help="restrict to one service")
    plat_logs_p.add_argument("--no-follow", action="store_true", help="print current logs and exit")
    plat_logs_p.set_defaults(func=commands.cmd_platform_logs)

    # status
    status = sub.add_parser("status", help="show platform state and usage")
    status_sub = status.add_subparsers(dest="status_command", required=True)

    status_platform_p = status_sub.add_parser("platform", help="show containers, version and workers")
    status_platform_p.set_defaults(func=commands.cmd_status_platform)

    status_queues_p = status_sub.add_parser("queues", help="show waiting and running requests of each model")
    status_queues_p.add_argument(
        "--period", type=int, metavar="SECONDS", default=300,
        help="period over which requests are counted; default 300",
    )
    status_queues_p.add_argument("--all", action="store_true", help="include models without requests in the period")
    status_queues_p.set_defaults(func=commands.cmd_status_queues)

    def usage_filters(default) -> argparse.ArgumentParser:
        parent = argparse.ArgumentParser(add_help=False, argument_default=default)
        parent.add_argument("--model", metavar="NAME", help="model name")
        parent.add_argument("--application", metavar="NAME", help="application id")
        parent.add_argument("--since", metavar="TIME", help="earliest time, ISO 8601; UTC unless a zone is given")
        parent.add_argument("--until", metavar="TIME", help="end of the period, exclusive")
        return parent

    usage_p = status_sub.add_parser(
        "usage", parents=[usage_filters(None)], help="show usage of each model and application",
    )
    usage_p.set_defaults(func=commands.cmd_status_usage)
    usage_sub = usage_p.add_subparsers(dest="usage_command")

    # SUPPRESS keeps the values of options given before "export".
    usage_export_p = usage_sub.add_parser(
        "export", parents=[usage_filters(argparse.SUPPRESS)], help="export one record per request",
    )
    usage_export_p.add_argument("--json", action="store_true", help="JSON; the default is CSV")
    usage_export_p.set_defaults(func=commands.cmd_status_usage_export)

    # application: build, install and run
    app = sub.add_parser(
        "application",
        aliases=["app"],
        help="build, install and run applications",
    )
    app_sub = app.add_subparsers(dest="application_command", required=True)

    for name, fn, help_text in [
        ("start", commands.cmd_application_start, "start the platform and the application"),
        ("stop", commands.cmd_application_stop, "stop the application, leaving the platform up"),
        ("status", commands.cmd_application_status, "show container status"),
    ]:
        p = app_sub.add_parser(name, help=help_text)
        p.add_argument("target", nargs="?", default=".", help=TARGET_HELP)
        p.set_defaults(func=fn)

    app_logs_p = app_sub.add_parser("logs", help="tail application logs")
    app_logs_p.add_argument("target", nargs="?", default=".", help=TARGET_HELP)
    app_logs_p.add_argument("service", nargs="?", default=None, help="restrict to one service")
    app_logs_p.add_argument("--no-follow", action="store_true", help="print current logs and exit")
    app_logs_p.set_defaults(func=commands.cmd_application_logs)

    evaluate_p = app_sub.add_parser(
        "evaluate",
        help="evaluate the application's models: send the requests, or score the results",
    )
    evaluate_p.add_argument("target", nargs="?", default=".", help=TARGET_HELP)
    evaluate_p.add_argument("--dataset", action="append", default=[], metavar="NAME", help="dataset to run; repeatable")
    evaluate_p.add_argument("--alias", action="append", default=[], metavar="ALIAS=VALUE", help="model, or model type, for an alias; repeatable")
    evaluate_p.add_argument("--limit", type=int, metavar="N", help="submit the first N rows; all documents are loaded")
    evaluate_p.add_argument("--add-data", action="append", default=[], metavar="FILE", help="additional data.toml; repeatable")
    evaluate_p.add_argument("--add-models", action="append", default=[], metavar="FILE", help="additional models.yaml; repeatable")
    evaluate_p.set_defaults(func=commands.cmd_application_evaluate)

    evals_p = app_sub.add_parser("evals", help="stored evaluation results")
    evals_sub = evals_p.add_subparsers(dest="evals_command", required=True)

    evals_status_p = evals_sub.add_parser("status", help="show progress and failures")
    evals_status_p.add_argument("target", nargs="?", default=".", help=TARGET_HELP)
    evals_status_p.set_defaults(func=commands.cmd_evals_status)

    evals_export_p = evals_sub.add_parser("export", help="export all rows as CSV or JSON")
    evals_export_p.add_argument("target", nargs="?", default=".", help=TARGET_HELP)
    evals_export_p.add_argument("--json", action="store_true", help="JSON, including host, models and dataset")
    evals_export_p.set_defaults(func=commands.cmd_evals_export)

    create_p = app_sub.add_parser("create", help="build an application archive from a directory")
    create_p.add_argument("target", nargs="?", default=".", help="application directory")
    create_p.add_argument("-o", "--output", default=".", help="output directory, or a filename ending in .tar.gz")
    create_p.add_argument("--version", default="local", help="version in the archive filename (default: local)")
    create_p.set_defaults(func=commands.cmd_application_create)

    install_p = app_sub.add_parser("install", help="install from a registry or archive")
    install_p.add_argument("target", help="name, name@version or archive file")
    install_p.add_argument("--version", default="local", help="version to record (default: local)")
    install_p.set_defaults(func=commands.cmd_application_install)

    verify_p = app_sub.add_parser("verify", help="verify installed files against their digests")
    verify_p.add_argument("name", nargs="?", default=None, help="installed application name (default: all)")
    verify_p.set_defaults(func=commands.cmd_application_verify)

    diff_p = app_sub.add_parser("diff", help="compare the files of two applications")
    diff_p.add_argument("old", help="installed name, application directory or archive")
    diff_p.add_argument("new", help="installed name, application directory or archive")
    diff_p.add_argument("--content", action="store_true", help="show content changes (diff -u)")
    diff_p.set_defaults(func=commands.cmd_application_diff)

    list_p = app_sub.add_parser("list", help="list installed applications")
    list_p.set_defaults(func=commands.cmd_application_list)

    uninstall_p = app_sub.add_parser("uninstall", help="remove an installed application")
    uninstall_p.add_argument("name", help="installed application name")
    uninstall_p.set_defaults(func=commands.cmd_application_uninstall)

    # registry
    reg = sub.add_parser("registry", help="manage and build registries")
    reg_sub = reg.add_subparsers(dest="registry_command", required=True)

    reg_add_p = reg_sub.add_parser("add", help="add a registry to the end of the search order")
    reg_add_p.add_argument("args", nargs="+", metavar="[NAME] URL", help="optional label and registry address")
    reg_add_p.set_defaults(func=commands.cmd_registry_add)

    reg_list_p = reg_sub.add_parser("list", help="list registries in search order")
    reg_list_p.set_defaults(func=commands.cmd_registry_list)

    reg_remove_p = reg_sub.add_parser("remove", help="remove a registry")
    reg_remove_p.add_argument("key", help="registry name or address")
    reg_remove_p.set_defaults(func=commands.cmd_registry_remove)

    reg_build_p = reg_sub.add_parser(
        "build",
        help="build a static registry",
    )
    reg_build_p.add_argument(
        "root", nargs="?", default=".",
        help="registry root, holding marigold-registry.toml; every "
             "<root>/<name>/marigold.toml is published (default: .)",
    )
    reg_build_p.add_argument(
        "--version", required=True,
        help="registry tag, applied to every application, e.g. v0.0.6",
    )
    reg_build_p.add_argument(
        "-o", "--out", default=None,
        help="output directory (default: <root>/dist)",
    )
    reg_build_p.add_argument(
        "--front-page", default=None,
        help="front page Markdown; overrides [registry].front_page",
    )
    reg_build_p.add_argument(
        "--site", default=None,
        help="site template directory; overrides [registry].site",
    )
    reg_build_p.set_defaults(func=commands.cmd_registry_build)

    # config
    cfg = sub.add_parser("config", help="inspect marigold configuration")
    cfg_sub = cfg.add_subparsers(dest="config_command", required=True)

    path_p = cfg_sub.add_parser("path", help=f"print the {HOST_CONFIG_NAME} in use")
    path_p.set_defaults(func=commands.cmd_config_path)

    show_p = cfg_sub.add_parser("show", help="print resolved configuration and sources")
    show_p.add_argument(
        "target", nargs="?", default=None,
        help=f"{TARGET_HELP}, to include application-level values",
    )
    show_p.set_defaults(func=commands.cmd_config_show)

    # models
    models = sub.add_parser("models", help="inspect models served by the platform")
    models_sub = models.add_subparsers(dest="models_command", required=True)

    models_inspect_p = models_sub.add_parser(
        "inspect", help="list models, or show details of one",
    )
    models_inspect_p.add_argument("name", nargs="?", help="one model, such as qwen/qwen3-8b")
    models_inspect_p.set_defaults(func=commands.cmd_models_inspect)

    # cache
    cache = sub.add_parser("cache", help="manage the shared model cache")
    cache_sub = cache.add_subparsers(dest="cache_command", required=True)

    init_p = cache_sub.add_parser("init", help="create the cache layout for this host")
    init_p.set_defaults(func=commands.cmd_cache_init)

    validate_p = cache_sub.add_parser("validate", help="validate an application's models.yaml")
    validate_p.add_argument("target", nargs="?", default=".", help=TARGET_HELP)
    validate_p.set_defaults(func=commands.cmd_cache_validate)

    populate_p = cache_sub.add_parser("populate", help="download an application's models")
    populate_p.add_argument("target", nargs="?", default=".", help="installed application name")
    populate_p.add_argument("--prune", action="store_true", help="remove cached models not declared by this application")
    populate_p.add_argument("--add-models", action="append", default=[], metavar="FILE", help="additional models.yaml; repeatable")
    populate_p.set_defaults(func=commands.cmd_cache_populate)

    list_p = cache_sub.add_parser("list", help="list cached model names")
    list_p.set_defaults(func=commands.cmd_cache_list)

    inspect_p = cache_sub.add_parser("inspect", help="show size, revision and file count per model")
    inspect_p.add_argument("name", nargs="?", help="one model, such as qwen/qwen3-8b")
    inspect_p.set_defaults(func=commands.cmd_cache_inspect)

    seed_p = cache_sub.add_parser("seed", help="share cached models by torrent (not implemented)")
    seed_p.set_defaults(func=commands.cmd_cache_stub)

    return parser


def main():
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(levelname)s:%(name)s:%(message)s",
        stream=sys.stderr,
    )

    args = build_parser().parse_args()

    # marigold.cli.host_config reads the path from this variable.
    if args.host_config:
        os.environ[HOST_CONFIG_ENV] = args.host_config

    try:
        args.func(args)
    except BrokenPipeError:         # what reads the output has had enough
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
    except KeyboardInterrupt:
        print("\nmarigold: interrupted", file=sys.stderr)
        sys.exit(130)
    except (
        FileNotFoundError,
        NotImplementedError,
        PermissionError,
        ValueError,
        CacheNotWritable,
        LookupError,
        httpx.HTTPError,
    ) as e:
        print(f"marigold: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
