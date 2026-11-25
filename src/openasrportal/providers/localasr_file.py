"""OpenLocalASR public HTTP WAV API, one request after audio.end (no SSE)."""

import json

import aiohttp

from ..domain.asr_protocol import ProviderError
from ..domain.transcript import ProviderEvent, protocol_error
from .buffered_file import BufferedFileProvider
from .file_audio import DataUriBody
from .localasr_common import prepare, session_capabilities
from .transport import http_options


class LocalASRFileProvider(BufferedFileProvider):
    label = "OpenLocalASR HTTP"

    async def prepare_session(self, capabilities=None):
        self.localasr_service, self.options, self.hotword_report = await prepare(self.config, "file")
        self.localasr_capabilities = self.localasr_service["active"]["capabilities"]
        self.finish_timeout = self.localasr_service["recognitionTimeoutMs"] / 1000
        if capabilities is not None:
            return session_capabilities(capabilities, self.localasr_service, "file")

    async def open(self):
        if not hasattr(self, "localasr_service"):
            await self.prepare_session()
        await super().open()

    def make_body(self):
        prefix = ('{"expected_revision":' + json.dumps(self.localasr_service["active"]["revision"]) + ',"input":{"messages":['
                  '{"role":"user","content":[{"type":"input_audio","input_audio":'
                  '{"data":"data:audio/wav;base64,').encode()
        params = {"format": "wav", "sample_rate": "16000", **self.options}
        suffix = b'"}}]}]},"parameters":' + json.dumps(params).encode() + b'}'
        return DataUriBody(self.recording, prefix, suffix)

    async def recognize(self, body):
        options = http_options(self.config)
        async with aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(
                total=None, sock_connect=10)) as client:
            async with client.post(self.config["endpoint"], data=body, allow_redirects=False,
                                   headers={"Authorization": "Bearer " + self.config["apiKey"]},
                                   **options) as response:
                if response.status != 200:
                    if response.status == 409:
                        raw = bytearray()
                        async for chunk in response.content.iter_chunked(4096):
                            raw.extend(chunk)
                            if len(raw) > 4096:
                                raise ProviderError.upstream(self.label, response.status)
                        try:
                            if json.loads(raw).get("code") == "SERVICE_CHANGED":
                                raise ProviderError("OpenLocalASR 当前模型已切换，请重新开始录音",
                                                    code="UPSTREAM_SERVICE_CHANGED", retryable=False)
                        except (ValueError, AttributeError):
                            pass
                    raise ProviderError.upstream(self.label, response.status)
                raw = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    raw.extend(chunk)
                    if len(raw) > 4 * 1024 * 1024:
                        raise protocol_error()
                try:
                    data = json.loads(raw)
                    text = data["output"]["text"]
                    request_id = data["request_id"]
                    event = ProviderEvent(request_id, 0, 1, text, True, source="openlocalasr_file")
                except (ValueError, KeyError, TypeError):
                    raise protocol_error() from None
                await self.events.put(([event], True))
