"""Disposable admin browser fixture, no upstream connections or real credentials."""

import argparse
import asyncio
import json
import tempfile
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer
from support_auth import portal_for_tests as Portal
from support_localasr import http_capabilities
from test_portal import FakeProvider

from openasrportal.domain.provider_usage import UsageUpdate
from openasrportal.storage.store import Store


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--session-seconds", type=int, default=1800)
    parser.add_argument("--usage-fixture", action="store_true")
    args = parser.parse_args()
    from openasrportal.storage import auth

    auth.SESSION_SECONDS = args.session_seconds
    cache = Path(__file__).resolve().parents[1] / "test-results"
    cache.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="management-ui-", dir=cache) as directory:
        if args.fresh:
            from openasrportal.api.server import Portal as FreshPortal

            portal = FreshPortal(Store(directory), factory=FakeProvider)
        else:
            portal = Portal(Store(directory), "test-asr", "test-admin", factory=FakeProvider)
        if args.usage_fixture:
            portal.store.usage.new_session("ui-usage", None, "ui-fixture", "ui-fixture")
            for report in (UsageUpdate("request", "duration", 12.5), UsageUpdate("item", "unknown", None)):
                portal.store.usage.report_provider_usage("ui-usage", report)
        runner = web.AppRunner(portal.app())
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", args.port)
        await site.start()
        upstream_app = web.Application()
        upstream_app.router.add_get("/v1/service", http_capabilities)
        upstream = TestServer(upstream_app)
        await upstream.start_server()
        print(
            json.dumps(
                {"url": "http://127.0.0.1:" + str(site._server.sockets[0].getsockname()[1]),
                 "localasr": str(upstream.make_url("/api-ws/v1/inference")).replace("http:", "ws:")}
            ),
            flush=True,
        )
        try:
            await asyncio.Event().wait()
        finally:
            await upstream.close()
            await runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
