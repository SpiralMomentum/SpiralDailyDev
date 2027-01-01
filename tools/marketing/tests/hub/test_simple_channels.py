"""Telegram, Discord, Bluesky, Mastodon, Dev.to 채널. 네트워크는 hub.rest.transport 를 대체해 요청을 검증한다."""
import json
import os
import re
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from PIL import Image

from channels import _simple, bluesky, devto, discord, mastodon, telegram
from hub import rest
from hub.contract import AmbiguousPublish, ChannelError, validate_post

LINK = "https://play.google.com/store/apps/details?id=com.spiral.memo&utm_source=x&utm_medium=social&utm_campaign=memo_launch"
HOOK_TOKEN = "hookSecret-Token_1"
ENVS = {
    "telegram": {"MKT_TG_BOT_TOKEN": "123:tgSecret", "MKT_TG_CHAT_ID": "@mychan"},
    "discord": {"MKT_DISCORD_WEBHOOK": f"https://discord.com/api/webhooks/42/{HOOK_TOKEN}"},
    "bluesky": {"MKT_BSKY_HANDLE": "@me.bsky.social", "MKT_BSKY_APP_PASSWORD": "app-pass-word"},
    "mastodon": {"MKT_MASTODON_BASE": "https://masto.example/", "MKT_MASTODON_TOKEN": "mastoSecret"},
    "devto": {"MKT_DEVTO_API_KEY": "devSecret"},
}
CHANNELS = {m.CHANNEL.id: m.CHANNEL for m in (telegram, discord, bluesky, mastodon, devto)}


def reply(body=None, status=200, headers=None):
    return rest.Response(status, headers or {}, body if isinstance(body, bytes) else json.dumps(body or {}).encode())


def post(type="text", **kw):
    return {"id": "20270101-memo-x-abc123", "created_at": "2027-01-01T00:00:00+00:00", "type": type, "text": "안녕하세요",
            "title": "", "media": [], "link": "", "tags": [], "options": {}, "ai_generated": False, **kw}


def parts(req):
    """multipart 본문 -> {필드명: (헤더, bytes)}"""
    boundary = req.get_header("Content-type").split("boundary=")[1].encode()
    chunks = [c[2:-2].split(b"\r\n\r\n", 1) for c in req.data.split(b"--" + boundary)[1:-1]]
    return {re.search(r' name="([^"]+)"', h.decode())[1]: (h.decode(), b) for h, b in chunks}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for p in (mock.patch.dict(os.environ, {"MKT_STATE_DIR": tmp.name, "MKT_ENV_FILE": f"{tmp.name}/env"}),
                  mock.patch("time.sleep")):
            p.start()
            self.addCleanup(p.stop)

    def image(self, name="a.jpg", size=(40, 50), fmt="JPEG"):
        Image.new("RGB", size, "red").save(self.dir / name, fmt)
        return str(self.dir / name)

    def video(self, name="v.mp4"):
        (self.dir / name).write_bytes(b"\0\0\0\x18ftypisom" + b"\0" * 64)
        return str(self.dir / name)

    def sparse(self, name, head, size):
        with (self.dir / name).open("wb") as f:
            f.write(head)
            f.truncate(size)
        return str(self.dir / name)

    def run_with(self, responses, fn):
        """responses 를 차례로 돌려주고 (결과 또는 예외, 요청 목록) 을 돌려준다."""
        calls, seq = [], iter(responses)

        def fake(req, timeout):
            calls.append(req)
            r = next(seq)
            if isinstance(r, Exception):
                raise r
            return r
        with mock.patch.object(rest, "transport", side_effect=fake):
            try:
                out = fn()
            except ChannelError as e:
                out = e
        self.assertIsNone(next(seq, None), "쓰지 않은 응답이 남음")
        return out, calls

    def publish(self, cid, p, responses, env=None):
        return self.run_with(responses, lambda: CHANNELS[cid].publish(env or ENVS[cid], p))

    def errors(self, cid, p):
        return validate_post(CHANNELS[cid], p)


