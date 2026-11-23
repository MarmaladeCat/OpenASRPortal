"""Capability-aware hotwords through public HTTP and WS, without product imports."""

import asyncio
import unittest

from aiohttp import web
from aiohttp.test_utils import TestServer
from support_localasr import capabilities

from openasrportal.domain.asr_protocol import ProviderError
from openasrportal.providers.dashscope_asr import DashScopeProvider
from openasrportal.providers.localasr_common import prepare
from openasrportal.providers.localasr_file import LocalASRFileProvider


class LocalCapabilitiesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.mode = "context_prompt"
        self.ready = True
        self.seen = []

        async def discovery(request):
            self.assertEqual(request.headers["Authorization"], "Bearer fixture")
            data = capabilities(self.mode, "served-qwen")
            data["deployments"][0]["status"] = "ready" if self.ready else "loading"
            return web.json_response(data)

        async def ws(request):
            socket = web.WebSocketResponse()
            await socket.prepare(request)
            message = await socket.receive_json()
            self.seen.append(message["payload"]["parameters"])
            await socket.send_json({"header": {"event": "task-started", "task_id": message["header"]["task_id"]}, "payload": {}})
            async for _ in socket:
                pass
            return socket

        async def file(request):
            message = await request.json()
            self.seen.append(message["parameters"])
            return web.json_response({"request_id": "file", "output": {"text": "fixture"}})

        app = web.Application()
        app.router.add_get("/v1/deployments", discovery)
        app.router.add_get("/api-ws/v1/inference", ws)
        app.router.add_post("/file", file)
        self.server = TestServer(app)
        await self.server.start_server()
        self.config = {"endpoint": str(self.server.make_url("/file")), "apiKey": "fixture",
                       "model": "served-qwen", "hotwords": [{"text": "千问", "weight": 4}]}

    async def asyncTearDown(self):
        await self.server.close()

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

    async def test_unsupported_omissions_unready_and_unknown_deployment(self):
        self.mode = "none"
        _, options, report = await prepare(self.config)
        self.assertEqual(options, {})
        self.assertEqual(report["omittedCount"], 1)
        self.assertFalse(report["supported"])
        self.ready = False
        with self.assertRaises(ProviderError):
            await prepare(self.config)
        self.ready = True
        with self.assertRaises(ProviderError):
            await prepare({**self.config, "model": "unknown"})

    async def test_decoder_delimiter_and_count_budget_are_reported(self):
        self.mode = "decoder_bias"
        terms = [{"text": "A/B", "weight": 4}, *[{"text": f"term-{n}", "weight": 4} for n in range(105)]]
        _, options, report = await prepare({**self.config, "hotwords": terms})
        self.assertEqual(len(options["hotwords"]), 100)
        self.assertNotIn("A/B", options["hotwords"])
        self.assertEqual(report["omittedCount"], 6)
