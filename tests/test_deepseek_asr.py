"""DeepSeek public-wire fixtures; synthetic audio is not cloud acceptance."""

import asyncio
import io
import unittest
import wave

from aiohttp import web
from aiohttp.test_utils import TestServer
from test_usage import UsageApiFixture

from openasrportal.domain.asr_protocol import ProviderError
from openasrportal.domain.config import DEEPSEEK_ENDPOINT, public_config, validate_config
from openasrportal.domain.management import contract
from openasrportal.providers.deepseek_asr import DeepSeekProvider
from openasrportal.providers.file_audio import MultipartWav, Recording, RecordingBudget
from openasrportal.providers.registry import definition


class DeepSeekWireTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.requests = []
        self.status = 200
        self.payload = {"request_id": "deepseek-request", "text": "语音识别。Hello!", "duration_ms": 200}
        self.received, self.release = asyncio.Event(), asyncio.Event()

        async def recognize(request):
            self.assertEqual(request.headers["Authorization"], "Bearer fictional-deepseek")
            self.assertNotIn("Transfer-Encoding", request.headers)
            form = await request.post()
            self.assertEqual(set(form), {"file"})
            self.assertEqual(form["file"].content_type, "audio/wav")
            with wave.open(form["file"].file, "rb") as audio:
                self.assertEqual((audio.getnchannels(), audio.getsampwidth(), audio.getframerate()), (1, 2, 16000))
                self.requests.append(audio.readframes(audio.getnframes()))
            form["file"].file.close()
            self.received.set()
            await self.release.wait()
            if self.status != 200:
                return web.Response(status=self.status, text="private upstream details: fictional-deepseek",
                                    headers={"Location": "/redirect-target"})
            return web.json_response(self.payload)

        async def redirected(request):
            self.fail("Audio or credentials were redirected")

        app = web.Application(client_max_size=8 * 1024 * 1024)
        app.router.add_post("/v1/tools/asr", recognize)
        app.router.add_route("*", "/redirect-target", redirected)
        self.server = TestServer(app)
        await self.server.start_server()
        self.providers = []

    async def asyncTearDown(self):
        self.release.set()
        for provider in self.providers:
            await provider.close()
        await self.server.close()

    async def provider(self):
        config = validate_config("deepseek_asr", {"apiKey": "fictional-deepseek"})
        config["endpoint"] = str(self.server.make_url("/v1/tools/asr"))
        provider = DeepSeekProvider(config)
        self.providers.append(provider)
        await provider.open()
        return provider

    async def test_whole_recording_once_with_no_preview_and_response_after_upload(self):
        provider = await self.provider()
        pcm = b"\x01\x00\x02\x00" * 1600
        for offset in range(0, len(pcm), 126):
            await provider.write_audio(pcm[offset:offset + 126])
        self.assertFalse(self.requests)
        receiver = asyncio.create_task(provider.receive())
        try:
            await asyncio.wait_for(provider.finish_input(), 2)
            await asyncio.wait_for(self.received.wait(), 2)
            self.assertFalse(receiver.done())
            self.assertEqual(self.requests, [pcm])
            self.assertEqual(provider.recording.budget.reserved, 0)
            self.release.set()
            events, last = await asyncio.wait_for(receiver, 2)
            self.assertTrue(last)
            self.assertEqual(len(events), 1)
            self.assertTrue(events[0].stable)
            self.assertEqual(events[0].text, self.payload["text"])
            self.assertEqual(events[0].end_ms, 200)
            with self.assertRaises(ProviderError):
                await provider.finish_input()
            self.assertEqual(len(self.requests), 1)
        finally:
            receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)

    async def test_status_classification_no_body_leak_redirect_or_retry(self):
        for status, code, retryable in (
            (401, "UPSTREAM_AUTH_FAILED", False), (403, "UPSTREAM_AUTH_FAILED", False),
            (402, "UPSTREAM_QUOTA_EXHAUSTED", False), (400, "UPSTREAM_INVALID_REQUEST", False),
            (413, "UPSTREAM_INVALID_REQUEST", False), (429, "UPSTREAM_BUSY", True),
            (408, "UPSTREAM_TIMEOUT", True), (504, "UPSTREAM_TIMEOUT", True),
            (503, "UPSTREAM_ERROR", True), (307, "UPSTREAM_ERROR", True),
        ):
            with self.subTest(status=status):
                self.status = status
                self.release.set()
                provider = await self.provider()
                await provider.write_audio(bytes(6400))
                before = len(self.requests)
                with self.assertRaises(ProviderError) as caught:
                    await asyncio.wait_for(provider.finish_input(), 2)
                    await asyncio.wait_for(provider.receive(), 2)
                self.assertEqual((caught.exception.code, caught.exception.retryable), (code, retryable))
                self.assertNotIn("fictional-deepseek", str(caught.exception))
                self.assertEqual(len(self.requests), before + 1)
                await provider.close()

    async def test_invalid_responses_never_produce_finals(self):
        for payload in ([], None, {}, {"request_id": "r", "text": "text", "duration_ms": True},
                        {"request_id": "r", "text": "text", "duration_ms": -1},
                        {"request_id": "r", "text": "text", "duration_ms": 120001},
                        {"request_id": "", "text": "text", "duration_ms": 1},
                        {"request_id": "r", "text": None, "duration_ms": 1},
                        {"request_id": "r", "text": "x" * (4 * 1024 * 1024), "duration_ms": 1}):
            with self.subTest(payload_type=type(payload).__name__):
                self.payload = payload
                self.release.set()
                provider = await self.provider()
                await provider.write_audio(bytes(64))
                with self.assertRaises(ProviderError) as caught:
                    await asyncio.wait_for(provider.finish_input(), 2)
                    await asyncio.wait_for(provider.receive(), 2)
                self.assertEqual(caught.exception.code, "UPSTREAM_PROTOCOL_ERROR")
                self.assertTrue(provider.events.empty())
                await provider.close()

    async def test_empty_transcript_is_valid(self):
        self.payload["text"] = ""
        self.release.set()
        provider = await self.provider()
        await provider.write_audio(bytes(6400))
        await provider.finish_input()
        events, last = await provider.receive()
        self.assertTrue(last)
        self.assertEqual(events[0].text, "")

    async def test_cancel_before_upload_and_while_waiting_releases_resources(self):
        provider = await self.provider()
        await provider.write_audio(bytes(6400))
        await provider.cancel()
        self.assertEqual(self.requests, [])
        self.assertEqual(provider.recording.budget.reserved, 0)
        provider = await self.provider()
        await provider.write_audio(bytes(6400))
        await provider.finish_input()
        await asyncio.wait_for(self.received.wait(), 2)
        await provider.cancel()
        self.assertTrue(provider.request.cancelled())
        self.assertTrue(provider.events.empty())
        self.assertEqual(provider.recording.budget.reserved, 0)
        self.assertEqual(len(self.requests), 1)

    async def test_duration_limit_and_real_multipart_drain(self):
        provider = await self.provider()
        pcm = bytes(120 * 32000)
        await provider.write_audio(pcm)
        with self.assertRaises(ProviderError) as caught:
            await provider.write_audio(bytes(2))
        self.assertEqual(caught.exception.code, "AUDIO_LIMIT")
        wav = b"".join(provider.recording.wav())
        self.assertLess(len(wav), 8 * 1024 * 1024)
        with wave.open(io.BytesIO(wav)) as audio:
            self.assertEqual(audio.getnframes(), 120 * 16000)
        budget = RecordingBudget(4)
        recording = Recording(budget, 4)
        recording.open()
        recording.append(bytes(4))
        body = MultipartWav(recording, {})
        entered, release = asyncio.Event(), asyncio.Event()

        class Writer:
            async def write(self, data):
                pass

            async def drain(self):
                entered.set()
                await release.wait()

        writing = asyncio.create_task(body.write(Writer()))
        try:
            await entered.wait()
            self.assertFalse(body.submitted.is_set())
            self.assertEqual(budget.reserved, 4)
        finally:
            release.set()
            await writing
        self.assertTrue(body.submitted.is_set())
        self.assertEqual(budget.reserved, 0)