class Common(Base):
    def test_channel_definitions(self):
        for cid, ch in CHANNELS.items():
            with self.subTest(cid):
                self.assertTrue(ch.env and ch.setup_url and ch.setup_steps and ch.publish and ch.check and ch.delete)
                self.assertTrue(all(k.help for k in ch.env))
                self.assertIsNone(ch.token_info(ENVS[cid]).expires_at)

    def test_compose_skips_present_link_and_tags(self):
        p = post(text="본문 https://a.com #메모", link="https://a.com", tags=["메모", "#일 기", "", "일기"])
        self.assertEqual(_simple.compose(p), "본문 https://a.com #메모\n\n#일기")
        self.assertEqual(_simple.compose(post(link="https://a.com", tags=["x"]), tags=False), "안녕하세요\n\nhttps://a.com")

    def test_url_spans_stop_at_korean_and_punctuation(self):
        text = "보기 https://a.com/x을 (https://b.com/y). https://c.com/z(1), 끝"
        self.assertEqual([text[a:b] for a, b in _simple.url_spans(text)], ["https://a.com/x", "https://b.com/y", "https://c.com/z(1)"])

    def test_format_is_sniffed_not_trusted_from_extension(self):
        png = self.image("fake.jpg", fmt="PNG")
        self.assertEqual(_simple.load(png, 0, "X", discord.RULES).name, "media_0.png")
        (self.dir / "note.jpg").write_text("hello")
        self.assertIn("지원하지 않는 형식", self.errors("discord", post("image", media=[str(self.dir / "note.jpg")]))[0])

    def test_video_in_image_type_rejected(self):
        for cid in ("telegram", "discord", "bluesky", "mastodon"):
            with self.subTest(cid):
                self.assertTrue(self.errors(cid, post("image", media=[self.video()])))

    def test_http_media_url_rejected(self):
        self.assertIn("https URL", self.errors("discord", post("image", media=["http://a.com/a.jpg"]))[0])

    def test_remote_media_is_rechecked_after_download(self):
        r, calls = self.publish("mastodon", post("image", media=["https://a.com/a.jpg"]), [reply(b"<html>")])
        self.assertIsInstance(r, ChannelError)
        self.assertEqual([c.full_url for c in calls], ["https://a.com/a.jpg"])

    def test_malformed_settings_never_reach_network_or_message(self):
        bad = {"telegram": {"MKT_TG_BOT_TOKEN": "123:bad secret"}, "discord": {"MKT_DISCORD_WEBHOOK": "https://evil.example/api/webhooks/1/badsecret"},
               "bluesky": {"MKT_BSKY_APP_PASSWORD": "bad\nsecret"}, "mastodon": {"MKT_MASTODON_TOKEN": "bad\nsecret"},
               "devto": {"MKT_DEVTO_API_KEY": "bad secret"}}
        for cid, change in bad.items():
            with self.subTest(cid):
                r, calls = self.run_with([], lambda: CHANNELS[cid].check({**ENVS[cid], **change}))
                self.assertIsInstance(r, ChannelError)
                self.assertNotIn("secret", str(r))
                self.assertEqual(calls, [])

    def test_trailing_newline_in_token_is_trimmed(self):
        _, calls = self.run_with([reply({"id": 1})], lambda: devto.check({"MKT_DEVTO_API_KEY": "devSecret\n"}))
        self.assertEqual(calls[0].get_header("Api-key"), "devSecret")

    def test_final_call_failures(self):
        """마지막 게시 호출: 타임아웃·5xx·해석 불가 2xx 는 불명확, 4xx 는 게시 안 됨. 토큰은 가린다."""
        before = {"telegram": [], "discord": [reply({"id": "42"})], "mastodon": [], "devto": [],
                  "bluesky": [reply({"accessJwt": "jwtSecret", "did": "did:plc:me"})]}
        leak = b"tgSecret hookSecret-Token_1 jwtSecret mastoSecret devSecret"
        for cid, pre in before.items():
            p = post("article", title="제목") if cid == "devto" else post()
            for last, want in ((TimeoutError("x"), AmbiguousPublish), (reply(leak, 503), AmbiguousPublish),
                               (reply(b"<html>"), AmbiguousPublish), (reply(b"{}"), AmbiguousPublish),
                               (reply({"description": "no", "error": "no"}, 400), ChannelError)):
                with self.subTest(cid, last=str(last)[:40]):
                    r, calls = self.publish(cid, p, [*pre, last])
                    self.assertIsInstance(r, want)
                    self.assertEqual(isinstance(r, AmbiguousPublish), want is AmbiguousPublish)
                    self.assertEqual(len(calls), len(pre) + 1)   # 재시도하지 않음
                    own = {"telegram": "123:tgSecret", "discord": HOOK_TOKEN, "bluesky": "jwtSecret",
                           "mastodon": "mastoSecret", "devto": "devSecret"}[cid]
                    self.assertNotIn(own, str(r))


