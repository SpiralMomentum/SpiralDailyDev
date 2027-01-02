import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from unittest import mock

from PIL import Image

from admin import api, server
from common.envfile import MARKETING_DIR
from hub import registry, store
from hub.contract import Channel, ChannelError, EnvKey, Published, TokenInfo

SECRET = "s3cr3t-token-value"


def fake(**kw):
    return Channel(**{"id": "fake", "label": "Fake", "types": {"text": (0, 0), "image": (1, 1), "video": (1, 1)}, "text_max": 50,
                      "env": (EnvKey("MKT_FAKE", "도움말"),), "publish": lambda e, p: Published("1", "https://example.com/1"), **kw})


class Base(unittest.TestCase):
    chans = ()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        chs = {c.id: c for c in self.channels()}
        for p in (mock.patch.dict(os.environ, {"MKT_STATE_DIR": f"{tmp.name}/state"}), mock.patch.object(registry, "all_channels", lambda: chs)):
            p.start()
            self.addCleanup(p.stop)
        for c in (api._rendered, api._problems):
            c.cache_clear()
        self.env = {"MKT_FAKE": SECRET}
        self.ctx = api.Ctx(read_env=lambda: self.env, by="me")

    def channels(self):
        return [fake(), fake(id="hand", label="Hand", manual=True, env=(), publish=None)]

    def make(self, **kw):
        return store.create(**{"app": "a", "channel": "fake", "type": "text", "text": "hi", **kw})

    def act(self, post_id, action, **body):
        return api.act(self.ctx, action, post_id, {"content_key": store.content_key(store.get(post_id)), **body})

    def approved(self, **kw):
        pid = self.make(**kw)["id"]
        self.act(pid, "submit")
        self.act(pid, "approve")
        return pid

    def view(self, pid):
        return next(p for p in api.state(self.ctx)["posts"] if p["id"] == pid)


class Actions(Base):
    def fails(self, status, fn, *a, **k):
        with self.assertRaises(api.ApiFail) as c:
            fn(*a, **k)
        self.assertEqual(c.exception.status, status)
        return str(c.exception)

    def test_approve_needs_seen_content(self):
        pid = self.make()["id"]
        seen = store.content_key(store.get(pid))
        self.act(pid, "submit")
        store.edit(pid, text="changed")
        self.act(pid, "submit")
        self.assertIn("바뀜", self.fails(409, api.act, self.ctx, "approve", pid, {"content_key": seen}))
        self.assertEqual(store.get(pid)["status"], "pending")

    def test_publish_in_background(self):
        gate = threading.Event()
        chs = {"fake": fake(publish=lambda e, p: gate.wait(5) and Published("1", "javascript:alert(1)"))}
        with mock.patch.object(registry, "all_channels", lambda: chs):
            pid = self.approved()
            self.assertEqual(self.act(pid, "publish"), {"ok": True, "started": True})
            self.assertEqual(self.view(pid)["status"], "publishing")
            self.fails(409, self.act, pid, "publish")
            gate.set()
            self.ctx.jobs.wait()
            v = self.view(pid)
        self.assertEqual(v["status"], "published")
        self.assertIsNone(v["result"]["permalink"])

    def test_publish_precheck_error_is_returned_and_kept(self):
        pid = self.approved()
        self.env = {}
        self.assertIn("MKT_FAKE", self.fails(409, self.act, pid, "publish"))
        v = self.view(pid)
        self.assertEqual(v["status"], "approved")
        self.assertIn("MKT_FAKE", v["job_error"])

    def test_unapproved_cannot_publish(self):
        self.fails(409, self.act, self.make()["id"], "publish")

    def test_edit_rules(self):
        pid = self.approved()
        self.act(pid, "edit", changes={"scheduled_at": "2030-01-01T00:00:00Z"})
        self.assertEqual(store.get(pid)["status"], "approved")
        self.act(pid, "edit", changes={"text": "new", "tags": [" #a ", ""], "link": "https://e.com/"})
        p = store.get(pid)
        self.assertEqual((p["status"], p["tags"]), ("draft", ["a"]))
        self.assertIn("utm_source=fake", p["link"])
        for bad in ({"media": ["/etc/passwd"]}, {"channel": "x"}, {}, {"link": "javascript:alert(1)"}, {"scheduled_at": "2030-01-01"}, {"scheduled_at": "zz"}, {"tags": "a"}, {"text": 1}):
            with self.subTest(bad), self.assertRaises(api.ApiFail):
                self.act(pid, "edit", changes=bad)

    def test_resolve_only_from_waiting_states(self):
        pid = self.approved()
        self.fails(409, self.act, pid, "confirm_failed")
        store.transition(pid, "publishing")
        self.fails(409, self.act, pid, "confirm_failed")
        store.transition(pid, "needs_check")
        self.fails(400, self.act, pid, "confirm_published", url="javascript:1")
        self.act(pid, "confirm_published", url="https://e.com/p")
        self.assertEqual(store.get(pid)["result"]["permalink"], "https://e.com/p")

    def test_stuck_publishing_can_be_released(self):
        pid = self.approved()
        store.transition(pid, "publishing")
        self.assertEqual(self.view(pid)["actions"], [])
        self.fails(409, self.act, pid, "unstick")
        later = api.state(self.ctx, datetime.now(timezone.utc) + timedelta(hours=1))["posts"][0]
        self.assertEqual(later["actions"], ["unstick"])

    def test_manual_package(self):
        pid = self.approved(channel="hand")
        self.assertIn("package", self.view(pid)["actions"])
        self.fails(400, self.act, pid, "publish")
        mod = ModuleType("hub.package")
        mod.build_package = lambda post: Path("/tmp") / post["status"]
        with mock.patch.dict(sys.modules, {"hub.package": mod}):
            self.assertEqual(self.act(pid, "package")["package"], "/tmp/manual_ready")
        with mock.patch.dict(sys.modules, {"hub.package": None}):
            self.fails(503, self.act, pid, "package")

    def test_bulk_reports_each(self):
        a, b = self.make(), self.make(text="x" * 60)
        items = [{"id": p["id"], "content_key": store.content_key(p)} for p in (a, b)]
        r = api.bulk(self.ctx, {"action": "submit", "items": items})["results"]
        self.assertEqual([x["ok"] for x in r], [True, False])
        self.fails(400, api.bulk, self.ctx, {"action": "publish", "items": items})


