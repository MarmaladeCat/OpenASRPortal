"""Short-lived management-only relay for a running service on this computer."""

import asyncio
import os
import secrets
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, DummyCookieJar, web
from yarl import URL

from .settings_host import SettingsHost, show_message

AUTH = "/v1/admin/auth/"


def save_device(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as temporary:
        temporary.write(value)
    os.replace(temporary.name, path)


class ManagementPage:
    def __init__(self, title, origin, remote):
        parsed = urlsplit(origin)
        if (parsed.scheme not in ("http", "https") or parsed.username is not None
                or parsed.hostname not in ("localhost", "127.0.0.1", "::1")):
            raise ValueError("Settings require a loopback service address")
        self.origin = f"{parsed.scheme}://{parsed.netloc}"
        self.host = SettingsHost(title, remote)
        self.sessions = {}
        base = os.getenv("LOCALAPPDATA" if os.name == "nt" else "XDG_CONFIG_HOME")
        self.device = (Path(base) if base else Path.home() / ".config") / title / (
            f"settings-{parsed.scheme}-{parsed.port or 0}.key"
        )

    async def authenticate(self, request):
        self.host.verify(request)
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            data = await request.json()
        except ValueError:
            raise web.HTTPBadRequest() from None
        if not isinstance(data, dict):
            raise web.HTTPBadRequest()
        remember = data.pop("remember", False) is True and not self.host.remote
        login = request.path == AUTH + "login"
        headers = {"Origin": self.origin} if self.host.remote else {}
        if not self.host.remote:
            previous = self.device.read_text().strip() if self.device.is_file() else ""
            if login and data.get("password") == "" and previous:
                headers["X-Settings-Device"] = previous
            elif remember:
                headers["X-Settings-Remember"] = "1"
            # Retire the previous grant on opt-out or replacement, only after
            # authentication succeeds. Never send it to the browser.
            if login and previous and (not remember or "X-Settings-Remember" in headers):
                headers["X-Settings-Forget"] = previous
        async with self.client.post(
            self.origin + request.path, json=data, headers=headers, allow_redirects=False
        ) as upstream:
            result = await upstream.json()
            device = result.pop("deviceToken", None)
            if upstream.status in (200, 201):
                if device and remember:
                    save_device(self.device, device)
                elif not self.host.remote and not remember:
                    self.device.unlink(missing_ok=True)
                # Never hand the backend's bearer credential to a remote browser.
                handle = secrets.token_urlsafe(32)
                self.sessions[handle] = result["token"]
                result["token"] = handle
            elif upstream.status == 401 and "X-Settings-Device" in headers:
                self.device.unlink(missing_ok=True)
            return web.json_response(result, status=upstream.status, headers={"Cache-Control": "no-store"})

    async def relay(self, request):
        path = request.path
        # Browser ticket exchange belongs to the service's direct UI only.
        if path in ("/v1/admin/ui-tickets", "/v1/admin/ui-session"):
            raise web.HTTPNotFound()
        if path == "/_settings/info":
            self.host.verify(request)
            return web.json_response({"local": not self.host.remote,
                                      "remembered": not self.host.remote and self.device.is_file(),
                                      "serviceOrigin": self.origin})
        if path == AUTH + "status":
            self.host.verify(request)
        if path in (AUTH + "login", AUTH + "setup") and request.method == "POST":
            return await self.authenticate(request)
        if "\\" in path or any(piece in (".", "..") for piece in path.split("/")):
            raise web.HTTPNotFound()
        static = path == "/admin" or (
            path.startswith("/admin/") and path.count("/") == 2
        )
        public = static or path in ("/health", AUTH + "status")
        if not public and not path.startswith("/v1/admin/"):
            raise web.HTTPNotFound()
        if public and request.method != "GET":
            raise web.HTTPMethodNotAllowed(request.method, ["GET"])
        headers = {"Origin": self.origin}
        handle = request.headers.get("Authorization", "").removeprefix("Bearer ")
        if not public:
            if handle not in self.sessions:
                return web.json_response({"message": "Sign in required"}, status=401)
            headers["Authorization"] = "Bearer " + self.sessions[handle]
        for key in ("Content-Type", "Content-Length", "Range", "If-Match"):
            if key in request.headers:
                headers[key] = request.headers[key]
        # Only the caller-selected loopback origin is ever contacted.
        url = URL(self.origin).with_path(path).with_query(request.query)
        async with self.client.request(
            request.method, url, headers=headers, allow_redirects=False,
            data=request.content.iter_chunked(65536) if request.can_read_body else None,
        ) as upstream:
            if upstream.status == 401 or path == AUTH + "logout":
                self.sessions.pop(handle, None)
            if upstream.status in (301, 302, 303, 307, 308):
                location = upstream.headers.get("Location", "")
                if location not in ("/admin", "/admin/setup"):
                    raise web.HTTPBadGateway()
                raise web.HTTPFound(location)
            response_headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
            for key in ("Content-Type", "Content-Security-Policy", "Content-Disposition",
                        "Content-Range", "Retry-After", "ETag"):
                if key in upstream.headers:
                    response_headers[key] = upstream.headers[key]
            response = web.StreamResponse(status=upstream.status, headers=response_headers)
            await response.prepare(request)
            async for chunk in upstream.content.iter_chunked(65536):
                await response.write(chunk)
            return response

    async def run(self, port, display):
        timeout = ClientTimeout(total=None, sock_connect=4, sock_read=120)
        async with ClientSession(timeout=timeout, cookie_jar=DummyCookieJar()) as self.client:
            async with self.client.get(self.origin + AUTH + "status", allow_redirects=False) as check:
                if check.status != 200 or "initialized" not in await check.json():
                    raise ValueError("Start the management service first")
            app = web.Application(client_max_size=16384)
            app.router.add_route("*", "/{tail:.*}", self.relay)
            try:
                await self.host.run(app, port, "/admin", display=display)
            finally:
                await asyncio.gather(*(self.logout(token) for token in self.sessions.values()))

    async def logout(self, token):
        try:
            async with self.client.post(
                self.origin + AUTH + "logout", headers={"Authorization": "Bearer " + token},
                allow_redirects=False, timeout=3,
            ):
                pass
        except (ClientError, OSError, asyncio.TimeoutError):
            pass


def launch(title, origin, remote, port, display):
    try:
        asyncio.run(ManagementPage(title, origin, remote).run(port, display))
    except KeyboardInterrupt:
        return
    except (ClientError, OSError, ValueError, asyncio.TimeoutError) as error:
        message = f"请检查后台服务及设置端口 / Check service and settings port: {error}"
        if display:
            show_message(title, message)
        raise SystemExit(message) from error
