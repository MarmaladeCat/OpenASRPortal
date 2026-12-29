"""On-demand system WebView. The service never loads a GUI toolkit."""

import os
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit


def chinese_desktop():
    """Use the desktop UI language, independent of the browser on a remote client."""
    if os.name == "nt":
        import ctypes

        return ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x04
    for name in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        if value := os.getenv(name):
            return value.startswith("zh")
    return False


def open_window(url, title, on_close=None, on_ready=None):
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
                child.stdin.write(url.encode("utf-8") + b"\n")
                child.stdin.flush()
                started = child.stdout.readline().rstrip(b"\r\n") == b"ready"
                if not on_ready:
                    child.stdin.close()
            except OSError:
                pass
            finally:
                ready.set()
            child.wait()
        if started and on_close:
            on_close()

    threading.Thread(target=monitor, daemon=True).start()
    if not ready.wait(12):
        child.kill()
        return False
    if started and on_ready:
        on_ready(child)
    return started


def window_command(child, command):
    """Address only our child through its private pipe, never by a window title."""
    if child is not None and child.poll() is None:
        try:
            child.stdin.write(command.encode("ascii") + b"\n")
            child.stdin.flush()
        except (OSError, ValueError):
            pass  # The user may have just closed the window.


def _commands(close, present):
    # Do not block the buffered stdin lock during interpreter shutdown.
    pending = b""
    while data := os.read(sys.stdin.fileno(), 128):
        pending += data
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            if line.strip() == b"close":
                # The listener can stop immediately; the confirmation stays visible.
                threading.Timer(2, close).start()
                return
            if line.strip() == b"present" and present:
                present()


def _show(title, url):
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        from webviewpy import Webview

        os.environ["WEBVIEW2_USER_DATA_FOLDER"] = str(
            Path(os.environ["LOCALAPPDATA"]) / title / "WebView2"
        )
        view = Webview()
        view.set_title(title)
        view.set_size(1120, 760)
        view.navigate(url)
        run = view.run
        present = None
        hwnd = view.get_window()
        post = ctypes.windll.user32.PostMessageW
        post.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

        def close():
            # Close this WebView on its GUI thread, just like its title-bar X.
            post(hwnd, 0x0010, 0, 0)  # WM_CLOSE
    else:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("WebKit2", "4.1")
        from gi.repository import Gio, GLib, Gtk, WebKit2

        def open_link(_view, decision, kind):
            if kind != WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
                return False
            action = decision.get_navigation_action()
            link = action.get_request().get_uri()
            decision.ignore()
            if action.is_user_gesture() and urlsplit(link).scheme in ("http", "https"):
                Gio.AppInfo.launch_default_for_uri(link, None)
            return True

        GLib.set_prgname(title)
        manager = WebKit2.WebsiteDataManager(
            base_data_directory=str(Path(GLib.get_user_data_dir()) / title / "webkit"),
            base_cache_directory=str(Path(GLib.get_user_cache_dir()) / title / "webkit"),
        )
        context = WebKit2.WebContext.new_with_website_data_manager(manager)
        context.set_cache_model(WebKit2.CacheModel.DOCUMENT_VIEWER)
        view = WebKit2.WebView.new_with_context(context)
        view.connect("decide-policy", open_link)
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
        def activate():
            window.deiconify()
            window.present()

        activate()
        run = Gtk.main
        def close():
            GLib.idle_add(window.destroy)

        def present():
            GLib.idle_add(activate)

    sys.stdout.buffer.write(b"ready\n")
    sys.stdout.buffer.flush()
    threading.Thread(target=_commands, args=(close, present), daemon=True).start()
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
    _show(sys.argv[1], sys.stdin.buffer.readline().rstrip(b"\r\n").decode("utf-8"))
