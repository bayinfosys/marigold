"""marigold -- CLI for running Marigold applications.

Three nouns
-----------
platform     postgres, api, worker, cache-init. One per host, shared by
             every application, in its own compose project. Configured
             entirely from marigold-host.toml, so it starts, stops and
             reports with no application in hand.
application  a directory or archive holding marigold.toml, models.yaml
             files and application code. Installing one puts it in the
             cache under its name; populating the cache from it writes
             the model catalogue.
instance     an application's running containers, in compose project
             'marigold-<application>'. Started, stopped and inspected
             without touching the platform or any other application.

'marigold app ...' is an alias for 'marigold application ...'. Stopping
an application stops its containers alone; 'marigold platform stop'
stops every application, then the platform.

Layout
------
host_config.py   marigold-host.toml schema, location and compose variables
config.py        the host and application configs, merged
paths.py         the cache layout and its creation
archives.py      writing and extracting application archives
applications.py  identity, declared models, installation, resolution
compose.py       compose projects, environment, invocation
commands.py      the cmd_* functions; the only layer that exits
main.py          the parser
application_config.py  marigold.toml schema and validation
registry_config.py     marigold-registry.toml schema and validation
registry.py            building static registries

The application root is mounted read-only at /app in the executor, so a
flat application runs main.py and a larger one adds modules and
subdirectories as it needs them. Layout beyond marigold.toml is private
to the application -- see APPLICATIONS.md.

This CLI never runs a model or touches torch. cache validate imports
marigold.core.catalogue for schema validation only -- that module's import
chain was checked directly to confirm it has no eager side effects (no
DB connection, no network call) at import time.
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

    plat_status_p = plat_sub.add_parser("status", help="show platform and application container status")
    plat_status_p.set_defaults(func=commands.cmd_platform_status)

    plat_logs_p = plat_sub.add_parser("logs", help="tail platform logs")
    plat_logs_p.add_argument("service", nargs="?", default=None, help="restrict to one service")
    plat_logs_p.add_argument("--no-follow", action="store_true", help="print current logs and exit, don't tail")
    plat_logs_p.set_defaults(func=commands.cmd_platform_logs)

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
    app_logs_p.add_argument("--no-follow", action="store_true", help="print current logs and exit, don't tail")
    app_logs_p.set_defaults(func=commands.cmd_application_logs)

    evaluate_p = app_sub.add_parser(
        "evaluate",
        help="score the application on its evals, with every combination of its models",
    )
    evaluate_p.add_argument("target", nargs="?", default=".", help=TARGET_HELP)
    evaluate_p.add_argument("--dataset", action="append", default=[], metavar="NAME", help="only this dataset; may be repeated")
    evaluate_p.add_argument("--alias", action="append", default=[], metavar="ALIAS=VALUE", help="try this as the alias: a model, or a model type for all of them; may be repeated")
    evaluate_p.add_argument("--limit", type=int, metavar="N", help="only the first N rows of each dataset")
    evaluate_p.add_argument("--add-data", action="append", default=[], metavar="FILE", help="a data.toml of your own, beside the application's")
    evaluate_p.add_argument("--add-models", action="append", default=[], metavar="FILE", help="a models.yaml of your own, beside the application's")
    evaluate_p.set_defaults(func=commands.cmd_application_evaluate)

    evals_p = app_sub.add_parser("evals", help="what is stored of an application's evaluations")
    evals_sub = evals_p.add_subparsers(dest="evals_command", required=True)

    evals_status_p = evals_sub.add_parser("status", help="how far each evaluation has come, and what failed")
    evals_status_p.add_argument("target", nargs="?", default=".", help=TARGET_HELP)
    evals_status_p.set_defaults(func=commands.cmd_evals_status)

    evals_export_p = evals_sub.add_parser("export", help="every row of every evaluation, as CSV")
    evals_export_p.add_argument("target", nargs="?", default=".", help=TARGET_HELP)
    evals_export_p.add_argument("--json", action="store_true", help="as one JSON document, with each run's host, models and data")
    evals_export_p.set_defaults(func=commands.cmd_evals_export)

    create_p = app_sub.add_parser("create", help="build an application archive from a directory")
    create_p.add_argument("target", nargs="?", default=".", help="application directory")
    create_p.add_argument("-o", "--output", default=".", help="output directory, or a filename ending in .tar.gz")
    create_p.add_argument("--version", default="local", help="version in the archive's filename, such as a registry tag (default: local)")
    create_p.set_defaults(func=commands.cmd_application_create)

    install_p = app_sub.add_parser("install", help="install an application from a registry, or an archive file")
    install_p.add_argument("target", help="a name or name@version from a registry, or an archive file")
    install_p.add_argument("--version", default="local", help="version to record, such as the registry tag it came from (default: local)")
    install_p.set_defaults(func=commands.cmd_application_install)

    verify_p = app_sub.add_parser("verify", help="check installed applications' files against their digests")
    verify_p.add_argument("name", nargs="?", default=None, help="installed application name; default: every installed application")
    verify_p.set_defaults(func=commands.cmd_application_verify)

    diff_p = app_sub.add_parser("diff", help="compare two applications file by file")
    diff_p.add_argument("old", help="installed name, application directory or archive")
    diff_p.add_argument("new", help="installed name, application directory or archive")
    diff_p.add_argument("--content", action="store_true", help="show the changes inside changed files (diff -u)")
    diff_p.set_defaults(func=commands.cmd_application_diff)

    list_p = app_sub.add_parser("list", help="list installed applications")
    list_p.set_defaults(func=commands.cmd_application_list)

    uninstall_p = app_sub.add_parser("uninstall", help="remove an installed application")
    uninstall_p.add_argument("name", help="installed application name")
    uninstall_p.set_defaults(func=commands.cmd_application_uninstall)

    # registry
    reg = sub.add_parser("registry", help="the registries this host installs from, and building one")
    reg_sub = reg.add_subparsers(dest="registry_command", required=True)

    reg_add_p = reg_sub.add_parser("add", help="add a registry, searched after those already listed")
    reg_add_p.add_argument("args", nargs="+", metavar="[NAME] URL", help="an optional local name, then the registry's address")
    reg_add_p.set_defaults(func=commands.cmd_registry_add)

    reg_list_p = reg_sub.add_parser("list", help="the registries, in search order")
    reg_list_p.set_defaults(func=commands.cmd_registry_list)

    reg_remove_p = reg_sub.add_parser("remove", help="remove a registry")
    reg_remove_p.add_argument("key", help="the registry's name or address")
    reg_remove_p.set_defaults(func=commands.cmd_registry_remove)

    reg_build_p = reg_sub.add_parser(
        "build",
        help="build a static registry from every application under a root",
    )
    reg_build_p.add_argument(
        "root", nargs="?", default=".",
        help="registry root, holding marigold-registry.toml; every "
             "<root>/<name>/marigold.toml is published (default: .)",
    )
    reg_build_p.add_argument(
        "--version", required=True,
        help="the registry's tag, such as v0.0.6; every application is published under it",
    )
    reg_build_p.add_argument(
        "-o", "--out", default=None,
        help="output directory (default: <root>/dist)",
    )
    reg_build_p.add_argument(
        "--front-page", default=None,
        help="Markdown for registry visitors, overriding [registry].front_page",
    )
    reg_build_p.add_argument(
        "--site", default=None,
        help="site template directory laid over the default, overriding [registry].site",
    )
    reg_build_p.set_defaults(func=commands.cmd_registry_build)

    # config
    cfg = sub.add_parser("config", help="inspect marigold configuration")
    cfg_sub = cfg.add_subparsers(dest="config_command", required=True)

    path_p = cfg_sub.add_parser("path", help=f"print the {HOST_CONFIG_NAME} in use")
    path_p.set_defaults(func=commands.cmd_config_path)

    show_p = cfg_sub.add_parser("show", help="print resolved config and where each value came from")
    show_p.add_argument(
        "target", nargs="?", default=None,
        help=f"{TARGET_HELP}, to include application-level values",
    )
    show_p.set_defaults(func=commands.cmd_config_show)

    # models
    models = sub.add_parser("models", help="the models the platform serves, from the API")
    models_sub = models.add_subparsers(dest="models_command", required=True)

    models_inspect_p = models_sub.add_parser(
        "inspect", help="list the catalogue, or one model's settings, status, usage and events",
    )
    models_inspect_p.add_argument("name", nargs="?", help="one model, such as qwen/qwen3-8b")
    models_inspect_p.set_defaults(func=commands.cmd_models_inspect)

    # cache
    cache = sub.add_parser("cache", help="manage the shared model cache")
    cache_sub = cache.add_subparsers(dest="cache_command", required=True)

    init_p = cache_sub.add_parser("init", help="create the cache layout for this host")
    init_p.set_defaults(func=commands.cmd_cache_init)

    validate_p = cache_sub.add_parser("validate", help="check an application's models.yaml loads cleanly")
    validate_p.add_argument("target", nargs="?", default=".", help=TARGET_HELP)
    validate_p.set_defaults(func=commands.cmd_cache_validate)

    populate_p = cache_sub.add_parser("populate", help="download the models an installed application declares")
    populate_p.add_argument("target", nargs="?", default=".", help="installed application name")
    populate_p.add_argument("--prune", action="store_true", help="remove cached models this application does not declare")
    populate_p.add_argument("--add-models", action="append", default=[], metavar="FILE", help="a models.yaml of your own, downloaded with the application's")
    populate_p.set_defaults(func=commands.cmd_cache_populate)

    list_p = cache_sub.add_parser("list", help="cached model names, one per line")
    list_p.set_defaults(func=commands.cmd_cache_list)

    inspect_p = cache_sub.add_parser("inspect", help="size, revision and file count per cached model")
    inspect_p.add_argument("name", nargs="?", help="one model, such as qwen/qwen3-8b")
    inspect_p.set_defaults(func=commands.cmd_cache_inspect)

    seed_p = cache_sub.add_parser("seed", help="share cached models with the network via torrent (not yet implemented)")
    seed_p.set_defaults(func=commands.cmd_cache_stub)

    return parser


def main():
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(levelname)s:%(name)s:%(message)s",
        stream=sys.stderr,
    )

    args = build_parser().parse_args()

    # One route for the host config: the option sets the variable, and
    # marigold.cli.host_config reads only the variable and the default paths.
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