class Views(Base):
    def test_unknown_channel_and_bad_links(self):
        p = self.make(channel="nope")
        store.edit(p["id"], link="javascript:alert(1)")
        v = self.view(p["id"])
        self.assertIsNone(v["link"])
        self.assertEqual(v["actions"], ["edit"])
        self.assertIn("채널 모듈 없음", v["problems"][0])

    def test_render_text_from_channel_module_and_fallback(self):
        mod = ModuleType("channels.zz_test")
        mod.CHANNELS, mod.render_text = (fake(),), lambda post: "조립:" + post["text"]
        pid = self.make(text="a", tags=["t"])["id"]
        self.assertEqual((self.view(pid)["rendered"], self.view(pid)["rendered_exact"]), ("a\n\n#t", False))
        api._rendered.cache_clear()
        with mock.patch.dict(sys.modules, {"channels.zz_test": mod}):
            self.assertEqual((self.view(pid)["rendered"], self.view(pid)["rendered_exact"]), ("조립:a", True))

    def test_broken_registry_still_shows_posts(self):
        self.make()
        with mock.patch.object(registry, "all_channels", side_effect=SyntaxError("x")):
            s = api.state(self.ctx)
        self.assertEqual(len(s["posts"]), 1)
        self.assertIn("SyntaxError", s["error"])

    def test_channel_view_has_no_values(self):
        s = api.state(self.ctx)
        self.assertNotIn(SECRET, json.dumps(s))
        self.assertTrue(s["channels"][0]["env"][0]["set"])

    def test_channel_calls(self):
        soon = (datetime.now(timezone.utc) + timedelta(days=3, hours=1)).isoformat()
        chs = {"fake": fake(check=lambda e: {"user": "u", "raw": {"x": 1}}, token_info=lambda e: TokenInfo(soon, "n"))}
        with mock.patch.object(registry, "all_channels", lambda: chs):
            self.assertEqual(api.channel_act(self.ctx, "check", "fake")["account"], {"user": "u"})
            self.assertEqual(api.channel_act(self.ctx, "token", "fake")["days"], 3)
            self.env = {}
            with self.assertRaisesRegex(api.ApiFail, "MKT_FAKE"):
                api.channel_act(self.ctx, "check", "fake")

    def test_range(self):
        for h, want in ((None, None), ("bytes=0-3", (0, 3)), ("bytes=5-", (5, 9)), ("bytes=-4", (6, 9)), ("bytes=2-99", (2, 9)), ("bytes=0-1,3-4", None), ("bytes=5-2", None)):
            self.assertEqual(server.parse_range(h, 10), want, h)
        for h in ("bytes=10-", "bytes=-0"):
            with self.assertRaises(ValueError):
                server.parse_range(h, 10)


