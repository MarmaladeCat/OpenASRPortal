"""Service composition root; all writable paths are independent of installed code."""

import argparse
import os
import sys

from .paths import data_directory


def application(args):
    """One composition root for foreground, systemd and Windows service hosts."""
    from ..api.server import Portal
    from ..storage.store import Store

    return Portal(Store(args.data_dir), listen_host=args.host).app()


def main():
    if sys.argv[1:2] == ["--provision-local-input"]:
        from .provision import main as provision

        del sys.argv[1]
        return provision()
    if sys.argv[1:2] in (["--settings-local"], ["--settings-remote"]):
        from .onboarding import main as onboarding

        return onboarding(mode=sys.argv.pop(1))
    if sys.argv[1:2] in (["--open-setup"], ["--open-admin"]):
        from .onboarding import main as onboarding

        return onboarding(admin=sys.argv.pop(1) == "--open-admin")
    from aiohttp import web

    parser = argparse.ArgumentParser(description="OpenASRPortal independent speech service")
    parser.epilog = "Settings: --settings-local or --settings-remote [--url URL | --url-file FILE]"
    parser.add_argument("--host", default=os.environ.get("OPENASRPORTAL_HOST", "127.0.0.1"))
    parser.add_argument("--ipv6", action="store_true", help="also bind all IPv6 interfaces")
    parser.add_argument(
        "--reset-admin-password",
        action="store_true",
        help="interactive DB-owner password recovery; does not start HTTP",
    )
    parser.add_argument(
        "--port", type=int, default=int(os.environ.get("OPENASRPORTAL_PORT", "10087"))
    )
    parser.add_argument(
        "--data-dir", default=str(data_directory())
    )
    args = parser.parse_args()
    if args.reset_admin_password:
        from .admin import reset_password

        try:
            reset_password(args.data_dir)
        except ValueError as error:
            parser.error(str(error))
        return
    hosts = list(dict.fromkeys([args.host, "::"])) if args.ipv6 else args.host
    web.run_app(application(args), host=hosts, port=args.port, access_log=None)