class DeepSeekConfigurationTests(unittest.TestCase):
    def test_key_retention_redaction_and_capabilities(self):
        config = validate_config("deepseek_asr", {"apiKey": " fictional "})
        saved = validate_config("deepseek_asr", {"useProxy": True}, config)
        self.assertEqual(saved, {"apiKey": "fictional", "endpoint": DEEPSEEK_ENDPOINT, "useProxy": True})
        self.assertNotIn("apiKey", public_config(saved, "deepseek_asr"))
        self.assertTrue(public_config(saved, "deepseek_asr")["hasApiKey"])
        for patch in ({"apiKey": ""}, {"endpoint": "https://example.com/v1/tools/asr"}, {"useProxy": "true"}):
            with self.assertRaises(ValueError):
                validate_config("deepseek_asr", patch, saved)
        capabilities = definition("deepseek_asr").capabilities(config)
        self.assertEqual(capabilities["limits"]["maxRecordingMs"], 120000)
        self.assertEqual(capabilities["recognition"]["preview"], {"supported": False, "phase": "none"})
        self.assertFalse(capabilities["hotwords"]["supported"])
        self.assertFalse(capabilities["tokenUsage"])
        fields = next(item for item in contract()["providers"] if item["id"] == "deepseek_asr")["fields"]
        self.assertEqual({field["key"] for field in fields}, {"apiKey", "endpoint", "useProxy"})


