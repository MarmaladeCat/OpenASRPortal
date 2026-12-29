import asyncio
import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path

from aiohttp import ClientSession
from aiohttp.test_utils import TestServer

from openasrportal.api.server import Portal
from openasrportal.storage.store import Store

PASSWORD = "Portal test password 2026!"


class AuthenticationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        results = Path(__file__).resolve().parents[1] / "test-results"
        results.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix="db-auth-", dir=results)
        self.store = Store(self.temporary.name)
        self.portal = Portal(self.store)
        self.server = TestServer(self.portal.app())
        await self.server.start_server()
        self.client = ClientSession()

    async def asyncTearDown(self):
        await self.client.close()
        await self.server.close()
        self.temporary.cleanup()

    async def request(self, method, path, body=None, token=None, headers=None):
        headers = {**(headers or {}), **({"Authorization": "Bearer " + token} if token else {})}
        async with self.client.request(
            method, self.server.make_url(path), json=body, headers=headers, allow_redirects=False
        ) as response:
            return response.status, await response.json()

    async def setup(self, password=PASSWORD, code=None):
        _, status = await self.request("GET", "/v1/admin/auth/status")
        return await self.request(
            "POST",
            "/v1/admin/auth/setup",
            {
                "password": password,
                "confirmPassword": password,
                "setupChallenge": status["setupChallenge"],
                "pairingCode": code,
            },
        )

    async def test_remembered_login_requires_native_request_and_password_reset_revokes_it(self):
        await self.setup()
        path = "/v1/admin/auth/login"
        status, login = await self.request(
            "POST", path, {"password": PASSWORD}, headers={"X-Settings-Remember": "1"}
        )
        self.assertEqual(status, 200)
        headers = {"X-Settings-Device": login["deviceToken"]}
        self.assertNotIn(login["deviceToken"].encode(), self.store.path.read_bytes())
        code, _ = await self.request("POST", path, {}, headers={**headers, "Sec-Fetch-Site": "same-origin"})
        self.assertEqual(code, 403)
        code, remembered = await self.request("POST", path, {}, headers=headers)
        self.assertEqual(code, 200)
        self.assertNotEqual(remembered["token"], login["token"])
        self.store.auth.set_password(PASSWORD + " changed")
        self.assertEqual((await self.request("POST", path, {}, headers=headers))[0], 401)

    async def test_remote_settings_handles_die_with_listener_but_gateway_stays_up(self):
        from openasrportal.settings_proxy import ManagementPage

        await self.setup()
        page = ManagementPage("OpenASRPortal", str(self.server.make_url("/")), remote=True)
        page.device = Path(self.temporary.name) / "remote.key"
        # Exercise the real remote policy without exposing a test fixture on the LAN.
        from unittest.mock import patch

        from aiohttp import web

        site = web.TCPSite
        ready = asyncio.Event()
        run = page.host.run

        async def start(app, port, path, **kwargs):
            await run(app, port, path, ready=lambda _: ready.set(), announce=False, **kwargs)

        async def stop():
            page.host.stopped.set()
            await task

        with (
            patch.object(page.host, "run", start),
            patch.object(web, "TCPSite", side_effect=lambda runner, host, port: site(runner, "127.0.0.1", port)),
        ):
            task = asyncio.create_task(page.run(0, False))
            self.addAsyncCleanup(stop)
            await asyncio.wait_for(ready.wait(), 5)
            origin = next(url for url in page.host.origins if url.startswith("http://127.0.0.1:"))
            login = origin + "/v1/admin/auth/login"
            proof = {"X-Settings-Launch": page.host.key}
            async with self.client.post(login, json={"password": PASSWORD}) as response:
                self.assertEqual(response.status, 403)
            async with self.client.get(origin + "/_settings/info", headers=proof) as response:
                self.assertFalse((await response.json())["local"])
            async with self.client.post(login, headers=proof, json={"password": PASSWORD, "remember": True}) as response:
                handle = (await response.json())["token"]
            self.assertFalse(page.device.exists())
            token = page.sessions[handle]
            self.assertNotEqual(handle, token)
            self.assertTrue(self.store.auth.authorized(token))
            self.assertFalse(self.store.auth.authorized(handle))
            async with self.client.post(origin + "/_settings/exit", headers=proof) as response:
                self.assertEqual(response.status, 200)
            await asyncio.wait_for(task, 5)
            self.assertFalse(self.store.auth.authorized(token))
            self.assertEqual((await self.request("GET", "/v1/admin/auth/status"))[0], 200)

    async def test_local_settings_require_opt_in_and_revoke_the_saved_grant(self):
        from aiohttp import web

        from openasrportal.settings_proxy import AUTH, ManagementPage

        page = ManagementPage("OpenASRPortal", str(self.server.make_url("/")), remote=False)
        page.device = Path(self.temporary.name) / "desktop.key"
        page.client = self.client
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", page.relay)
        async with TestServer(app) as server:
            async def request(method, path, body=None):
                async with self.client.request(
                    method, server.make_url(path), json=body,
                    headers={"X-Settings-Launch": page.host.key}
                ) as response:
                    data = await response.json()
                    self.assertNotIn("deviceToken", data)
                    return response.status, data

            _, status = await request("GET", AUTH + "status")
            code, _ = await request("POST", AUTH + "setup", {
                "setupChallenge": status["setupChallenge"], "password": PASSWORD,
                "confirmPassword": PASSWORD, "remember": True,
            })
            self.assertEqual(code, 201)
            grant = page.device.read_text()
            self.assertNotIn(PASSWORD, grant)
            self.assertTrue((await request("GET", "/_settings/info"))[1]["remembered"])
            for choice in (True, False):
                code, _ = await request("POST", AUTH + "login", {"password": "", "remember": choice})
                self.assertEqual(code, 200)
                self.assertEqual(page.device.exists(), choice)
            code, _ = await self.request("POST", AUTH + "login", {}, headers={"X-Settings-Device": grant})
            self.assertEqual(code, 401)
            for choice in (False, True):
                code, _ = await request("POST", AUTH + "login", {"password": PASSWORD, "remember": choice})
                self.assertEqual(code, 200)
                self.assertEqual(page.device.exists(), choice)

    async def test_first_password_is_hashed_in_database_and_sessions_are_separate(self):
        async with self.client.get(
            self.server.make_url("/admin"), allow_redirects=False
        ) as response:
            self.assertEqual(response.status, 302)
            self.assertEqual(response.headers["Location"], "/admin/setup")
        code, session = await self.setup()
        self.assertEqual(code, 201)
        token = session["token"]
        self.assertNotIn(PASSWORD.encode(), self.store.path.read_bytes())
        self.assertNotIn(token.encode(), self.store.path.read_bytes())
        with self.store.connection() as db:
            encoded = db.execute("SELECT password_hash FROM admin_credentials").fetchone()[0]
        self.assertTrue(encoded.startswith("scrypt$16384$8$1$"))
        self.assertEqual((await self.request("GET", "/v1/admin/contract", token=token))[0], 200)
        self.assertEqual((await self.request("GET", "/v1/admin/contract", token=PASSWORD))[0], 401)
        self.assertEqual((await self.request("GET", "/v1/profiles", token=token))[0], 401)
        self.assertEqual(self.store.asr_keys(), [])
        restarted = Store(self.temporary.name)
        self.assertTrue(restarted.auth.initialized())
        self.assertTrue(restarted.auth.authorized(token))
        login = restarted.auth.login(PASSWORD, "test-restart")
        self.assertTrue(restarted.auth.authorized(login["token"]))

    async def test_setup_is_once_only_and_concurrent_requests_cannot_replace_owner(self):
        first = (await self.request("GET", "/v1/admin/auth/status"))[1]["setupChallenge"]
        second = (await self.request("GET", "/v1/admin/auth/status"))[1]["setupChallenge"]
        responses = await asyncio.gather(
            *[
                self.request(
                    "POST",
                    "/v1/admin/auth/setup",
                    {
                        "password": password,
                        "confirmPassword": password,
                        "setupChallenge": challenge,
                    },
                )
                for password, challenge in ((PASSWORD, first), (PASSWORD + " second", second))
            ]
        )
        self.assertEqual(sorted(code for code, _ in responses), [201, 409])
        code, _ = await self.request(
            "POST", "/v1/admin/auth/setup", {"password": PASSWORD + " attack"}
        )
        self.assertEqual(code, 409)

    async def test_setup_rejects_weak_password_missing_challenge_csrf_and_rebinding(self):
        code, _ = await self.request(
            "POST", "/v1/admin/auth/setup", {"password": PASSWORD, "confirmPassword": PASSWORD}
        )
        self.assertEqual(code, 403)
        self.assertEqual((await self.setup("short"))[0], 400)
        self.assertFalse(self.store.auth.initialized())
        self.assertEqual(
            (
                await self.request(
                    "GET", "/v1/admin/auth/status", headers={"Origin": "https://evil.example"}
                )
            )[0],
            403,
        )
        self.assertEqual(
            (await self.request("GET", "/v1/admin/auth/status", headers={"Host": "evil.example"}))[
                0
            ],
            403,
        )
        self.assertFalse(self.store.auth.initialized())

    async def test_expiry_logout_password_recovery_and_rate_limits(self):
        _, session = await self.setup()
        token = session["token"]
        self.assertEqual((await self.request("POST", "/v1/admin/auth/logout", {}, token))[0], 200)
        self.assertFalse(self.store.auth.authorized(token))
        _, session = await self.request("POST", "/v1/admin/auth/login", {"password": PASSWORD})
        token = session["token"]
        with self.store.connection() as db:
            db.execute(
                "UPDATE admin_sessions SET expires_at=? WHERE digest=?",
                (time.time() - 1, hashlib.sha256(token.encode()).hexdigest()),
            )
        self.assertEqual((await self.request("GET", "/v1/admin/contract", token=token))[0], 401)
        session = self.store.auth.issue_session()
        self.store.auth.set_password(PASSWORD + " reset")
        self.assertFalse(self.store.auth.authorized(session["token"]))
        for _ in range(9):
            code, _ = await self.request("POST", "/v1/admin/auth/login", {"password": "wrong"})
        self.assertEqual(code, 401)
        self.assertEqual(
            (await self.request("POST", "/v1/admin/auth/login", {"password": "wrong"}))[0], 429
        )

    async def test_local_input_requires_admin_consent_and_only_its_private_claim_can_receive_key(
        self,
    ):
        _, pairing = await self.request("POST", "/v1/local-input/pairings", {"clientId": "a" * 32})
        claim = "/v1/local-input/pairings/" + pairing["id"] + "/claim"
        code, pending = await self.request("POST", claim, {"claimToken": pairing["claimToken"]})
        self.assertEqual((code, pending["state"]), (200, "pending"))
        self.assertEqual(self.store.asr_keys(), [])
        self.assertEqual((await self.request("POST", claim, {"claimToken": "bad"}))[0], 401)
        _, session = await self.setup(code=pairing["userCode"])
        self.assertTrue(session["localInputApproved"])
        _, granted = await self.request("POST", claim, {"claimToken": pairing["claimToken"]})
        self.assertEqual(granted["title"], "local-input")
        key = granted["key"]
        self.assertEqual((await self.request("GET", "/v1/profiles", token=key))[0], 200)
        self.assertEqual((await self.request("GET", "/v1/admin/contract", token=key))[0], 401)
        self.assertNotIn(key, json.dumps(self.store.asr_keys()))
        self.assertNotIn(key.encode(), self.store.path.read_bytes())
        self.assertEqual(
            (await self.request("POST", claim, {"claimToken": pairing["claimToken"]}))[1]["key"],
            key,
        )
        await self.request(
            "POST", claim.replace("/claim", "/ack"), {"claimToken": pairing["claimToken"]}
        )
        self.assertEqual(
            (await self.request("POST", claim, {"claimToken": pairing["claimToken"]}))[0], 401
        )

    async def test_pairing_is_idempotent_approval_and_revocation_are_not_bypassed(self):
        _, session = await self.setup()
        token = session["token"]
        for _ in range(2):
            _, pairing = await self.request(
                "POST", "/v1/local-input/pairings", {"clientId": "b" * 32}
            )
            route = "/v1/admin/local-input-pairings"
            result = await self.request("POST", route, {"code": pairing["userCode"]}, token)
            self.assertEqual(result[0], 200)
            await self.request("POST", route, {"code": pairing["userCode"]}, token)
        self.assertEqual(len(self.store.asr_keys()), 1)
        identity = self.store.asr_keys()[0]["id"]
        await self.request("DELETE", "/v1/admin/asr-keys/" + identity, token=token)
        claim = "/v1/local-input/pairings/" + pairing["id"] + "/claim"
        self.assertEqual(
            (await self.request("POST", claim, {"claimToken": pairing["claimToken"]}))[0], 403
        )
        self.assertEqual(len(self.store.asr_keys()), 1)

    async def test_web_pages_cannot_claim_local_keys_and_legacy_db_keys_are_preserved(self):
        for headers in (
            {"Origin": str(self.server.make_url(""))},
            {"Origin": "null"},
            {"Host": "evil.example"},
        ):
            self.assertEqual(
                (
                    await self.request(
                        "POST", "/v1/local-input/pairings", {"clientId": "c" * 32}, headers=headers
                    )
                )[0],
                403,
            )
        self.store.bootstrap_key("legacy-existing-key")
        Portal(Store(self.temporary.name))
        self.assertIsNotNone(self.store.authorize_asr("legacy-existing-key"))
        self.assertFalse(self.store.auth.initialized())

    async def test_logout_and_password_recovery_invalidate_unredeemed_browser_tickets(self):
        await self.setup()
        for recover in (False, True):
            token = self.store.auth.issue_session()["token"]
            _, ticket = await self.request("POST", "/v1/admin/ui-tickets", {}, token=token)
            if recover:
                self.store.auth.set_password(PASSWORD + " recovered")
            else:
                await self.request("POST", "/v1/admin/auth/logout", {}, token=token)
            self.assertEqual(
                (await self.request("POST", "/v1/admin/ui-session", {"ticket": ticket["ticket"]}))[
                    0
                ],
                401,
            )


if __name__ == "__main__":
    unittest.main()