class Telegram(Base):
    API = "https://api.telegram.org/bot123:tgSecret/"

    def sent(self, result):
        return reply({"ok": True, "result": result})

    def test_text(self):
        msg = {"message_id": 7, "chat": {"id": -1001, "username": "mychan"}}
        r, (req,) = self.publish("telegram", post(link=LINK, tags=["메모"]), [self.sent(msg)])
        self.assertEqual((r.media_id, r.permalink), ("7", "https://t.me/mychan/7"))
        self.assertEqual((req.method, req.full_url), ("POST", self.API + "sendMessage"))
        self.assertEqual(parse_qs(req.data.decode()), {"chat_id": ["@mychan"], "text": [f"안녕하세요\n\n{LINK}\n\n#메모"]})

    def test_photo_upload_and_private_permalink(self):
        path = self.image()
        r, (req,) = self.publish("telegram", post("image", media=[path]), [self.sent({"message_id": 8, "chat": {"id": -1001234}})])
        self.assertEqual(r.permalink, "https://t.me/c/1234/8")
        self.assertEqual(req.full_url, self.API + "sendPhoto")
        body = parts(req)
        self.assertEqual(body["photo"][1], b"attach://file0")
        self.assertEqual(body["file0"][1], Path(path).read_bytes())
        self.assertIn("Content-Type: image/jpeg", body["file0"][0])
        self.assertEqual(body["caption"][1].decode(), "안녕하세요")

    def test_video_url_is_passed_through(self):
        _, (req,) = self.publish("telegram", post("video", text="", media=["https://a.com/v.mp4"]), [self.sent({"message_id": 1})])
        self.assertEqual(req.full_url, self.API + "sendVideo")
        self.assertEqual(parse_qs(req.data.decode()), {"chat_id": ["@mychan"], "video": ["https://a.com/v.mp4"], "supports_streaming": ["true"]})

    def test_group_caption_on_first_only(self):
        p = post("carousel", media=[self.image(), "https://a.com/v.mp4", self.image("b.png", fmt="PNG")])
        r, (req,) = self.publish("telegram", p, [self.sent([{"message_id": i, "chat": {"username": "c"}} for i in (1, 2, 3)])])
        self.assertEqual((r.media_id, r.permalink), ("1,2,3", "https://t.me/c/1"))
        body = parts(req)
        self.assertEqual(json.loads(body["media"][1]), [
            {"type": "photo", "media": "attach://file0", "caption": "안녕하세요"},
            {"type": "video", "media": "https://a.com/v.mp4"}, {"type": "photo", "media": "attach://file2"}])
        self.assertEqual({"file0", "file2"}, {k for k in body if k.startswith("file")})

    def test_rate_limit_from_body(self):
        r, _ = self.publish("telegram", post(), [reply({"ok": False, "error_code": 429, "description": "Too Many Requests",
                                                        "parameters": {"retry_after": 9}}, 429)])
        self.assertNotIsInstance(r, AmbiguousPublish)
        self.assertEqual((r.transient, r.retry_after, r.code), (True, 9, 429))

    def test_validate_limits(self):
        long = "가" * 1025
        self.assertEqual(self.errors("telegram", post(text=long)), [])
        self.assertIn("캡션 1025자 > 1024", self.errors("telegram", post("image", text=long, media=[self.image()]))[0])
        self.assertTrue(self.errors("telegram", post(text="가" * 4000, link=LINK)))
        self.assertIn("media 2~10", self.errors("telegram", post("carousel", media=[self.image()]))[0])
        self.assertIn("비율", self.errors("telegram", post("image", media=[self.image("thin.png", (2100, 100), "PNG")]))[0])
        self.assertIn("10000", self.errors("telegram", post("image", media=[self.image("big.png", (9000, 1001), "PNG")]))[0])
        self.assertIn("바이트", self.errors("telegram", post("image", media=[self.sparse("l.jpg", b"\xff\xd8\xff", 10_000_001)]))[0])

    def test_check_and_delete(self):
        out, calls = self.run_with([self.sent({"id": 5, "username": "b"}), self.sent({"title": "T", "type": "channel"}),
                                    self.sent({"status": "administrator", "can_post_messages": False})],
                                   lambda: telegram.check(ENVS["telegram"]))
        self.assertEqual(out, {"bot": "b", "chat": "T", "chat_type": "channel", "can_post": False})
        self.assertEqual(parse_qs(calls[2].data.decode())["user_id"], ["5"])
        _, (req,) = self.run_with([self.sent(True)], lambda: telegram.delete(ENVS["telegram"], "1,2"))
        self.assertEqual(req.full_url, self.API + "deleteMessages")
        self.assertEqual(parse_qs(req.data.decode())["message_ids"], ["[1, 2]"])


