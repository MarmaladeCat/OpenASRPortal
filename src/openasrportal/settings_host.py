"""One explicitly launched settings listener, independent of the ASR service."""

import asyncio
import ipaddress
import json
import os
import secrets
import socket
import subprocess
import sys
import webbrowser

from aiohttp import web

from .desktop_window import chinese_desktop, open_window, window_command


def addresses():
    """Offer actual interface addresses, including VPNs; never advertise 0.0.0.0."""
    result = {"127.0.0.1"}
    try:
        result.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    if sys.platform == "linux":
        import fcntl
        import struct

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            for _, name in socket.if_nameindex():
                if name.startswith(("docker", "br-", "veth")):
                    continue
                try:
                    data = fcntl.ioctl(sock, 0x8915, struct.pack("256s", name.encode()))
                    result.add(socket.inet_ntoa(data[20:24]))
                except OSError:
                    continue
    return sorted((ip for ip in result if not ipaddress.ip_address(ip).is_unspecified),
                  key=lambda ip: ipaddress.ip_address(ip).is_loopback)


def show_message(title, text):
    """Keep private launch URLs out of shell arguments and service logs."""
    if os.name == "nt":
        import ctypes

        hint = "按 Ctrl+C 复制" if chinese_desktop() else "Press Ctrl+C to copy"
        ctypes.windll.user32.MessageBoxW(None, text + "\n\n" + hint, title, 0x40)
    elif os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY"):
        script = """
import sys, gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk
d = Gtk.MessageDialog(text=sys.argv[1], buttons=Gtk.ButtonsType.CLOSE)
label = Gtk.Label(label=sys.stdin.read(), selectable=True)
d.get_message_area().add(label)
d.show_all()
d.run()
"""
        env = dict(os.environ)
        env.pop("LD_LIBRARY_PATH", None)
        subprocess.run(["/usr/bin/python3", "-I", "-c", script, title], env=env, input=text.encode())


class SettingsHost:
    def __init__(self, title, remote):
        self.title = title
        self.remote = remote
        self.key = secrets.token_urlsafe(32)
        self.stopped = asyncio.Event()
        self.origins = set()
        self.window = None
        self.exiting = False

    def verify(self, request):
        value = request.headers.get("X-Settings-Launch", "")
        if not secrets.compare_digest(value.encode(), self.key.encode()):
            raise web.HTTPForbidden(text="Open the link from the settings launcher")

    @web.middleware
    async def boundary(self, request, handler):
        origin = "http://" + request.host
        if origin not in self.origins or request.headers.get("Origin", origin) != origin:
            raise web.HTTPForbidden()
        if request.headers.get("Sec-Fetch-Site") == "cross-site" and request.method != "GET":
            raise web.HTTPForbidden()
        if self.exiting:
            raise web.HTTPGone()
        if request.path == "/_settings/exit" and request.method == "POST":
            self.verify(request)
            self.exiting = True
            window_command(self.window, "close")
            asyncio.get_running_loop().call_later(0.15, self.stopped.set)
            return web.json_response({"ok": True})
        return await handler(request)

    def show_links(self):
        import threading

        label = "远程设置" if chinese_desktop() else "Remote settings"
        threading.Thread(
            target=show_message, daemon=True,
            args=(f"{self.title} · {label}", "\n\n".join(self.urls)),
        ).start()

    async def run(self, app, port, path, *, display=True, ready=None, announce=True):
        app.middlewares.insert(0, self.boundary)
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=3)
        await runner.setup()
        try:
            site = web.TCPSite(runner, "0.0.0.0" if self.remote else "127.0.0.1", port)
            await site.start()
            actual = runner.addresses[0][1]
            ips = addresses() if self.remote else ["127.0.0.1"]
            self.origins = {f"http://{ip}:{actual}" for ip in ips}
            self.origins.add(f"http://localhost:{actual}")
            urls = [f"http://{ip}:{actual}{path}#settings={self.key}" for ip in ips]
            self.urls = urls
            info = {"settingsUrl": urls[0], "urls": urls, "remote": self.remote}
            if ready:
                ready(info)
            if announce and self.remote and not display and sys.stdout and sys.stdout.isatty():
                label = ("远程设置 · 按 Ctrl+C 退出" if chinese_desktop()
                         else "Remote settings · Press Ctrl+C to exit")
                print(f"{self.title} · {label}", *urls, sep="\n\n", flush=True)
            elif announce and sys.stdout and (not display or sys.stdout.isatty()):
                print(json.dumps(info), flush=True)
            if display:
                if self.remote:
                    self.show_links()
                else:
                    loop = asyncio.get_running_loop()

                    def closed():
                        if not loop.is_closed():
                            loop.call_soon_threadsafe(self.stopped.set)

                    def opened(child):
                        self.window = child
                        if self.exiting:
                            window_command(child, "close")

                    if not await asyncio.to_thread(open_window, urls[0], self.title, closed, opened):
                        if not await asyncio.to_thread(webbrowser.open, urls[0]):
                            raise OSError("Cannot open settings; use --no-open")
            await self.stopped.wait()
        finally:
            await runner.cleanup()
