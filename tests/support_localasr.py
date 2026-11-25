"""Public capability fixture; no imports from the LocalASR product."""

import json
from http import HTTPStatus

from aiohttp import web


def capabilities(mode="none", model="funasr_sensevoice_small"):
    return {"service": "OpenLocalASR", "protocolVersion": 1, "selection": "active", "servingMode": "single",
            "status": "ready", "audio": {"encoding": "pcm_s16le", "sampleRate": 16000, "channels": 1},
            "interfaces": {"realtime": {"path": "/api-ws/v1/inference"},
                           "file": {"path": "/api/v1/services/aigc/multimodal-generation/generation", "maxRecordingMs": 60000}},
            "recognitionTimeoutMs": 60000,
            "active": {"name": model, "model": model, "revision": "fixture-revision", "capabilities": {
        "hotwords": mode, "max_hotwords": 100 if mode != "none" else 0,
        "inference": "offline_segments", "previews": True, "inputs": ["file", "realtime"]}}}


async def http_capabilities(request):
    return web.json_response(capabilities())


async def ws_capabilities(path, headers):
    if path == "/v1/service":
        return HTTPStatus.OK, [("Content-Type", "application/json")], json.dumps(capabilities()).encode()
