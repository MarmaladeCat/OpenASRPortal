"""DeepSeek /v1/tools/asr: one PCM16 WAV upload after recording ends."""

import json

import aiohttp

from ..domain.asr_protocol import ProviderError
from ..domain.transcript import ProviderEvent, protocol_error
from .buffered_file import BufferedFileProvider
from .file_audio import MultipartWav
from .transport import http_options


class DeepSeekProvider(BufferedFileProvider):
    label = "DeepSeek"
    # Canonical mono 16 kHz PCM16, including its WAV header, stays below 8 MiB.
    max_audio_bytes = 120 * 32000
    finish_timeout = 120

    def make_body(self):
        # The API detects language; it accepts no model, prompt or hotwords.
        return MultipartWav(self.recording, {})

    async def recognize(self, body):
        async with aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(
                total=None, sock_connect=10)) as client:
            async with client.post(self.config["endpoint"], data=body, allow_redirects=False,
                                   headers={"Authorization": "Bearer " + self.config["apiKey"]},
                                   **http_options(self.config)) as response:
                if response.status != 200:
                    if response.status == 413:
                        raise ProviderError("DeepSeek 音频文件超过 8 MiB 上限",
                                            code="UPSTREAM_INVALID_REQUEST", retryable=False)
                    if response.status in (408, 504):
                        raise ProviderError("DeepSeek 上传或识别超时，请稍后重试", code="UPSTREAM_TIMEOUT")
                    raise ProviderError.upstream(self.label, response.status)
                raw = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    raw.extend(chunk)
                    if len(raw) > 4 * 1024 * 1024:
                        raise protocol_error()
                try:
                    data = json.loads(raw)
                    duration = data["duration_ms"]
                    if type(duration) is not int or not 0 <= duration <= 120000:
                        raise ValueError()
                    event = ProviderEvent(data["request_id"], 0, 1, data["text"], True,
                                          start_ms=0, end_ms=duration, source="deepseek_asr")
                except (ValueError, KeyError, TypeError):
                    raise protocol_error() from None
                await self.events.put(([event], True))
