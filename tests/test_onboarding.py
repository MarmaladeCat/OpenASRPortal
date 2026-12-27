"""Setup decisions use live public status rather than installation version flags."""

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openasrportal.entrypoints.cli import main
from openasrportal.entrypoints.onboarding import setup_url


class OnboardingTests(unittest.TestCase):
    def test_desktop_shortcut_respects_configured_port_even_after_setup(self):
        results = Path(__file__).resolve().parents[1] / "test-results"
        results.mkdir(exist_ok=True)
        url = "http://127.0.0.1:12087/admin"
        with tempfile.TemporaryDirectory(dir=results) as directory:
            shortcut = Path(directory) / "PortalAdmin.url"
            shortcut.write_text(f"[InternetShortcut]\r\nURL={url}\r\n", encoding="utf-8-sig")
            with (
                patch("sys.argv", ["openasrportal", "--open-admin", "--url-file", str(shortcut)]),
                patch("openasrportal.entrypoints.onboarding.open_window", return_value=True) as window,
                patch("webbrowser.open") as browser,
            ):
                main()
            window.assert_called_once_with(url, "OpenASRPortal")
            browser.assert_not_called()

    def test_remote_and_browser_mode_do_not_start_a_local_renderer(self):
        for host, mode in (("portal.example", ""), ("localhost", "browser")):
            url = f"https://{host}/admin"
            with (
                patch("sys.argv", ["openasrportal", "--open-admin", "--url", url]),
                patch.dict(os.environ, {"OPENASR_UI": mode}),
                patch("subprocess.Popen") as spawn,
                patch("webbrowser.open") as browser,
            ):
                main()
            spawn.assert_not_called()
            browser.assert_called_once_with(url)

    def test_first_run_and_unfinished_reinstall_open_setup(self):
        with patch(
            "openasrportal.entrypoints.onboarding.urlopen",
            return_value=io.BytesIO(b'{"initialized":false}'),
        ) as request:
            self.assertEqual(
                setup_url("http://127.0.0.1:12087/admin"), "http://127.0.0.1:12087/admin/setup"
            )
            request.assert_called_once_with(
                "http://127.0.0.1:12087/v1/admin/auth/status", timeout=2
            )

    def test_initialized_upgrade_and_reinstall_do_not_open_setup(self):
        with patch(
            "openasrportal.entrypoints.onboarding.urlopen",
            return_value=io.BytesIO(json.dumps({"initialized": True}).encode()),
        ):
            self.assertIsNone(setup_url("http://127.0.0.1:12087/admin"))

    def test_invalid_address_is_rejected_before_network(self):
        with patch("openasrportal.entrypoints.onboarding.urlopen") as request:
            for address in ("file:///data", "http://user:secret@localhost"):
                with self.assertRaises(ValueError):
                    setup_url(address)
            request.assert_not_called()
