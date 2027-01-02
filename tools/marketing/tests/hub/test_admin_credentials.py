import contextlib
import io
import json
import os
import stat
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from admin import api, credentials, server
from admin.__main__ import open_private
from channels import linkedin, x
from common.envfile import parse_env
from hub import registry, tokens
from hub.commands import oauth
from hub.contract import Channel, ChannelError, EnvKey
from hub.env import read_env
from tests.hub.test_admin import Http, fake

OLD, NEW = "old-secret-value", "new-secret-value"
MASTO = Channel(id="mastodon", label="Mastodon", types={"text": (0, 0)}, text_max=500,
                env=(EnvKey("MKT_MASTODON_BASE", "", secret=False), EnvKey("MKT_MASTODON_TOKEN", "")))
BSKY = Channel(id="bluesky", label="Bluesky", types={"text": (0, 0)}, text_max=300,
               env=(EnvKey("MKT_BSKY_APP_PASSWORD", ""), EnvKey("MKT_BSKY_HOST", "", False, False, "https://bsky.social")))


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / ".env"
        self.refresh = lambda e: {"MKT_FAKE": NEW}
        common = EnvKey("MKT_COMMON_SECRET", "", False)
        chs = {c.id: c for c in (
            fake(env=(EnvKey("MKT_FAKE", ""), common, EnvKey("MKT_FAKE_API_HOST", "", False, False)), refresh=lambda e: self.refresh(e)),
            fake(id="other", env=(common,)), fake(id="hand", manual=True, env=()), MASTO, BSKY, x.CHANNEL, linkedin.CHANNEL)}
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("MKT_", "SLACK_")) and k not in ("CI", "GITHUB_ACTIONS")}   # 어드민은 로컬에서만 쓴다
        for p in (mock.patch.dict(os.environ, {**clean, "MKT_STATE_DIR": f"{tmp.name}/state", "MKT_ENV_FILE": str(self.path)}, clear=True),
                  mock.patch.object(registry, "all_channels", lambda: chs), mock.patch.object(tokens, "ENV_FILE", self.path),
                  mock.patch.object(tokens, "read_env", lambda: read_env(self.path)),
                  contextlib.redirect_stderr(io.StringIO())):
            log = p.__enter__()
            self.addCleanup(p.__exit__, None, None, None)
        self.log = log
        self.ctx = api.Ctx(read_env=lambda: read_env(self.path), by="me", env_path=self.path)

    def write(self, **kv):
        self.path.write_text("# 메모\n" + "".join(f"{k}={v}\n" for k, v in kv.items()))

    def values(self):
        return {k: v for k, v in parse_env(self.path.read_text()).items() if v} if self.path.exists() else {}

    def save(self, clear=(), **values):
        return credentials.save(self.ctx, {"values": values, "clear": list(clear)})

    def refused(self, status, fn, *a, **k):
        before = self.values()
        with self.assertRaises(api.ApiFail) as c:
            fn(*a, **k)
        self.assertEqual(c.exception.status, status, str(c.exception))
        self.assertEqual(self.values(), before)
        return str(c.exception)


