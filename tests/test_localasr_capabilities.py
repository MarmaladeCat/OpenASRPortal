"""Capability-aware hotwords through public HTTP and WS, without product imports."""

import asyncio
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer
from support_auth import portal_for_tests
from support_localasr import capabilities

from openasrportal.domain.asr_protocol import ProviderError
from openasrportal.domain.config import migrate_config, validate_config
from openasrportal.domain.management import contract
from openasrportal.providers.dashscope_asr import DashScopeProvider
from openasrportal.providers.localasr_common import discover, prepare, session_capabilities
from openasrportal.providers.localasr_file import LocalASRFileProvider
from openasrportal.providers.registry import definition
from openasrportal.storage.store import Store


class LocalCapabilitiesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.mode = "context_prompt"
        self.ready = True
        self.seen = []
        self.model = "served-qwen"
        self.inference = "offline_segments"
        self.status = 200
        self.invalid = False
        self.changed = False
        self.discoveries = 0
        self.discovery_gate = None
        self.discovery_started = asyncio.Event()

        async def discovery(request):
            self.discoveries += 1
            self.discovery_started.set()
            if self.discovery_gate is not None:
                await self.discovery_gate.wait()
            self.assertEqual(request.headers["Authorization"], "Bearer fixture")
            data = capabilities(self.mode, self.model)
            data["status"] = "ready" if self.ready else "loading"
            data["active"]["capabilities"]["inference"] = self.inference
            return web.json_response({} if self.invalid else data, status=self.status)

        async def ws(request):
            socket = web.WebSocketResponse()
            await socket.prepare(request)
            message = await socket.receive_json()
            self.assertNotIn("model", message["payload"])
            self.assertEqual(message["payload"]["expected_revision"], "fixture-revision")
            self.seen.append(message["payload"]["parameters"])
            if self.changed:
                await socket.send_json({"header": {"event": "task-failed", "task_id": message["header"]["task_id"],
                                                   "error_code": "SERVICE_CHANGED"}})
                return socket
            await socket.send_json({"header": {"event": "task-started", "task_id": message["header"]["task_id"]}, "payload": {}})
            async for _ in socket:
                pass
            return socket

        async def file(request):
            message = await request.json()
            self.assertNotIn("model", message)
            self.assertEqual(message["expected_revision"], "fixture-revision")
            self.seen.append(message["parameters"])
            if self.changed:
                response = web.StreamResponse(status=409, headers={"Content-Type": "application/json"})
                await response.prepare(request)
                for chunk in (b'{"code":', b'"SERVICE_CHANGED"}'):
                    await response.write(chunk)
                    await asyncio.sleep(0.01)
                return response
            return web.json_response({"request_id": "file", "output": {"text": "fixture"}})

        app = web.Application()
        app.router.add_get("/v1/service", discovery)
        app.router.add_get("/api-ws/v1/inference", ws)
        app.router.add_post("/file", file)
        app.router.add_post("/api/v1/services/aigc/multimodal-generation/generation", file)
        self.server = TestServer(app)
        await self.server.start_server()
        self.config = {"endpoint": str(self.server.make_url("/file")), "apiKey": "fixture",
                       "hotwords": [{"text": "千问", "weight": 4}]}

    async def asyncTearDown(self):
        await self.server.close()

    @asynccontextmanager
    async def portal_client(self, provider="openlocalasr", max_sessions=8):
        Path("test-results").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir="test-results") as directory:
            store = Store(directory)
            endpoint = str(self.server.make_url("/api/v1/services/aigc/multimodal-generation/generation")) \
                if provider.endswith("_file") else \
                str(self.server.make_url("/api-ws/v1/inference")).replace("http:", "ws:")
            store.save("local", "Local", provider, {"endpoint": endpoint, "apiKey": "fixture"})
            portal = portal_for_tests(store, "client-key", "administrator-fixture", max_sessions=max_sessions)
            async with TestServer(portal.app()) as server, ClientSession(
                server.make_url("/"), headers={"Authorization": "Bearer client-key"}
            ) as client:
                yield portal, client

    async def test_allocation_and_ready_freeze_discovery_for_both_transports(self):
        for provider in ("openlocalasr", "openlocalasr_file"):
            self.invalid = False
            async with self.portal_client(provider) as (portal, client):
                before = self.discoveries
                async with client.post("/v1/sessions", json={
                    "profileId": "local", "requiredFeatures": ["effectiveSessionLimits"]
                }) as response:
                    self.assertEqual(response.status, 201)
                    descriptor = await response.json()
                self.assertFalse(descriptor["capabilities"]["discoveryPending"])
                self.assertEqual(self.discoveries, before + 1)
                prepared = portal.sessions[descriptor["sessionId"]].provider
                # Starting the transport must reuse this snapshot even if discovery now fails.
                self.invalid = True
                async with client.ws_connect(descriptor["streamPath"] + "?ticket=" + descriptor["ticket"]) as ws:
                    ready = await ws.receive_json(timeout=3)
                    self.assertEqual(ready["type"], "session.ready")
                    self.assertEqual(ready["capabilities"], descriptor["capabilities"])
                    self.assertEqual(ready["limits"], descriptor["limits"])
                    self.assertEqual(ready["upstreamService"]["active"]["revision"], "fixture-revision")
                    self.assertIs(portal.sessions[descriptor["sessionId"]].provider, prepared)
                    self.assertEqual(self.discoveries, before + 1)
                    await ws.send_json({"type": "session.cancel"})

    async def test_discovery_failure_creates_no_lease_or_audio_request(self):
        async with self.portal_client() as (portal, client):
            self.invalid = True
            async with client.post("/v1/sessions", json={"profileId": "local"}) as response:
                self.assertEqual(response.status, 502)
                self.assertEqual((await response.json())["error"]["code"], "UPSTREAM_ERROR")
            self.assertFalse(portal.sessions)
            self.assertFalse(self.seen)
            self.invalid = False
            async with client.post("/v1/sessions", json={"profileId": "local"}) as response:
                self.assertEqual(response.status, 201)

    async def test_concurrent_allocation_rechecks_idempotency_and_capacity(self):
        async with self.portal_client(max_sessions=1) as (portal, client):
            self.discovery_gate = asyncio.Event()

            async def allocate(request_id):
                async with client.post("/v1/sessions", json={
                    "profileId": "local", "clientRequestId": request_id
                }) as response:
                    return response.status, await response.json()

            first = asyncio.create_task(allocate("same"))
            await asyncio.wait_for(self.discovery_started.wait(), 2)
            duplicate = asyncio.create_task(allocate("same"))
            other = asyncio.create_task(allocate("other"))
            self.discovery_gate.set()
            (status, descriptor), repeated, rejected = await asyncio.gather(first, duplicate, other)
            self.assertEqual(status, 201)
            self.assertEqual(repeated[0], 201)
            self.assertEqual(repeated[1]["sessionId"], descriptor["sessionId"])
            self.assertEqual(rejected[0], 429)
            self.assertEqual(rejected[1]["error"]["code"], "UPSTREAM_BUSY")
            self.assertEqual(len(portal.sessions), 1)
            self.assertEqual(self.discoveries, 1)

    async def test_ws_and_file_forward_same_unweighted_session_terms(self):
        ws = DashScopeProvider({**self.config, "endpoint": str(self.server.make_url("/api-ws/v1/inference")).replace("http:", "ws:")})
        file = LocalASRFileProvider(dict(self.config))
        try:
            await ws.open()
            await file.open()
            await file.write_audio(bytes(6400))
            await file.finish_input()
            await asyncio.wait_for(file.receive(), 3)
            self.assertEqual([item["hotwords"] for item in self.seen], [["千问"], ["千问"]])
            self.assertFalse(ws.hotword_report["weightsApplied"])
            self.assertEqual(file.hotword_report["appliedCount"], 1)
        finally:
            await ws.close()
            await file.close()

    async def test_unsupported_omissions_unready_and_active_model_switch(self):
        self.mode = "none"
        _, options, report = await prepare(self.config)
        self.assertEqual(options, {})
        self.assertEqual(report["omittedCount"], 1)
        self.assertFalse(report["supported"])
        self.ready = False
        with self.assertRaises(ProviderError):
            await prepare(self.config)
        self.ready = True
        self.model = "changed-by-server"
        service, _, _ = await prepare({**self.config, "model": "obsolete-client-selection"})
        self.assertEqual(service["active"]["model"], self.model)

    async def test_discovery_reports_loading_without_claiming_recognition_ready(self):
        self.ready = False
        self.assertEqual((await discover(self.config))["status"], "loading")
        with self.assertRaises(ProviderError):
            await prepare(self.config)

    async def test_invalid_and_old_servers_fail_without_guessing_model(self):
        for self.status in (401, 404, 500):
            with self.assertRaises(ProviderError):
                await discover(self.config)
        self.status, self.invalid = 200, True
        with self.assertRaises(ProviderError):
            await discover(self.config)

    async def test_revision_conflicts_do_not_replay_or_switch_models(self):
        file = LocalASRFileProvider(dict(self.config))
        try:
            await file.open()
            self.changed = True
            await file.write_audio(bytes(6400))
            await file.finish_input()
            with self.assertRaises(ProviderError) as raised:
                await asyncio.wait_for(file.receive(), 3)
            self.assertEqual(raised.exception.code, "UPSTREAM_SERVICE_CHANGED")
            self.assertFalse(raised.exception.retryable)
            self.assertEqual(len(self.seen), 1)
        finally:
            await file.close()
        ws = DashScopeProvider({**self.config, "endpoint":
            str(self.server.make_url("/api-ws/v1/inference")).replace("http:", "ws:")})
        try:
            with self.assertRaises(ProviderError) as raised:
                await ws.open()
            self.assertEqual(raised.exception.code, "UPSTREAM_SERVICE_CHANGED")
            self.assertFalse(raised.exception.retryable)
            self.assertEqual(len(self.seen), 2)
        finally:
            await ws.close()

    async def test_ready_capabilities_distinguish_processing_and_file_limits(self):
        for self.inference, processing in (("native_streaming", "online"), ("offline_segments", "segmented")):
            service = await discover(self.config)
            caps = session_capabilities(definition("openlocalasr").capabilities({}), service, "realtime")
            self.assertEqual(caps["recognition"]["processingMode"], processing)
            self.assertEqual(caps["recognition"]["preview"]["phase"], "during_capture")
        service["interfaces"]["file"]["maxRecordingMs"] = 30000
        caps = session_capabilities(definition("openlocalasr_file").capabilities({}), service, "file")
        self.assertEqual(caps["limits"]["maxRecordingMs"], 30000)
        self.assertFalse(caps["partialResults"])

    def test_configuration_migration_and_forms_have_no_model_selector(self):
        for name in ("openlocalasr", "openlocalasr_file"):
            previous = {"apiKey": "fixture", "model": "obsolete", "useProxy": True}
            self.assertNotIn("model", migrate_config(name, previous))
            config = validate_config(name, {}, previous)
            self.assertNotIn("model", config)
            self.assertEqual(config["apiKey"], "fixture")
            self.assertTrue(config["useProxy"])
            fields = next(p["fields"] for p in contract()["providers"] if p["id"] == name)
            self.assertNotIn("model", [field["key"] for field in fields])

    async def test_decoder_delimiter_and_count_budget_are_reported(self):
        self.mode = "decoder_bias"
        terms = [{"text": "A/B", "weight": 4}, *[{"text": f"term-{n}", "weight": 4} for n in range(105)]]
        _, options, report = await prepare({**self.config, "hotwords": terms})
        self.assertEqual(len(options["hotwords"]), 100)
        self.assertNotIn("A/B", options["hotwords"])
        self.assertEqual(report["omittedCount"], 6)
