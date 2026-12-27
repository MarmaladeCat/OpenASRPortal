"""On-demand system WebView. The service never loads a GUI toolkit."""

import os
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit


def open_window(url, title, on_close=None):
    """Return False for browser fallback. Keep keyed URLs off the command line."""
    parsed = urlsplit(url)
    if (
        os.getenv("OPENASR_UI") == "browser"
        or parsed.scheme not in ("http", "https")
        or parsed.hostname not in ("127.0.0.1", "::1", "localhost")
        or parsed.username is not None
    ):
        return False
    env = os.environ.copy()
    if sys.platform == "linux" and (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
        # System GI bindings must use their own Python and libraries, even from
        # a frozen service or a downloader with a private LD_LIBRARY_PATH.
        python = "/usr/bin/python3"
        env.pop("LD_LIBRARY_PATH", None)
    elif sys.platform == "win32":
        python = str(Path(sys.executable).with_name("python.exe"))
    else:
        return False
    try:
        child = subprocess.Popen(
            [python, "-I", "-B", str(Path(__file__).with_suffix(".py")), title],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except OSError:
        return False

    ready = threading.Event()
    started = False

    def monitor():
        nonlocal started
        with child:
            try:
                with child.stdin:
                    child.stdin.write(url.encode("utf-8"))
                started = child.stdout.readline() == b"ready\n"
            except OSError:
                pass
            finally:
                ready.set()
        if started and on_close:
            on_close()

    threading.Thread(target=monitor, daemon=True).start()
    if not ready.wait(12):
        child.kill()
        return False
    return started


def _show(title, url):
    if sys.platform == "win32":
        from webviewpy import Webview

        os.environ["WEBVIEW2_USER_DATA_FOLDER"] = str(
            Path(os.environ["LOCALAPPDATA"]) / title / "WebView2"
        )
        view = Webview()
        view.set_title(title)
        view.set_size(1120, 760)
        view.navigate(url)
        run = view.run
    else:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("WebKit2", "4.1")
        from gi.repository import GLib, Gtk, WebKit2

        GLib.set_prgname(title)
        manager = WebKit2.WebsiteDataManager(
            base_data_directory=str(Path(GLib.get_user_data_dir()) / title / "webkit"),
            base_cache_directory=str(Path(GLib.get_user_cache_dir()) / title / "webkit"),
        )
        context = WebKit2.WebContext.new_with_website_data_manager(manager)
        context.set_cache_model(WebKit2.CacheModel.DOCUMENT_VIEWER)
        view = WebKit2.WebView.new_with_context(context)
        view.get_settings().set_enable_page_cache(False)
        view.get_settings().set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
        window = Gtk.Window(title=title)
        context.connect("download-started", lambda _, download: download.connect(
            "decide-destination", _save_download, window, Gtk
        ))
        window.set_default_size(1120, 760)
        window.connect("destroy", Gtk.main_quit)
        view.connect("close", lambda _: window.destroy())
        window.add(view)
        window.show_all()
        view.load_uri(url)
        run = Gtk.main
    sys.stdout.buffer.write(b"ready\n")
    sys.stdout.buffer.flush()
    run()


def _save_download(download, filename, window, gtk):
    dialog = gtk.FileChooserNative.new(
        None, window, gtk.FileChooserAction.SAVE, None, None
    )
    dialog.set_current_name(Path(filename).name)
    dialog.set_do_overwrite_confirmation(True)
    try:
        if dialog.run() == gtk.ResponseType.ACCEPT:
            download.set_allow_overwrite(True)
            download.set_destination(dialog.get_uri())
        else:
            download.cancel()
    finally:
        dialog.destroy()
    return True


if __name__ == "__main__":
    _show(sys.argv[1], sys.stdin.buffer.read().decode("utf-8"))