class Http(Base):
    def channels(self):
        def leak(env):
            raise ChannelError(f"거절됨 {env['MKT_FAKE']}")
        return [fake(check=leak)]

    def setUp(self):
        super().setUp()
        self.srv = server.make_server(self.ctx, 0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.port = self.srv.server_port
        self.host = f"127.0.0.1:{self.port}"

    def req(self, method, path, body=None, headers=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(c.close)
        c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        head = {"Host": host or self.host, **({"Content-Length": str(len(body))} if body is not None else {}), "X-Admin-Key": self.srv.key, **(headers or {})}
        for k, v in head.items():
            if v is not None:
                c.putheader(k, v)
        c.endheaders(body)
        r = c.getresponse()
        return r.status, dict(r.getheaders()), r.read()

    def post(self, path, obj, **over):
        head = {"Origin": f"http://{self.host}", "X-Admin-Key": self.srv.key, "Content-Type": "application/json", **over}
        return self.req("POST", path, json.dumps(obj).encode(), head)

    def test_bound_to_loopback_and_headers(self):
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")
        for path in ("/", "/app.js", "/previews.js", "/style.css", "/favicon.svg", "/api/state"):
            s, h, _ = self.req("GET", path)
            self.assertEqual(s, 200, path)
            self.assertEqual((h["Cache-Control"], h["X-Content-Type-Options"]), ("no-store", "nosniff"))
            self.assertIn("script-src 'self';", h["Content-Security-Policy"])
            self.assertNotIn("unsafe", h["Content-Security-Policy"])

    def test_host_allowlist(self):
        for host in ("evil.com", f"evil.com:{self.port}", "127.0.0.1", "127.0.0.1:1"):
            self.assertEqual(self.req("GET", "/api/state", host=host)[0], 421, host)
        self.assertEqual(self.req("GET", "/api/state", host=f"localhost:{self.port}")[0], 200)

    def test_cross_site_read_refused(self):
        self.assertEqual(self.req("GET", "/api/state", headers={"Sec-Fetch-Site": "cross-site"})[0], 403)

    def test_write_checks(self):
        p = self.make()
        path, body = f"/api/posts/{p['id']}/submit", {"content_key": store.content_key(p)}
        for over, want in (({"Origin": None}, 403), ({"Origin": "http://evil.com"}, 403), ({"Origin": "null"}, 403), ({"X-Admin-Key": None}, 401),
                           ({"X-Admin-Key": "x"}, 401), ({"Content-Type": "text/plain"}, 415), ({"Content-Length": str(server.MAX_BODY + 1)}, 413),
                           ({"Content-Length": "-1"}, 411), ({"Transfer-Encoding": "chunked"}, 411)):
            with self.subTest(over):
                self.assertEqual(self.post(path, body, **over)[0], want)
        self.assertEqual(store.get(p["id"])["status"], "draft")
        self.assertEqual(self.post(path, [])[0], 400)
        self.assertEqual(self.post(path, body)[0], 200)
        self.assertEqual(store.get(p["id"])["status"], "pending")
        self.assertEqual(self.post(path, body)[0], 409)
        self.assertEqual(self.post(f"/api/posts/{p['id']}/delete", body)[0], 404)
        self.assertEqual(self.req("PUT", path, b"")[0], 501)

    def test_media_only_registered(self):
        src = self.tmp / "a.png"
        Image.new("RGB", (20, 10)).save(src)
        post = self.make(type="image", media=[str(src)])
        url = self.view(post["id"])["media"][0]["url"]
        data = src.read_bytes()
        s, h, b = self.req("GET", url)
        self.assertEqual((s, h["Content-Type"], b), (200, "image/png", data))
        s, h, b = self.req("GET", url, headers={"Range": "bytes=2-5"})
        self.assertEqual((s, h["Content-Range"], b), (206, f"bytes 2-5/{len(data)}", data[2:6]))
        self.assertEqual(self.req("GET", url, headers={"Range": "bytes=99999-"})[0], 416)
        self.assertEqual(self.req("HEAD", url)[2], b"")
        stray = store.state_dir() / "media" / ("0" * 64 + ".png")
        stray.write_bytes(data)
        for bad in (f"/media/{stray.name}", "/media/../posts/x.json", "/media/%2e%2e/.lock", "/../hub/env.py", "/static/app.js", "//etc/passwd", f"/posts/{post['id']}.json"):
            self.assertEqual(self.req("GET", bad)[0], 404, bad)

    def test_media_symlink_and_type(self):
        outside = self.tmp / "secret.png"
        outside.write_bytes(b"secret")
        d = store.state_dir() / "media"
        d.mkdir(parents=True)
        link, page = f"media/{'a' * 64}.png", f"media/{'b' * 64}.html"
        (store.state_dir() / link).symlink_to(outside)
        (store.state_dir() / page).write_text("<script>")
        self.make(type="image", media=[link])
        self.make(type="image", media=[page])
        self.assertEqual([self.req("GET", f"/{m}")[0] for m in (link, page)], [404, 404])

    def test_secret_masked_in_errors(self):
        s, _, b = self.post("/api/channels/fake/check", {})
        self.assertEqual(s, 502)
        self.assertNotIn(SECRET.encode(), b)
        self.assertIn(b"***", b)

    def test_unchanged_state_is_short(self):
        rev = json.loads(self.req("GET", "/api/state")[2])["rev"]
        self.assertEqual(set(json.loads(self.req("GET", f"/api/state?rev={rev}")[2])), {"rev", "unchanged"})


class Static(unittest.TestCase):
    def test_no_inline_or_unsafe_code(self):
        d = server.STATIC_DIR
        page = (d / "index.html").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)|\son\w+=|\sstyle=|https?://", page))
        js = "".join((d / n).read_text(encoding="utf-8") for n in ("app.js", "previews.js"))
        self.assertIsNone(re.search(r"\.(inner|outer)HTML|insertAdjacentHTML|document\.write|\beval\(|\b(alert|confirm|prompt)\(", js))


DEMO = """
import os, sys, pathlib, socket, subprocess, urllib.request
sys.path.insert(0, sys.argv[1]); tmp = pathlib.Path(sys.argv[2])
from admin import demo
demo.make_media = lambda d: dict.fromkeys(("memo_video", "beast_video")) | {"feed": [str(demo.ASSETS / f"daily_memo_feed_4x5_{i}.jpg") for i in range(3)]} | dict.fromkeys(
    ("memo_wide", "beast_wide", "beast_map", "beast_sq", "beast_pin", "luck_45", "luck_45b", "luck_wide"), str(demo.ASSETS / "daily_memo_feed_4x5_0.jpg"))
from hub import registry, rest
from admin import api
real = dict(api.channels()[0])
ctx = demo.start(tmp); demo.lock_subprocess()
def blocked(fn):
    try: fn()
    except demo.DemoBlocked: return True
    except OSError as e: return isinstance(getattr(e, "reason", None), demo.DemoBlocked)
    return False
assert blocked(lambda: socket.create_connection(("93.184.216.34", 80), 1))
assert blocked(lambda: socket.getaddrinfo("example.com", 80))
assert blocked(lambda: urllib.request.urlopen("https://example.com", timeout=1))
assert blocked(lambda: rest.transport(None, 1))
assert blocked(lambda: subprocess.run(["curl", "https://example.com"]))
assert not demo._local_ffmpeg("subprocess.Popen", ("/x/ffmpeg", ["ffmpeg", "-i", "https://e.com"], None, None))
for c in registry.all_channels().values():
    for k in ("publish", "check", "token_info", "refresh", "delete", "metrics"):
        fn, old = getattr(c, k), getattr(real.get(c.id), k, None)
        assert fn is None or (fn is not old and fn.__module__ == "admin.demo"), (c.id, k)
s = api.state(ctx)
assert s["demo"] and len(s["posts"]) >= 15 and not s["error"], s["error"]
assert {"pending", "failed", "needs_check", "manual_ready", "published"} <= {p["status"] for p in s["posts"]}
print("demo-ok")
"""


class Demo(unittest.TestCase):
    def test_demo_blocks_outside(self):
        """감사 훅은 해제할 수 없으므로 별도 프로세스에서 확인한다."""
        with tempfile.TemporaryDirectory() as tmp:
            env = {k: v for k, v in os.environ.items() if not k.startswith(("MKT_", "SLACK_"))}
            r = subprocess.run([sys.executable, "-c", DEMO, str(MARKETING_DIR), tmp], capture_output=True, text=True, timeout=120,
                               env={**env, "MKT_STATE_DIR": f"{tmp}/state", "MKT_ENV_FILE": f"{tmp}/none.env"})
        self.assertIn("demo-ok", r.stdout, r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