class Discord(Base):
    INFO = {"id": "42", "name": "공지", "channel_id": "10", "guild_id": "20"}

    def test_text_disables_mentions(self):
        r, (get, req) = self.publish("discord", post(text="@everyone 안녕", link=LINK, tags=["x"]),
                                     [reply(self.INFO), reply({"id": "99", "channel_id": "10"})])
        self.assertEqual((r.media_id, r.permalink), ("99", "https://discord.com/channels/20/10/99"))
        hook = ENVS["discord"]["MKT_DISCORD_WEBHOOK"]
        self.assertEqual((get.method, get.full_url, req.method, req.full_url), ("GET", hook, "POST", hook + "?wait=true"))
        self.assertEqual(json.loads(req.data), {"content": f"@everyone 안녕\n\n{LINK}", "allowed_mentions": {"parse": []}})

    def test_files_with_alt(self):
        p = post("carousel", media=[self.image(), self.video()], options={"alt": ["앱 화면"]})
        _, (_, req) = self.publish("discord", p, [reply(self.INFO), reply({"id": "1"})])
        body = parts(req)
        self.assertEqual(json.loads(body["payload_json"][1]), {
            "content": "안녕하세요", "allowed_mentions": {"parse": []},
            "attachments": [{"id": 0, "filename": "media_0.jpg", "description": "앱 화면"}, {"id": 1, "filename": "media_1.mp4"}]})
        self.assertIn('filename="media_0.jpg"', body["files[0]"][0])
        self.assertIn("Content-Type: video/mp4", body["files[1]"][0])

    def test_deleted_webhook_stops_before_post(self):
        r, calls = self.publish("discord", post(), [reply({"message": "Unknown Webhook", "code": 10015}, 404)])
        self.assertEqual((r.status, len(calls)), (404, 1))
        self.assertNotIsInstance(r, AmbiguousPublish)

    def test_validate(self):
        self.assertTrue(self.errors("discord", post(text="a" * 1990, link=LINK)))
        self.assertIn("1024", self.errors("discord", post("image", media=[self.image()], options={"alt": "a" * 1025}))[0])
        self.assertIn("media 보다 많음", self.errors("discord", post("image", media=[self.image()], options={"alt": ["a", "b"]}))[0])
        big = self.sparse("v2.mp4", b"\0\0\0\x18ftypisom", 20 * 1024 * 1024 + 1)
        self.assertIn("바이트", self.errors("discord", post("video", media=[big]))[0])

    def test_delete(self):
        _, (req,) = self.run_with([reply(b"", 204)], lambda: discord.delete(ENVS["discord"], "99"))
        self.assertEqual((req.method, req.full_url), ("DELETE", ENVS["discord"]["MKT_DISCORD_WEBHOOK"] + "/messages/99"))


