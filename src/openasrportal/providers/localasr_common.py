"""Discover the active LocalASR service; never select or activate a deployment."""

import json
from urllib.parse import urlsplit, urlunsplit

import aiohttp

from ..domain.asr_protocol import ProviderError
from .transport import http_options


async def discover(config):
    url = urlsplit(config["endpoint"])
    prefix = url.path.split("/api-ws/v1/inference")[0] if "/api-ws/v1/inference" in url.path else \
        url.path.split("/api/v1/services/")[0] if "/api/v1/services/" in url.path else ""
    endpoint = urlunsplit(("https" if url.scheme in {"https", "wss"} else "http",
                          url.netloc, prefix + "/v1/service", "", ""))
    async with aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(total=6)) as client:
        async with client.get(endpoint, allow_redirects=False,
                              headers={"Authorization": "Bearer " + config["apiKey"]},
                              **http_options(config)) as response:
            if response.status == 404:
                raise ProviderError("OpenLocalASR 缺少服务发现接口，请升级服务端")
            if response.status != 200:
                raise ProviderError.upstream("OpenLocalASR capabilities", response.status)
            raw = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                raw.extend(chunk)
                if len(raw) > 1024 * 1024:
                    raise ProviderError("OpenLocalASR 模型能力响应过大")
    try:
        data = json.loads(raw)
        if (data["service"] != "OpenLocalASR" or type(data["protocolVersion"]) is not int
                or data["protocolVersion"] != 1 or data["selection"] != "active"
                or data["servingMode"] not in {"single", "shared"}
                or data["status"] not in {"unconfigured", "preparing", "loading", "ready", "error", "draining"}
                or data["audio"] != {"encoding": "pcm_s16le", "sampleRate": 16000, "channels": 1}):
            raise ValueError()
        interfaces = data["interfaces"]
        if (interfaces["realtime"]["path"] != "/api-ws/v1/inference"
                or interfaces["file"]["path"] != "/api/v1/services/aigc/multimodal-generation/generation"
                or type(interfaces["file"]["maxRecordingMs"]) is not int
                or not 1 <= interfaces["file"]["maxRecordingMs"] <= 60000
                or type(data["recognitionTimeoutMs"]) is not int
                or not 1000 <= data["recognitionTimeoutMs"] <= 300000):
            raise ValueError()
        active = data["active"]
        if active is not None:
            if any(not isinstance(active[key], str) or not 1 <= len(active[key]) <= 128
                   for key in ("name", "model", "revision")):
                raise ValueError()
            caps = active["capabilities"]
            if (caps["hotwords"] not in {"none", "context_prompt", "decoder_bias"}
                    or type(caps["max_hotwords"]) is not int or not 0 <= caps["max_hotwords"] <= 100
                    or caps["inference"] not in {"native_streaming", "offline_segments"}
                    or type(caps["previews"]) is not bool
                    or not isinstance(caps["inputs"], list)
                    or not caps["inputs"] or any(item not in {"file", "realtime"} for item in caps["inputs"])):
                raise ValueError()
            active = {key: active[key] for key in ("name", "model", "revision", "capabilities")}
        elif data["status"] == "ready":
            raise ValueError()
        return {**{key: data[key] for key in ("service", "protocolVersion", "selection", "servingMode",
                                             "status", "audio", "interfaces", "recognitionTimeoutMs")},
                "active": active}
    except (ValueError, KeyError, TypeError):
        raise ProviderError("OpenLocalASR 未返回有效的当前服务信息") from None


async def prepare(config, workflow="realtime"):
    service = await discover(config)
    if service["status"] != "ready" or service["active"] is None:
        raise ProviderError("OpenLocalASR 当前模型未就绪，请先在服务管理页面准备模型")
    caps = service["active"]["capabilities"]
    if workflow not in caps["inputs"]:
        raise ProviderError("OpenLocalASR 当前模型不支持此识别服务类型")
    mode, maximum = caps["hotwords"], caps["max_hotwords"]
    terms = config.get("hotwords", [])
    words, size = [], 0
    if mode != "none":
        for item in terms:
            word = item["text"]
            cost = len(word.encode("utf-8"))
            if (len(words) >= min(maximum, 100) or size + cost > 4096
                    or (mode == "decoder_bias" and "/" in word)):
                continue
            words.append(word)
            size += cost
    report = {"supported": mode != "none", "mode": mode, "appliedCount": len(words),
              "omittedCount": len(terms) - len(words), "weightsApplied": False}
    return service, {"hotwords": words} if mode != "none" else {}, report


def session_capabilities(capabilities, service, workflow):
    """Resolve the allocation snapshot, preserving the client's selected audio workflow."""
    caps = service["active"]["capabilities"]
    file = workflow == "file"
    preview = not file and caps["previews"]
    limits = dict(capabilities["limits"])
    limits["recognitionTimeoutMs"] = service["recognitionTimeoutMs"]
    limits["finalizeTimeoutMs"] = service["recognitionTimeoutMs"] + 76000
    if file:
        limits["maxRecordingMs"] = min(limits["maxRecordingMs"], service["interfaces"]["file"]["maxRecordingMs"])
    return {**capabilities, "limits": limits, "partialResults": preview, "discoveryPending": False,
            "latencyClass": "streaming" if preview else "segmented",
            "recognition": {**capabilities["recognition"],
                            "processingMode": "batch" if file else
                                "online" if caps["inference"] == "native_streaming" else "segmented",
                            "preview": {"supported": preview, "phase": "during_capture" if preview else "none"}}}