class Save(Base):
    def test_saves_private_and_never_returns_or_logs_value(self):
        self.write(MKT_KEEP="1")
        self.path.chmod(0o644)
        self.assertFalse(api.state(self.ctx)["env_file"]["private"])
        out = self.save(MKT_FAKE=NEW)
        self.assertEqual(self.values(), {"MKT_KEEP": "1", "MKT_FAKE": NEW})
        self.assertIn("# 메모", self.path.read_text())
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertNotIn(NEW, json.dumps([out, api.state(self.ctx)]) + self.log.getvalue())

    def test_only_declared_keys(self):
        for name in ("PATH", "MKT_ENV_FILE", "MKT_STATE_DIR", "MKT_GH_SECRETS_PAT", "MKT_FAKE\nMKT_X", "MKT_FAKE_API_HOST", "MKT_X_ACCESS_TOKEN", "MKT_X_ENV_TOKEN_FINGERPRINT"):
            self.refused(400, self.save, **{name: "v"})
            self.refused(400, self.save, clear=[name])
        self.save(SLACK_BOT_TOKEN="xoxb-1")
        self.assertEqual(self.values(), {"SLACK_BOT_TOKEN": "xoxb-1"})

    def test_bad_values_save_nothing_and_are_not_echoed(self):
        for bad in ("a\nMKT_COMMON_SECRET=evil", "a b", "a\x85b", "a\u2028b", "토큰값", '"quoted"', "x" * 4097, "", 3, None):
            with self.subTest(bad):
                msg = self.refused(400, self.save, MKT_FAKE=bad, MKT_COMMON_SECRET="ok")
                self.assertFalse(bad and str(bad) in msg)
        for body in ({}, {"values": []}, {"values": {}, "clear": "MKT_FAKE"}, {"values": {"MKT_FAKE": "a"}, "clear": ["MKT_FAKE"]}, {"values": {"MKT_FAKE": "a"}, "path": "/x"}):
            self.refused(400, credentials.save, self.ctx, body)

    def test_outside_env_is_not_shadow_edited(self):
        with mock.patch.dict(os.environ, {"MKT_FAKE": OLD}):
            self.assertNotIn(OLD, self.refused(409, self.save, MKT_FAKE=NEW))
            row = next(c for c in api.state(self.ctx)["channels"] if c["id"] == "fake")["env"][0]
        self.assertEqual((row["outside"], row["editable"]), (True, False))

    def test_stored_token_cannot_be_redirected(self):
        self.write(MKT_MASTODON_BASE="https://good.example", MKT_MASTODON_TOKEN=OLD, MKT_BSKY_APP_PASSWORD=OLD)
        self.assertIn("MKT_MASTODON_TOKEN", self.refused(409, self.save, MKT_MASTODON_BASE="https://evil.example"))
        self.refused(409, self.save, MKT_BSKY_HOST="https://evil.example")
        self.refused(409, self.save, clear=["MKT_MASTODON_BASE"])
        for bad in ("http://good.example", "https://a@evil.example", "javascript:1", "https://"):
            self.refused(400, self.save, MKT_MASTODON_BASE=bad, MKT_MASTODON_TOKEN=NEW)
        self.save(MKT_MASTODON_BASE="https://good.example/")
        self.save(MKT_MASTODON_BASE="https://new.example", MKT_MASTODON_TOKEN=NEW)
        self.assertEqual(self.values()["MKT_MASTODON_TOKEN"], NEW)

    def test_new_login_token_drops_values_of_old_one(self):
        self.write(MKT_X_REFRESH_TOKEN=OLD, MKT_X_ACCESS_TOKEN=OLD, MKT_X_TOKEN_EXPIRES_AT="2030-01-01", MKT_X_ENV_TOKEN_FINGERPRINT="f",
                   MKT_LINKEDIN_TOKEN=OLD, MKT_LINKEDIN_AUTHOR_URN="urn:old", MKT_LINKEDIN_TOKEN_EXPIRES_AT="2030-01-01")
        self.save(MKT_X_REFRESH_TOKEN=NEW)
        self.save(MKT_LINKEDIN_TOKEN=NEW)
        self.assertEqual(self.values(), {"MKT_X_REFRESH_TOKEN": NEW, "MKT_LINKEDIN_TOKEN": NEW})


