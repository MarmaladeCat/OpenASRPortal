"""Discover model-independent LocalASR capabilities through its public HTTP API."""

import json
from urllib.parse import urlsplit, urlunsplit

import aiohttp

from ..domain.asr_protocol import ProviderError
from .transport import http_options


async def prepare(config):
    url = urlsplit(config["endpoint"])
    prefix = url.path.split("/api-ws/v1/inference")[0] if "/api-ws/v1/inference" in url.path else \
        url.path.split("/api/v1/services/")[0] if "/api/v1/services/" in url.path else ""
    endpoint = urlunsplit(("https" if url.scheme in {"https", "wss"} else "http",
                          url.netloc, prefix + "/v1/deployments", "", ""))
    async with aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(total=6)) as client:
        async with client.get(endpoint, allow_redirects=False,
                              headers={"Authorization": "Bearer " + config["apiKey"]},
                              **http_options(config)) as response:
            if response.status != 200:
                raise ProviderError.upstream("OpenLocalASR capabilities", response.status)
            raw = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                raw.extend(chunk)
                if len(raw) > 1024 * 1024:
                    raise ProviderError("OpenLocalASR 模型能力响应过大")
            try:
                entries = json.loads(raw)["deployments"]
                deployment = next(item for item in entries if item["name"] == config["model"])
                caps = deployment["capabilities"]
                if deployment["status"] != "ready":
                    raise ProviderError("OpenLocalASR 部署未就绪，请先在服务管理页面准备模型")
                mode = caps["hotwords"]
                maximum = caps.get("max_hotwords", 0)
                if mode not in {"none", "context_prompt", "decoder_bias"} or type(maximum) is not int:
                    raise ValueError()
            except (ValueError, KeyError, TypeError, StopIteration):
                raise ProviderError("OpenLocalASR 未返回所选部署的有效能力") from None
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
    return caps, {"hotwords": words} if mode != "none" else {}, report
