"""公共 DashScope WebSocket 客户端，用于远程访问独立 OpenLocalASR 服务。"""

import asyncio
import json
import uuid

from websockets.exceptions import InvalidStatusCode

from ..domain.asr_protocol import ProviderError
from ..domain.transcript import ResultEmitter, protocol_error
from .base import StreamingProvider
from .localasr_common import prepare, session_capabilities
from .transport import connect


class DashScopeProvider(StreamingProvider):
    label = "OpenLocalASR"
    text_processing = "native"
    finish_timeout = 60

    def __init__(self, config):
        self.config = config
        self.socket = None
        self.task_id = str(uuid.uuid4())
        self.results = ResultEmitter()
        self.ending = False

    def command(self, action, payload):
        return json.dumps(
            {
                "header": {"action": action, "task_id": self.task_id, "streaming": "duplex"},
                "payload": payload,
            }
        )

    def parse(self, raw):
        try:
            message = json.loads(raw)
            header = message["header"]
            if header.get("task_id") != self.task_id:
                raise ValueError("task mismatch")
            if header.get("event") == "task-failed":
                if header.get("error_code") == "SERVICE_CHANGED":
                    raise ProviderError("OpenLocalASR 当前模型已切换，请重新开始录音",
                                        code="UPSTREAM_SERVICE_CHANGED", retryable=False)
                # 不回显任意上游正文（可能含输入数据），明确提示服务与模型检查方向。
                raise ProviderError(
                    "OpenLocalASR 任务失败，请检查当前模型是否就绪及音频参数"
                )
            return header.get("event"), message.get("payload", {})
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ProviderError("OpenLocalASR 返回了无效的 DashScope 任务事件") from None

    async def prepare_session(self, capabilities=None):
        self.localasr_service, options, self.hotword_report = await prepare(self.config)
        self.localasr_capabilities = self.localasr_service["active"]["capabilities"]
        self.options = options
        self.finish_timeout = self.localasr_service["recognitionTimeoutMs"] / 1000
        if capabilities is not None:
            return session_capabilities(capabilities, self.localasr_service, "realtime")

    async def open(self):
        if not hasattr(self, "localasr_service"):
            await self.prepare_session()
        try:
            self.socket = await connect(
                self.config["endpoint"],
                use_proxy=self.config.get("useProxy", False), proxy=self.config.get("_proxy"),
                extra_headers={
                    "Authorization": "Bearer " + self.config["apiKey"],
                },
                open_timeout=6,
                close_timeout=1,
                max_size=4 * 1024 * 1024,
            )
        except InvalidStatusCode as error:
            raise ProviderError.upstream("OpenLocalASR", error.status_code) from None
        await self.socket.send(
            self.command(
                "run-task",
                {
                    "task_group": "audio",
                    "task": "asr",
                    "function": "recognition",
                    "expected_revision": self.localasr_service["active"]["revision"],
                    "parameters": {"format": "pcm", "sample_rate": 16000, **self.options},
                    "input": {},
                },
            )
        )
        kind, _ = self.parse(await asyncio.wait_for(self.socket.recv(), 8))
        if kind != "task-started":
            raise ProviderError("OpenLocalASR 未确认任务启动")

    async def send_audio(self, pcm, last=False):
        if self.ending:
            raise ProviderError("OpenLocalASR 音频已经结束")
        if pcm:
            await self.socket.send(pcm)
        if last:
            self.ending = True
            await self.socket.send(self.command("finish-task", {"input": {}}))

    async def receive(self):
        kind, payload = self.parse(await self.socket.recv())
        if kind == "task-finished":
            if not self.ending:
                raise ProviderError("OpenLocalASR 未返回最终分句，文字已保留供核对")
            self.results.finish()
            return [], True
        if kind != "result-generated":
            return [], False
        try:
            sentence = payload["output"]["sentence"]
            if sentence.get("heartbeat"):
                return [], False
            identity, final = sentence["sentence_id"], sentence["sentence_end"]
            # The public OpenLocalASR protocol numbers sentences from one.
            if type(identity) is not int or identity < 1 or type(final) is not bool:
                raise ValueError()
            return self.results.replace(
                f"{self.task_id}:{identity}", identity - 1, sentence["text"], stable=final,
                start=sentence.get("begin_time"), end=sentence.get("end_time"), source="dashscope",
            ), False
        except (ValueError, KeyError, TypeError, AttributeError):
            raise protocol_error() from None

    async def close(self):
        if self.socket:
            await self.socket.close()