class Actions(Base):
    def act(self, action, cid):
        return credentials.act(self.ctx, action, cid)

    def test_disconnect_keeps_shared(self):
        self.write(MKT_FAKE=OLD, MKT_COMMON_SECRET="c", MKT_MASTODON_TOKEN="m")
        self.act("disconnect", "fake")
        self.assertEqual(self.values(), {"MKT_COMMON_SECRET": "c", "MKT_MASTODON_TOKEN": "m"})
        self.refused(404, self.act, "disconnect", "hand")
        self.refused(404, self.act, "disconnect", "nope")

    def test_refresh(self):
        self.write(MKT_FAKE=OLD)
        self.assertEqual(self.act("refresh", "fake"), {"ok": True, "saved": ["MKT_FAKE"]})
        self.assertEqual(self.values()["MKT_FAKE"], NEW)

        def fail(env):
            raise ChannelError(f"거절됨 {env['MKT_FAKE']}")
        self.refresh = fail
        msg = self.refused(502, self.act, "refresh", "fake")
        self.assertNotIn(NEW.encode(), api.dump({"error": msg}, api.secrets_of(self.ctx.read_env())))
        self.refused(409, self.act, "refresh", "other")

    def test_save_waits_for_refresh(self):
        """갱신 도중 저장한 새 토큰이 옛 토큰의 갱신 결과로 덮이지 않는다."""
        self.write(MKT_FAKE=OLD)
        entered, gate = threading.Event(), threading.Event()
        self.refresh = lambda e: entered.set() or gate.wait(5) and {"MKT_FAKE": "refreshed-old"}
        a = threading.Thread(target=self.act, args=("refresh", "fake"))
        a.start()
        entered.wait(5)
        b = threading.Thread(target=self.save, kwargs={"MKT_FAKE": NEW})
        b.start()
        b.join(0.2)
        gate.set()
        a.join(5), b.join(5)
        self.assertEqual(self.values()["MKT_FAKE"], NEW)

    def test_login_runs_once_and_reports(self):
        self.write(MKT_X_CLIENT_ID="cid")
        gate = threading.Event()
        self.addCleanup(gate.set)
        with mock.patch.object(oauth, "login", lambda p, env: gate.wait(5) and {"channel": p.id, "saved": ["MKT_X_REFRESH_TOKEN"]}):
            self.assertTrue(self.act("login", "x")["started"])
            view = lambda: next(c for c in api.state(self.ctx)["channels"] if c["id"] == "x")["login"]
            self.assertTrue(view()["running"])
            self.refused(409, self.act, "login", "linkedin")
            self.refused(409, self.act, "disconnect", "x")
            gate.set()
            self.ctx.logins.wait()
            self.assertEqual(view()["result"]["saved"], ["MKT_X_REFRESH_TOKEN"])
        self.refused(400, self.act, "login", "fake")

    def test_login_without_client_id(self):
        self.assertIn("MKT_X_CLIENT_ID", self.refused(409, self.act, "login", "x"))


class Key(Http):
    """접속 키 없이는 읽기도 쓰기도 안 된다."""

    def test_key_required_and_never_served(self):
        for key in (None, "", "x", self.srv.key[:-1]):
            self.assertEqual(self.req("GET", "/api/state", headers={"X-Admin-Key": key})[0], 401)
            for path in ("/api/env", "/api/bulk", "/api/channels/fake/refresh", "/api/channels/fake/login", "/api/channels/fake/disconnect"):
                self.assertEqual(self.post(path, {}, **{"X-Admin-Key": key})[0], 401, path)
        for path in ("/", "/app.js", "/api/state"):
            self.assertNotIn(self.srv.key.encode(), self.req("GET", path)[2])

    def test_env_route(self):
        path = self.tmp / ".env"
        with mock.patch.object(credentials, "save_env", side_effect=OSError(f"{path} {NEW}")), contextlib.redirect_stderr(io.StringIO()):
            s, _, b = self.post("/api/env", {"values": {"MKT_FAKE": NEW}})
        self.assertEqual(s, 500)
        self.assertNotIn(NEW.encode(), b)
        self.assertEqual(self.post("/api/env", {"values": {"MKT_FAKE": NEW}}, Origin="http://evil.com")[0], 403)
        self.assertEqual(self.req("GET", "/api/env")[0], 404)


class Opener(unittest.TestCase):
    def test_key_not_in_arguments(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch("webbrowser.open") as opened:
            open_private("http://127.0.0.1:1/#key=abc", Path(tmp))
            page = Path(tmp) / "open.html"
            self.assertNotIn("abc", opened.call_args.args[0])
            self.assertEqual(stat.S_IMODE(page.stat().st_mode), 0o600)
            self.assertIn("#key=abc", page.read_text())


del Http   # 가져온 묶음이 이 모듈에서 다시 실행되지 않게 한다

if __name__ == "__main__":
    unittest.main()
