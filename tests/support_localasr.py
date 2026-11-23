"""Public capability fixture; no imports from the LocalASR product."""

import json
from http import HTTPStatus

from aiohttp import web


def capabilities(mode="none", model="funasr_sensevoice_small"):
    return {"deployments": [{"name": model, "status": "ready", "capabilities": {
        "hotwords": mode, "max_hotwords": 100 if mode != "none" else 0,
        "inference": "offline_segments", "previews": True}}]}


async def http_capabilities(request):
    return web.json_response(capabilities())


async def ws_capabilities(path, headers):
    if path == "/v1/deployments":
        return HTTPStatus.OK, [("Content-Type", "application/json")], json.dumps(capabilities()).encode()