class DeepSeekSessionTests(UsageApiFixture, unittest.IsolatedAsyncioTestCase):
    async def test_public_limits_snapshot_quota_final_and_cancel(self):
        requests = []

        async def recognize(request):
            form = await request.post()
            with wave.open(form["file"].file, "rb") as audio:
                requests.append(audio.readframes(audio.getnframes()))
            return web.json_response({"request_id": "r", "text": "定稿。", "duration_ms": 100})

        app = web.Application()
        app.router.add_post("/v1/tools/asr", recognize)
        async with TestServer(app) as upstream:
            self.store.save("deepseek", "DeepSeek", "deepseek_asr", {"apiKey": "fictional"})
            providers = []

            def factory(profile):
                provider = DeepSeekProvider({**profile["configuration"],
                                             "endpoint": str(upstream.make_url("/v1/tools/asr"))})
                providers.append(provider)
                return provider

            self.portal.factory = factory
            async with self.client.post(self.url("/v1/sessions"), json={"profileId": "deepseek"}) as response:
                self.assertEqual(response.status, 400)
            for mode in ("empty", "cancel", "quota"):
                async with self.client.post(self.url("/v1/sessions"), json={
                        "profileId": "deepseek", "requiredFeatures": ["effectiveSessionLimits"]}) as response:
                    self.assertEqual(response.status, 201)
                    descriptor = await response.json()
                self.assertEqual(descriptor["limits"]["maxRecordingMs"], 120000)
                self.assertNotIn("fictional", str(descriptor))
                socket = await self.client.ws_connect(
                    self.url(descriptor["streamPath"] + "?ticket=" + descriptor["ticket"]))
                ready = await socket.receive_json()
                self.assertEqual(ready["capabilities"], descriptor["capabilities"])
                self.assertEqual(ready["limits"], descriptor["limits"])
                self.assertFalse(ready["hotwords"]["supported"])
                if mode == "quota":
                    self.store.usage.update_quota("profile", "deepseek", {"remainingSeconds": .1})
                if mode != "empty":
                    await socket.send_bytes(bytes(6400))
                if mode != "quota":
                    await socket.send_json({"type": "session.cancel" if mode == "cancel" else "audio.end"})
                events = await self.terminal(socket)
                self.assertEqual(events[-1]["type"], "session.cancelled" if mode == "cancel" else "session.finished")
                self.assertFalse(any(event["type"] == "transcript.partial" for event in events))
                if mode == "quota":
                    self.assertTrue(events[-1]["truncated"])
                    self.assertEqual(events[-1]["submittedAudioSamples"], 1600)
                    self.assertEqual(events[-1]["finalCount"], 1)
                    self.assertEqual(requests, [bytes(3200)])
                else:
                    self.assertFalse(requests)
                await socket.close()
            self.assertEqual(self.store.usage.quota("profile", "deepseek")["requests"], 1)
            self.assertTrue(all(provider.recording.budget.reserved == 0 for provider in providers))