class Bluesky(Base):
    SESSION = {"accessJwt": "jwtSecret", "refreshJwt": "r", "did": "did:plc:me", "handle": "me.bsky.social", "emailConfirmed": True,
               "didDoc": {"service": [{"id": "#atproto_pds", "serviceEndpoint": "https://pds.example"}]}}
    BLOB = {"$type": "blob", "ref": {"$link": "bafy"}, "mimeType": "image/jpeg", "size": 1}
    DONE = {"uri": "at://did:plc:me/app.bsky.feed.post/k", "cid": "c"}

    def cut(self, body, f):
        return body.encode()[f["index"]["byteStart"]:f["index"]["byteEnd"]].decode()

    def test_facets_korean_byte_offsets(self):
        p = post(text="한글😀 보기 https://a.com/한글 #메모장! #1등", link=LINK, tags=["일기"])
        body, found = bluesky.render_text(p), bluesky.facets(p)
        self.assertEqual([(self.cut(body, f), f["features"][0].get("uri") or f["features"][0]["tag"]) for f in found], [
            ("https://a.com/", "https://a.com/"), ("#메모장", "메모장"),
            ("play.google.com/store/apps/details", LINK), ("#일기", "일기")])
        self.assertEqual(found[0]["index"], {"byteStart": 3 * 2 + 4 + 1 + 3 * 2 + 1, "byteEnd": 18 + 14})

    def test_facet_offsets_match_official_example(self):
        text = "✨ example mentioning @atproto.com to share the URL 👨‍❤️‍👨 https://en.wikipedia.org/wiki/CBOR."
        self.assertEqual([f["index"] for f in bluesky.facets(post(text=text))], [{"byteStart": 74, "byteEnd": 108}])

    def test_link_only_and_non_ascii_link(self):
        p = post("image", text="", link="https://a.com/한글?x=1")
        (f,) = bluesky.facets(p)
        self.assertEqual((self.cut(bluesky.render_text(p), f), f["features"][0]["uri"]),
                         ("a.com/한글", "https://a.com/%ED%95%9C%EA%B8%80?x=1"))

    def test_long_link_is_shortened(self):
        shown = bluesky.shown_link("https://a.com/" + "x" * 80)
        self.assertEqual((len(shown), shown[-1]), (40, "…"))

    def test_graphemes(self):
        for text, n in (("한글", 2), ("👨‍❤️‍👨", 1), ("👍🏽", 1), ("🇰🇷🇺🇸", 2), ("e\u0301", 1), ("\u1112\u1161\u11ab", 1), ("a\r\nb", 3), ("", 0)):
            self.assertEqual(bluesky.graphemes(text), n, text)

    def test_record_key_is_deterministic_tid(self):
        a, b = bluesky.record_key(post()), bluesky.record_key(post(id="other"))
        self.assertEqual(a, bluesky.record_key(post(text="다른 글")))
        self.assertNotEqual(a, b)
        self.assertRegex(a, r"^[234567abcdefghij][234567abcdefghijklmnopqrstuvwxyz]{12}$")
        n = 0
        for c in a:
            n = n * 32 + bluesky.B32.index(c)
        self.assertEqual((n >> 10) // 1_000_000, int(datetime(2027, 1, 1, tzinfo=timezone.utc).timestamp()))

    def test_text_post(self):
        r, (login, put) = self.publish("bluesky", post(tags=["메모"]), [reply(self.SESSION), reply(self.DONE)])
        rkey = bluesky.record_key(post())
        self.assertEqual((r.media_id, r.permalink), (self.DONE["uri"], f"https://bsky.app/profile/me.bsky.social/post/{rkey}"))
        self.assertEqual(login.full_url, "https://bsky.social/xrpc/com.atproto.server.createSession")
        self.assertEqual(json.loads(login.data), {"identifier": "me.bsky.social", "password": "app-pass-word"})
        self.assertEqual(put.full_url, "https://pds.example/xrpc/com.atproto.repo.putRecord")
        self.assertEqual(put.get_header("Authorization"), "Bearer jwtSecret")
        body = json.loads(put.data)
        self.assertEqual((body["repo"], body["collection"], body["rkey"]), ("did:plc:me", "app.bsky.feed.post", rkey))
        self.assertEqual((body["record"]["text"], body["record"]["langs"]), ("안녕하세요\n\n#메모", ["ko"]))
        self.assertRegex(body["record"]["createdAt"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")
        self.assertNotIn("embed", body["record"])

    def test_images_with_alt_and_ratio(self):
        paths = [self.image(), self.image("b.png", (30, 10), "PNG")]
        r, calls = self.publish("bluesky", post("carousel", media=paths, options={"alt": ["첫 화면"]}),
                                [reply(self.SESSION), reply({"blob": self.BLOB}), reply({"blob": self.BLOB}), reply(self.DONE)])
        self.assertEqual(r.media_id, self.DONE["uri"])
        self.assertEqual([c.get_header("Content-type") for c in calls[1:3]], ["image/jpeg", "image/png"])
        self.assertEqual(calls[1].data, Path(paths[0]).read_bytes())
        self.assertEqual(json.loads(calls[3].data)["record"]["embed"], {"$type": "app.bsky.embed.images", "images": [
            {"alt": "첫 화면", "image": self.BLOB, "aspectRatio": {"width": 40, "height": 50}},
            {"alt": "", "image": self.BLOB, "aspectRatio": {"width": 30, "height": 10}}]})

    def test_video_flow(self):
        job = {"jobId": "j1", "did": "did:plc:me", "state": "JOB_STATE_CREATED"}
        with mock.patch.object(_simple, "video_size", return_value=(1080, 1920)):
            _, calls = self.publish("bluesky", post("video", media=[self.video()], options={"alt": "시연"}), [
                reply(self.SESSION), reply({"token": "svc"}), reply(job), reply({"jobStatus": {**job, "state": "JOB_STATE_ENCODING"}}),
                reply({"jobStatus": {**job, "state": "JOB_STATE_COMPLETED", "blob": self.BLOB}}), reply(self.DONE)])
        auth = parse_qs(urlsplit(calls[1].full_url).query)
        self.assertEqual((auth["aud"], auth["lxm"]), (["did:web:pds.example"], ["com.atproto.repo.uploadBlob"]))
        up = urlsplit(calls[2].full_url)
        self.assertEqual((up.netloc, up.path), ("video.bsky.app", "/xrpc/app.bsky.video.uploadVideo"))
        self.assertEqual(parse_qs(up.query), {"did": ["did:plc:me"], "name": ["media_0.mp4"]})
        self.assertEqual((calls[2].get_header("Authorization"), calls[2].get_header("Content-type")), ("Bearer svc", "video/mp4"))
        self.assertEqual(urlsplit(calls[3].full_url).query, "jobId=j1")
        self.assertEqual(json.loads(calls[5].data)["record"]["embed"], {
            "$type": "app.bsky.embed.video", "video": self.BLOB, "alt": "시연", "aspectRatio": {"width": 1080, "height": 1920}})

    def test_video_already_processed_uses_blob(self):
        with mock.patch.object(_simple, "video_size", return_value=None):
            r, _ = self.publish("bluesky", post("video", media=[self.video()]), [
                reply(self.SESSION), reply({"token": "svc"}), reply({"jobId": "j", "error": "already_exists", "blob": self.BLOB}, 409),
                reply(self.DONE)])
        self.assertEqual(r.media_id, self.DONE["uri"])

    def test_video_failures_do_not_publish(self):
        failed = {"jobStatus": {"jobId": "j", "state": "JOB_STATE_FAILED", "failureCode": "encoding_failure"}}
        cases = (([reply({**self.SESSION, "emailConfirmed": False})], "이메일 인증"),
                 ([reply(self.SESSION), reply({"token": "svc"}), reply(failed)], "encoding_failure"))
        for responses, want in cases:
            r, _ = self.publish("bluesky", post("video", media=[self.video()]), responses)
            self.assertNotIsInstance(r, AmbiguousPublish)
            self.assertIn(want, str(r))

    def test_login_failure_hides_password(self):
        r, _ = self.publish("bluesky", post(), [reply({"error": "AuthenticationRequired", "message": "app-pass-word"}, 401)])
        self.assertEqual(r.status, 401)
        self.assertNotIn("app-pass-word", str(r))

    def test_validate(self):
        self.assertEqual(self.errors("bluesky", post(text="가" * 260, link=LINK)), [])   # 34자로 축약
        self.assertIn("301자", self.errors("bluesky", post(text="가" * 265, link=LINK))[0])
        self.assertIn("2,000,000", self.errors("bluesky", post("image", media=[self.sparse("l.jpg", b"\xff\xd8\xff", 2_000_001)]))[0])
        self.assertIn("media 2~4", self.errors("bluesky", post("carousel", media=[self.image()] * 5))[0])

    def test_delete_and_metrics(self):
        uri = "at://did:plc:me/app.bsky.feed.post/3kabc"
        _, calls = self.run_with([reply(self.SESSION), reply({})], lambda: bluesky.delete(ENVS["bluesky"], uri))
        self.assertEqual(json.loads(calls[1].data), {"repo": "did:plc:me", "collection": "app.bsky.feed.post", "rkey": "3kabc"})
        r, calls = self.run_with([], lambda: bluesky.delete(ENVS["bluesky"], "3kabc"))
        self.assertIsInstance(r, ChannelError)
        out, (req,) = self.run_with([reply({"posts": [{"likeCount": 3, "replyCount": 1, "repostCount": 2, "quoteCount": 1}]})],
                                    lambda: bluesky.metrics({}, uri))
        self.assertEqual(out, {"likes": 3, "comments": 1, "shares": 3})
        self.assertEqual(parse_qs(urlsplit(req.full_url).query), {"uris": [uri]})
        self.assertIsNone(req.get_header("Authorization"))


class Mastodon(Base):
    API = "https://masto.example/api/"

    def test_text(self):
        r, (req,) = self.publish("mastodon", post(link=LINK, tags=["메모"]), [reply({"id": "5", "url": "https://masto.example/@me/5"})])
        self.assertEqual((r.media_id, r.permalink), ("5", "https://masto.example/@me/5"))
        self.assertEqual(req.full_url, self.API + "v1/statuses")
        self.assertEqual((req.get_header("Authorization"), req.get_header("Idempotency-key")), ("Bearer mastoSecret", post()["id"]))
        self.assertEqual(json.loads(req.data), {"status": f"안녕하세요\n\n{LINK}\n\n#메모", "visibility": "public", "language": "ko"})

    def test_async_media_waits(self):
        r, calls = self.publish("mastodon", post("video", media=[self.video()], options={"alt": "시연"}), [
            reply({"id": "77"}, 202), reply({"id": "77"}, 206), reply({"id": "77"}), reply({"id": "5"})])
        self.assertEqual(r.media_id, "5")
        self.assertEqual([c.full_url for c in calls], [self.API + "v2/media", *[self.API + "v1/media/77"] * 2, self.API + "v1/statuses"])
        self.assertEqual(parts(calls[0])["description"][1].decode(), "시연")
        self.assertEqual(json.loads(calls[3].data)["media_ids"], ["77"])

    def test_media_failure_is_not_ambiguous(self):
        for bad in ([reply({"error": "invalid"}, 422)], [reply({}, 500)] * 3, [reply({"id": "7"}, 202), reply({"error": "x"}, 422)]):
            r, _ = self.publish("mastodon", post("image", media=[self.image()]), bad)
            self.assertIsInstance(r, ChannelError)
            self.assertNotIsInstance(r, AmbiguousPublish)

    def test_processing_timeout(self):
        with mock.patch.object(mastodon, "POLL_MAX", 2):
            r, _ = self.publish("mastodon", post("image", media=[self.image()]), [reply({"id": "7"}, 202), *[reply({}, 206)] * 2])
        self.assertIn("끝나지 않음", str(r))

    def test_url_counts_as_23(self):
        self.assertEqual(mastodon.counted_length(f"가 {LINK} 나"), 2 + 23 + 2)
        self.assertEqual(self.errors("mastodon", post(text="가" * 475, link=LINK)), [])
        self.assertIn("501자", self.errors("mastodon", post(text="가" * 476, link=LINK))[0])

    def test_validate_options(self):
        self.assertIn("visibility", self.errors("mastodon", post(options={"visibility": "direct"}))[0])
        self.assertIn("media 2~4", self.errors("mastodon", post("carousel", media=[self.image()] * 5))[0])

    def test_check_delete_metrics(self):
        conf = {"configuration": {"statuses": {"max_characters": 1000}}}
        out, calls = self.run_with([reply({"id": "1", "acct": "me"}), reply(conf)],
                                   lambda: mastodon.check({**ENVS["mastodon"], "MKT_MASTODON_BASE": "masto.example"}))
        self.assertEqual((out["account"], out["max_characters"], calls[1].full_url), ("me", 1000, self.API + "v2/instance"))
        _, (req,) = self.run_with([reply({})], lambda: mastodon.delete(ENVS["mastodon"], "5"))
        self.assertEqual((req.method, req.full_url), ("DELETE", self.API + "v1/statuses/5"))
        out, _ = self.run_with([reply({"id": "5", "favourites_count": 2, "replies_count": 1, "reblogs_count": 3})],
                               lambda: mastodon.metrics(ENVS["mastodon"], "5"))
        self.assertEqual(out, {"likes": 2, "comments": 1, "shares": 3})


class DevTo(Base):
    def article(self, **kw):
        return post("article", **{"title": "개발기", "text": "# 시작", **kw})

    def test_publish(self):
        p = self.article(link=LINK, tags=["#Flutter", "dart"], media=["https://a.com/c.png"], ai_generated=True)
        r, (req,) = self.publish("devto", p, [reply({"id": 9, "url": "https://dev.to/me/x"}, 201)])
        self.assertEqual((r.media_id, r.permalink, dict(r.extra)), ("9", "https://dev.to/me/x", {}))
        self.assertEqual((req.method, req.full_url, req.get_header("Api-key")), ("POST", "https://dev.to/api/articles", "devSecret"))
        self.assertEqual(json.loads(req.data), {"article": {
            "title": "개발기", "body_markdown": f"# 시작\n\n{LINK}", "published": True, "tags": ["flutter", "dart"],
            "main_image": "https://a.com/c.png", "ai_disclosure_level": "some_ai"}})

    def test_draft_option(self):
        r, (req,) = self.publish("devto", self.article(options={"published": False}), [reply({"id": 9}, 201)])
        self.assertIs(json.loads(req.data)["article"]["published"], False)
        self.assertEqual(r.extra, {"draft": True})

    def test_validate(self):
        self.assertEqual(self.errors("devto", self.article()), [])
        for change, want in (({"title": " "}, "제목"), ({"title": "가" * 129}, "128"), ({"tags": list("abcde")}, "최대 4개"),
                             ({"tags": ["a-b"]}, "글자·숫자"), ({"media": [self.image()]}, "로컬 파일 불가"),
                             ({"text": "---\ntitle: x\n---"}, "front matter"), ({"text": ""}, "비어"),
                             ({"options": {"published": "false"}}, "true/false"), ({"text": "가" * 300_000}, "바이트")):
            with self.subTest(want):
                self.assertIn(want, " ".join(self.errors("devto", self.article(**change))))

    def test_delete_unpublishes_and_metrics(self):
        _, (req,) = self.run_with([reply({})], lambda: devto.delete(ENVS["devto"], "9"))
        self.assertEqual((req.method, req.full_url, json.loads(req.data)),
                         ("PUT", "https://dev.to/api/articles/9", {"article": {"published": False}}))
        out, _ = self.run_with([reply([{"id": 9, "page_views_count": 5, "public_reactions_count": 1, "comments_count": 0}])],
                               lambda: devto.metrics(ENVS["devto"], "9"))
        self.assertEqual(out, {"views": 5, "likes": 1, "comments": 0})
        out, calls = self.run_with([reply([]), reply({"id": 9, "public_reactions_count": 1})], lambda: devto.metrics(ENVS["devto"], "9"))
        self.assertEqual((out, len(calls)), ({"likes": 1}, 2))


class VideoProbe(unittest.TestCase):
    def test_real_mp4_size_and_broken_file(self):
        import subprocess
        import imageio_ffmpeg
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi", "-i", "color=s=64x96:d=0.2",
                            "-pix_fmt", "yuv420p", f"{d}/v.mp4"], check=True)
            data = Path(d, "v.mp4").read_bytes()
        self.assertEqual(_simple.sniff(data[:32]), "video/mp4")
        self.assertEqual(_simple.video_size(data), (64, 96))
        self.assertIsNone(_simple.video_size(b"broken"))


if __name__ == "__main__":
    unittest.main()
