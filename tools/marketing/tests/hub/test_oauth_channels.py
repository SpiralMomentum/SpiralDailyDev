import json
import os
import socket
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from PIL import Image

from channels import _oauth, _oauth_media, linkedin, pinterest, x, youtube
from common.envfile import parse_env
from hub import engine, rest, store
from hub.commands import oauth
from hub.contract import AmbiguousPublish, ChannelError, validate_post

FUTURE = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
PAST = "2020-01-01T00:00:00+00:00"


def reply(status=200, body=None, **headers):
    return rest.Response(status, {k.replace("_", "-"): v for k, v in headers.items()},
                         json.dumps(body).encode() if body is not None else b"")


def no_sleep(_):
    return None


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.env_path = self.dir / ".env"
        clean = {k: v for k, v in os.environ.items() if not k.startswith("MKT_") and k not in ("CI", "GITHUB_ACTIONS")}
        self.patch(mock.patch.dict(os.environ, {**clean, "MKT_STATE_DIR": str(self.dir / "state"),
                                                "MKT_ENV_FILE": str(self.env_path)}, clear=True))
        self.calls, self.replies = [], []
        self.patch(mock.patch.object(rest, "transport", self.transport))

    def patch(self, p):
        p.start()
        self.addCleanup(p.stop)

    def transport(self, req, timeout):
        self.calls.append(req)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def saved(self):
        return parse_env(self.env_path.read_text())

    def sent(self, i):
        return json.loads(self.calls[i].data)

    def form(self, i):
        return dict(urllib.parse.parse_qsl(self.calls[i].data.decode()))

    def head(self, i, name):
        return {k.lower(): v for k, v in self.calls[i].header_items()}.get(name.lower())

    def image(self, name="a.png", size=(20, 20), fmt="PNG"):
        p = self.dir / name
        Image.new("RGB", size).save(p, fmt)
        return str(p)

    def video(self, size=100, name="v.mp4", seconds=10.0):
        p = self.dir / name
        p.write_bytes(bytes(i % 251 for i in range(size)))
        self.patch(mock.patch.object(_oauth_media, "video_seconds", return_value=seconds))
        return str(p)


def post(kind="text", **kw):
    return {"id": "20270101-app-x-abc123", "app": "a", "type": kind, "title": "", "text": "안녕", "media": [], "link": "",
            "tags": [], "options": {}, "ai_generated": False, **kw}


class Tokens(Base):
    ENV = {"MKT_X_CLIENT_ID": "cid", "MKT_X_CLIENT_SECRET": "sec-ret", "MKT_X_REFRESH_TOKEN": "R0"}

    def new(self, n):
        return reply(body={"access_token": f"A{n}", "refresh_token": f"R{n}", "expires_in": 7200})

    def test_rotation_saved_before_use_and_reused(self):
        self.replies = [self.new(1)]
        self.assertEqual(_oauth.access_token(x.LOGIN, self.ENV), "A1")
        self.assertEqual(self.form(0), {"grant_type": "refresh_token", "refresh_token": "R0"})
        self.assertTrue(self.head(0, "Authorization").startswith("Basic "))
        self.assertEqual((self.saved()["MKT_X_ACCESS_TOKEN"], self.saved()["MKT_X_REFRESH_TOKEN"]), ("A1", "R1"))
        self.assertEqual(self.env_path.stat().st_mode & 0o777, 0o600)
        # 낡은 env 를 들고 있어도 .env 의 새 토큰을 쓴다
        self.assertEqual(_oauth.access_token(x.LOGIN, self.ENV), "A1")
        self.assertEqual(len(self.calls), 1)

    def test_public_client_sends_client_id_in_body(self):
        self.replies = [self.new(1)]
        _oauth.access_token(x.LOGIN, {**self.ENV, "MKT_X_CLIENT_SECRET": ""})
        self.assertEqual(self.form(0)["client_id"], "cid")
        self.assertIsNone(self.head(0, "Authorization"))

    def test_process_env_override_uses_newer_saved_token(self):
        os.environ["MKT_X_REFRESH_TOKEN"] = "R0"
        self.replies = [self.new(1), self.new(2), self.new(8)]
        _oauth.refresh(x.LOGIN, self.ENV)
        _oauth.refresh(x.LOGIN, self.ENV)
        self.assertEqual(self.form(1)["refresh_token"], "R1")
        # 환경변수를 새 토큰으로 바꾸면 .env 의 옛 계열을 쓰지 않는다
        os.environ["MKT_X_REFRESH_TOKEN"] = "R7"
        _oauth.refresh(x.LOGIN, {**self.ENV, "MKT_X_REFRESH_TOKEN": "R7"})
        self.assertEqual(self.form(2)["refresh_token"], "R7")

    def test_concurrent_callers_refresh_once(self):
        self.replies = [self.new(1)]
        got = []
        ts = [threading.Thread(target=lambda: got.append(_oauth.access_token(x.LOGIN, self.ENV))) for _ in range(6)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual((got, len(self.calls)), (["A1"] * 6, 1))

    def test_ci_refuses_implicit_rotation_but_explicit_refresh_works(self):
        os.environ["GITHUB_ACTIONS"] = "true"
        with self.assertRaisesRegex(ChannelError, "CI"):
            _oauth.access_token(x.LOGIN, self.ENV)
        self.assertEqual(self.calls, [])
        self.replies = [self.new(1)]
        values = x.CHANNEL.refresh(self.ENV)
        self.assertEqual((values["MKT_X_ACCESS_TOKEN"], values["MKT_X_REFRESH_TOKEN"]), ("A1", "R1"))
        self.assertIn("MKT_X_TOKEN_EXPIRES_AT", values)
        self.assertEqual(_oauth.access_token(x.LOGIN, self.ENV), "A1")

    def test_error_hides_secrets(self):
        self.replies = [reply(400, {"error": "bad R0secret sec-ret"})]
        with self.assertRaises(ChannelError) as c:
            _oauth.access_token(x.LOGIN, {**self.ENV, "MKT_X_REFRESH_TOKEN": "R0secret"})
        self.assertNotIn("R0secret", str(c.exception))
        self.assertNotIn("sec-ret", str(c.exception))
        self.assertIn("hub login x", str(c.exception))

    def test_token_info(self):
        self.assertTrue(x.CHANNEL.token_info(self.ENV).expires_at)   # 모르면 지금: 갱신 대상
        i = x.CHANNEL.token_info({**self.ENV, "MKT_X_TOKEN_EXPIRES_AT": PAST})
        self.assertEqual((i.expires_at, i.refreshable), (PAST, True))

    def test_linkedin_token_info_env_then_introspection(self):
        self.assertEqual(linkedin.token_info({"MKT_LINKEDIN_TOKEN": "t", "MKT_LINKEDIN_TOKEN_EXPIRES_AT": PAST}).expires_at, PAST)
        self.replies = [reply(body={"active": True, "expires_at": 1577836800})]
        env = {"MKT_LINKEDIN_TOKEN": "t", "MKT_LINKEDIN_CLIENT_ID": "c", "MKT_LINKEDIN_CLIENT_SECRET": "s"}
        self.assertEqual(linkedin.token_info(env).expires_at, PAST)
        self.assertFalse(linkedin.token_info({"MKT_LINKEDIN_TOKEN": "t"}).expires_at)


class XTest(Base):
    ENV = {"MKT_X_ACCESS_TOKEN": "tok-x", "MKT_X_TOKEN_EXPIRES_AT": FUTURE}

    def test_weighted_length(self):
        for text, n in (("안녕", 4), ("abc", 3), ("👨‍👩‍👧‍👦", 2), ("🙋🏽", 2), ("1️⃣", 2), ("🇰🇷", 2), ("Hello, world! 👋", 16),
                        ("cafe\u0301", 4), ("https://example.com/" + "a" * 90, 23), ("가 https://a.com/b 나", 29)):
            self.assertEqual(x.weighted_length(text), n, text)

    def test_link_only_when_asked(self):
        p = post(link="https://a.com/?u=1", tags=["메모 앱", "#todo"])
        self.assertEqual(x.render_text(p), "안녕\n\n#메모앱 #todo")
        self.assertEqual(x.render_text({**p, "options": {"include_link": True}}), "안녕\n\n#메모앱 #todo\n\nhttps://a.com/?u=1")

    def test_validate(self):
        self.assertEqual(validate_post(x.CHANNEL, post(text="가" * 140)), [])
        self.assertIn("282", validate_post(x.CHANNEL, post(text="가" * 141))[0])
        self.assertIn("$0.20", validate_post(x.CHANNEL, post(text="https://a.com"))[0])
        self.assertEqual(validate_post(x.CHANNEL, post(text="https://a.com", options={"include_link": True})), [])
        long = "https://a.com/" + "b" * 300   # 실제 길이는 280 을 넘지만 23 으로 센다
        self.assertEqual(validate_post(x.CHANNEL, post(text=long, options={"include_link": True})), [])
        self.assertEqual(validate_post(x.CHANNEL, post("image", media=[self.image()])), [])
        fake = self.dir / "fake.png"
        fake.write_bytes(b"not an image")
        self.assertIn("형식", validate_post(x.CHANNEL, post("image", media=[str(fake)]))[0])
        self.assertIn("URL", validate_post(x.CHANNEL, post("image", media=["https://a.com/b.png"]))[0])
        gif = self.image("a.gif", fmt="GIF")
        self.assertIn("GIF", validate_post(x.CHANNEL, post("carousel", media=[gif, self.image()]))[0])
        self.assertIn("1300.0초", validate_post(x.CHANNEL, post("video", media=[self.video(seconds=1300.0)]))[0])

    def test_text_publish(self):
        self.replies = [reply(201, {"data": {"id": "99", "text": "x"}})]
        r = x.publish(self.ENV, post(ai_generated=True))
        self.assertEqual((r.media_id, r.permalink), ("99", "https://x.com/i/web/status/99"))
        self.assertEqual((self.calls[0].full_url, self.calls[0].method), ("https://api.x.com/2/tweets", "POST"))
        self.assertEqual(self.sent(0), {"text": "안녕", "made_with_ai": True})
        self.assertEqual(self.head(0, "Authorization"), "Bearer tok-x")
        self.assertEqual(self.head(0, "Idempotency-Key"), "20270101-app-x-abc123")

    def test_video_chunks_and_processing(self):
        path = self.video(25)
        self.replies = [reply(body={"data": {"id": "7"}}), reply(), reply(503), reply(), reply(),
                        reply(body={"data": {"id": "7", "processing_info": {"state": "pending", "check_after_secs": 2}}}),
                        reply(body={"data": {"processing_info": {"state": "succeeded"}}}), reply(201, {"data": {"id": "1"}})]
        waits = []
        with mock.patch.object(x, "CHUNK", 10):
            x.publish(self.ENV, post("video", media=[path]), sleep=waits.append)
        self.assertEqual(self.sent(0), {"media_type": "video/mp4", "total_bytes": 25, "media_category": "tweet_video"})
        self.assertEqual([c.full_url.rpartition("/2/")[2] for c in self.calls[1:6]],
                         ["media/upload/7/append"] * 4 + ["media/upload/7/finalize"])
        self.assertIn(b'name="segment_index"\r\n\r\n2\r\n', self.calls[4].data)
        self.assertIn(Path(path).read_bytes()[20:], self.calls[4].data)
        self.assertIn("command=STATUS&media_id=7", self.calls[6].full_url)
        self.assertEqual(self.sent(7)["media"], {"media_ids": ["7"]})
        self.assertIn(2.0, waits)

    def test_carousel_keeps_order_and_category(self):
        self.replies = [r for i in ("1", "2") for r in (reply(body={"data": {"id": i}}), reply(), reply(body={"data": {"id": i}}))]
        self.replies.append(reply(201, {"data": {"id": "5"}}))
        x.publish(self.ENV, post("carousel", media=[self.image("a.png"), self.image("b.jpg", fmt="JPEG")]), sleep=no_sleep)
        self.assertEqual([self.sent(i)["media_type"] for i in (0, 3)], ["image/png", "image/jpeg"])
        self.assertEqual(self.sent(6)["media"]["media_ids"], ["1", "2"])

    def test_failures(self):
        self.replies = [reply(403, {"detail": "no tok-x"})]
        with self.assertRaises(ChannelError) as c:
            x.publish(self.ENV, post())
        self.assertNotIsInstance(c.exception, AmbiguousPublish)
        self.assertNotIn("tok-x", str(c.exception))
        for bad in (reply(503), OSError("x"), reply(201, {"data": {}})):
            self.replies = [bad]
            with self.assertRaises(AmbiguousPublish):
                x.publish(self.ENV, post())
        self.replies = [reply(body={"data": {"id": "7"}}), reply(),
                        reply(body={"data": {"processing_info": {"state": "failed"}}})]
        with self.assertRaises(ChannelError) as c:
            x.publish(self.ENV, post("video", media=[self.video(5)]), sleep=no_sleep)
        self.assertNotIsInstance(c.exception, AmbiguousPublish)

    def test_lookup_list_metrics_delete(self):
        m = {"impression_count": 10, "like_count": 2, "reply_count": 1, "repost_count": 3, "quote_count": 1}
        self.replies = [reply(body={"data": {"id": "9", "public_metrics": m}}), reply(body={"data": {"id": "1"}}),
                        reply(body={"data": [{"id": "9"}]}), reply(body={"data": {"deleted": True}}),
                        reply(body={"data": {"deleted": False}}), reply(body={"errors": [{}]})]
        self.assertEqual(x.metrics(self.ENV, "9"), {"views": 10, "likes": 2, "comments": 1, "shares": 4})
        self.assertEqual(x.list_posts(self.ENV, 3), [{"id": "9"}])
        self.assertIn("/2/users/1/tweets?max_results=5", self.calls[2].full_url)
        x.delete(self.ENV, "9")
        self.assertEqual((self.calls[3].method, self.calls[3].full_url), ("DELETE", "https://api.x.com/2/tweets/9"))
        with self.assertRaises(ChannelError):
            x.delete(self.ENV, "9")
        with self.assertRaisesRegex(ChannelError, "삭제됨"):
            x.get_post(self.ENV, "9")


class YouTubeTest(Base):
    ENV = {"MKT_YT_CLIENT_ID": "c", "MKT_YT_CLIENT_SECRET": "s", "MKT_YT_REFRESH_TOKEN": "r"}
    TOKEN = reply(body={"access_token": "tok-y", "expires_in": 3600})
    SESSION = "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=u"

    def item(self, size=100, **kw):
        return post("video", **{"title": "제목", "media": [self.video(size)], **kw})

    def test_validate(self):
        ok = lambda **kw: validate_post(youtube.CHANNEL, self.item(**kw))  # noqa: E731
        self.assertEqual(ok(), [])
        self.assertIn("제목(title)", ok(title="")[0])
        self.assertIn("101자", ok(title="가" * 101)[0])
        self.assertIn("바이트", ok(text="가" * 1667)[0])
        self.assertIn("< >", ok(title="a<b")[0])
        self.assertEqual(ok(tags=["a" * 99] * 5), [])           # 495 + 구분자 4
        self.assertIn("501자", ok(tags=["a" * 99] * 4 + ["b " + "a" * 97])[0])
        self.assertIn("privacy", ok(options={"privacy": "secret"})[0])

    def test_publish(self):
        self.replies = [self.TOKEN, reply(location=self.SESSION), reply(201, {"id": "VID", "status": {"privacyStatus": "public"}})]
        p = self.item(link="https://a.com", tags=["#메모"], ai_generated=True)
        r = youtube.publish(self.ENV, p, sleep=no_sleep)
        self.assertEqual((r.media_id, r.permalink, r.extra["privacy"]), ("VID", "https://www.youtube.com/watch?v=VID", "public"))
        self.assertEqual(self.form(0), {"grant_type": "refresh_token", "refresh_token": "r", "client_id": "c", "client_secret": "s"})
        self.assertIn("uploadType=resumable&part=snippet%2Cstatus&notifySubscribers=true", self.calls[1].full_url)
        self.assertEqual(self.sent(1), {
            "snippet": {"title": "제목", "description": "안녕\n\nhttps://a.com", "tags": ["메모"]},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}})
        self.assertEqual(self.head(1, "X-Upload-Content-Length"), "100")
        self.assertEqual(self.calls[2].full_url, self.SESSION)
        self.assertEqual(self.head(2, "Content-Range"), "bytes 0-99/100")
        self.assertFalse(self.env_path.exists())

    def test_resume_after_lost_response(self):
        self.replies = [self.TOKEN, reply(location=self.SESSION), reply(308, range="bytes=0-39"), OSError("끊김"),
                        reply(308, range="bytes=0-49"), reply(308, range="bytes=0-89"), reply(503), reply(201, {"id": "V"})]
        with mock.patch.object(youtube, "CHUNK", 40):
            self.assertEqual(youtube.publish(self.ENV, self.item(), sleep=no_sleep).media_id, "V")
        self.assertEqual([self.head(i, "Content-Range") for i in range(2, 8)],
                         ["bytes 0-39/100", "bytes 40-79/100", "bytes */100", "bytes 50-89/100", "bytes 90-99/100", "bytes */100"])

    def test_ambiguous_only_when_last_chunk_state_unknown(self):
        self.replies = [self.TOKEN, reply(location=self.SESSION), reply(503)] + [reply(500)] * 4
        with self.assertRaises(AmbiguousPublish):
            youtube.publish(self.ENV, self.item(), sleep=no_sleep)
        self.replies = [self.TOKEN, reply(location=self.SESSION), reply(400, {"error": "x"})]
        with self.assertRaises(ChannelError) as c:
            youtube.publish(self.ENV, self.item(), sleep=no_sleep)
        self.assertNotIsInstance(c.exception, AmbiguousPublish)

    def test_all_bytes_received_but_never_finished(self):
        self.replies = [self.TOKEN, reply(location=self.SESSION)] + [reply(308, range="bytes=0-99")] * 10
        with self.assertRaises(AmbiguousPublish):
            youtube.publish(self.ENV, self.item(), sleep=no_sleep)

    def test_rejects_foreign_session_url(self):
        self.replies = [self.TOKEN, reply(location="https://evilgoogleapis.com/x")]
        with self.assertRaisesRegex(ChannelError, "업로드 주소"):
            youtube.publish(self.ENV, self.item(), sleep=no_sleep)
        self.assertEqual(len(self.calls), 2)

    def test_check_metrics_delete(self):
        self.replies = [self.TOKEN, reply(body={"items": []}), self.TOKEN, reply(body={"items": [{"statistics": {"viewCount": "5"}}]}),
                        self.TOKEN, reply(204)]
        with self.assertRaisesRegex(ChannelError, "채널이 없음"):
            youtube.check(self.ENV)
        self.assertEqual(youtube.metrics(self.ENV, "V"), {"views": 5.0})
        youtube.delete(self.ENV, "V")
        self.assertEqual((self.calls[5].method, self.calls[5].full_url), ("DELETE", "https://www.googleapis.com/youtube/v3/videos?id=V"))


class LinkedInTest(Base):
    ENV = {"MKT_LINKEDIN_TOKEN": "tok-l", "MKT_LINKEDIN_AUTHOR_URN": "urn:li:person:me"}

    def done(self):
        return reply(201, x_restli_id="urn:li:share:1")

    def test_commentary_escape(self):
        self.assertEqual(linkedin.commentary("a_b (c) #메모_앱 x#y"), r"a\_b \(c\) {hashtag|\#|메모\_앱} x\#y")
        self.assertEqual(linkedin.commentary("\\|{}@[]<>*~"), r"\\\|\{\}\@\[\]\<\>\*\~")

    def test_text(self):
        self.replies = [self.done()]
        r = linkedin.publish(self.ENV, post(link="https://a.com/?utm_source=linkedin"))
        self.assertEqual(r.permalink, "https://www.linkedin.com/feed/update/urn:li:share:1/")
        self.assertEqual(self.calls[0].full_url, "https://api.linkedin.com/rest/posts")
        self.assertEqual((self.head(0, "Linkedin-Version"), self.head(0, "X-Restli-Protocol-Version")), ("202611", "2.0.0"))
        b = self.sent(0)
        self.assertEqual(b["commentary"], "안녕\n\nhttps://a.com/?utm\\_source=linkedin")
        self.assertEqual((b["author"], b["lifecycleState"], "content" in b), ("urn:li:person:me", "PUBLISHED", False))

    def init_image(self, i):
        return reply(body={"value": {"uploadUrl": f"https://www.linkedin.com/dms-uploads/{i}", "image": f"urn:li:image:{i}"}})

    def test_images(self):
        self.replies = [self.init_image(1), reply(201), self.init_image(2), reply(201), self.done()]
        linkedin.publish(self.ENV, post("carousel", media=[self.image(), self.image("b.png")], options={"alt_texts": ["첫"]}), sleep=no_sleep)
        self.assertEqual(self.sent(0), {"initializeUploadRequest": {"owner": "urn:li:person:me"}})
        self.assertEqual((self.calls[1].method, self.head(1, "Authorization")), ("PUT", "Bearer tok-l"))
        self.assertEqual(self.sent(4)["content"], {"multiImage": {"images": [
            {"id": "urn:li:image:1", "altText": "첫"}, {"id": "urn:li:image:2"}]}})

    def test_article(self):
        self.assertEqual(len(validate_post(linkedin.CHANNEL, post("article"))), 2)
        self.replies = [self.done()]
        linkedin.publish(self.ENV, post("article", title="제목", link="https://a.com"))
        self.assertEqual(self.sent(0)["content"], {"article": {"source": "https://a.com", "title": "제목"}})
        self.assertEqual(self.sent(0)["commentary"], "안녕")

    def video_replies(self, *status):
        ins = [{"uploadUrl": f"https://www.linkedin.com/u/{a}", "firstByte": a, "lastByte": b} for a, b in ((0, 59), (60, 99))]
        return [reply(body={"value": {"video": "urn:li:video:1", "uploadToken": "", "uploadInstructions": ins}}),
                reply(etag='"/e1"'), reply(etag="/e2"), reply(), *status]

    def test_video(self):
        for status in ([reply(body={"status": "PROCESSING"}), reply(body={"status": "AVAILABLE"})], [reply(403)]):
            self.calls.clear()
            self.replies = self.video_replies(*status) + [self.done()]
            linkedin.publish(self.ENV, post("video", media=[self.video()], title="영상"), sleep=no_sleep)
            self.assertEqual(self.sent(0)["initializeUploadRequest"]["fileSizeBytes"], 100)
            self.assertEqual([len(self.calls[i].data) for i in (1, 2)], [60, 40])
            self.assertIsNone(self.head(1, "Authorization"))
            self.assertEqual(self.sent(3)["finalizeUploadRequest"]["uploadedPartIds"], ["/e1", "/e2"])
            self.assertTrue(self.calls[4].full_url.endswith("/rest/videos/urn%3Ali%3Avideo%3A1"))
            self.assertEqual(self.sent(-1)["content"], {"media": {"id": "urn:li:video:1", "title": "영상"}})
        self.replies = self.video_replies(reply(body={"status": "PROCESSING_FAILED"}))
        with self.assertRaisesRegex(ChannelError, "처리 실패"):
            linkedin.publish(self.ENV, post("video", media=[self.video()]), sleep=no_sleep)

    def test_author_from_token_and_errors(self):
        self.replies = [reply(body={"sub": "abc"}), self.done()]
        linkedin.publish({"MKT_LINKEDIN_TOKEN": "tok-l"}, post())
        self.assertEqual(self.sent(1)["author"], "urn:li:person:abc")
        for bad in (reply(201), reply(500)):
            self.replies = [bad]
            with self.assertRaises(AmbiguousPublish):
                linkedin.publish(self.ENV, post())
        self.assertIn("3003자", validate_post(linkedin.CHANNEL, post(text="가" * 2998, tags=["태그"]))[0])

    def test_delete(self):
        self.replies = [reply(204)]
        linkedin.delete(self.ENV, "urn:li:share:1")
        self.assertEqual(self.calls[0].full_url, "https://api.linkedin.com/rest/posts/urn%3Ali%3Ashare%3A1")
        self.assertEqual((self.calls[0].method, self.head(0, "X-RestLi-Method")), ("DELETE", "DELETE"))


class PinterestTest(Base):
    ENV = {"MKT_PIN_ACCESS_TOKEN": "tok-p", "MKT_PIN_TOKEN_EXPIRES_AT": FUTURE, "MKT_PIN_BOARD_ID": "77"}

    def test_image(self):
        self.replies = [reply(201, {"id": "5"})]
        r = pinterest.publish(self.ENV, post("image", title="T", link="https://a.com", media=[self.image()], ai_generated=True))
        self.assertEqual(r.permalink, "https://www.pinterest.com/pin/5/")
        self.assertEqual(self.calls[0].full_url, "https://api.pinterest.com/v5/pins")
        b = self.sent(0)
        self.assertEqual({k: b[k] for k in ("board_id", "title", "description", "link")},
                         {"board_id": "77", "title": "T", "description": "안녕", "link": "https://a.com"})
        self.assertEqual(b["ai_disclosures"], {"values": ["AI_MODIFIED"]})
        self.assertEqual((b["media_source"]["source_type"], b["media_source"]["content_type"]), ("image_base64", "image/png"))

    def test_sources(self):
        self.assertEqual(pinterest.image_source(["https://a/1.png"]), {"source_type": "image_url", "url": "https://a/1.png"})
        multi = pinterest.image_source([self.image(), self.image("b.jpg", fmt="JPEG")])
        self.assertEqual((multi["source_type"], [i["content_type"] for i in multi["items"]]),
                         ("multiple_image_base64", ["image/png", "image/jpeg"]))

    def test_video_in_sandbox(self):
        params = {"key": "k", "policy": "p" * 30, "Content-Type": "multipart/form-data"}
        self.replies = [reply(201, {"media_id": "3", "upload_url": "https://pinterest-media-upload.s3-accelerate.amazonaws.com/",
                                    "upload_parameters": params}), reply(204), reply(body={"status": "processing"}),
                        reply(body={"status": "succeeded"}), reply(201, {"id": "6"})]
        r = pinterest.publish({**self.ENV, "MKT_PIN_MODE": "sandbox"}, post("video", media=[self.video()]), sleep=no_sleep)
        self.assertEqual(r.extra, {"sandbox": True})
        self.assertEqual(self.calls[0].full_url, "https://api-sandbox.pinterest.com/v5/media")
        self.assertIsNone(self.head(1, "Authorization"))
        self.assertLess(self.calls[1].data.index(b'name="policy"'), self.calls[1].data.index(b'name="file"'))
        self.assertEqual(self.sent(4)["media_source"], {"source_type": "video_id", "media_id": "3", "cover_image_key_frame_time": 0})

    def test_validate(self):
        v = lambda **kw: validate_post(pinterest.CHANNEL, post("image", **{"media": [self.image()], **kw}))  # noqa: E731
        self.assertEqual(v(), [])
        self.assertIn("101자", v(title="a" * 101)[0])
        self.assertIn("804자", v(text="a" * 799, tags=["ab"])[0])
        self.assertIn("형식", v(media=[self.image("a.webp", fmt="WEBP")])[0])

    def test_metrics_and_ambiguous(self):
        self.replies = [reply(body={"all": {"summary_metrics": {"IMPRESSION": 9, "SAVE": 1}, "lifetime_metrics": {"TOTAL_COMMENTS": 2}}}),
                        reply(502)]
        now = lambda: datetime(2027, 1, 1, tzinfo=timezone.utc)  # noqa: E731
        self.assertEqual(pinterest.metrics(self.ENV, "5", now), {"views": 9.0, "shares": 1.0, "comments": 2.0})
        self.assertIn("start_date=2026-10-04&end_date=2027-01-01", self.calls[0].full_url)
        with self.assertRaises(AmbiguousPublish):
            pinterest.publish(self.ENV, post("image", media=[self.image()]))


class LoginTest(Base):
    def setUp(self):
        super().setUp()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.logs, self.auth, self.hits = [], {}, []

    def browser(self, *queries):
        """인증 URL 을 받아 콜백을 차례로 호출하는 가짜 브라우저."""
        def go(url):
            self.auth.update(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))

            def run():
                for q in queries:
                    full = urllib.parse.urlencode({k: self.auth["state"] if v is STATE else v for k, v in q.items()})
                    try:
                        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/callback?{full}", timeout=5) as r:
                            self.hits.append(r.status)
                    except urllib.error.HTTPError as e:
                        self.hits.append(e.code)
                        e.close()
            self.thread = threading.Thread(target=run)
            self.thread.start()
            self.addCleanup(self.thread.join)
        return go

    def login(self, p, env, *queries, timeout=10):
        return oauth.login(p, env, port=self.port, timeout=timeout, open_url=self.browser(*queries), log=self.logs.append)

    def test_x_login_pkce_state_and_no_leak(self):
        self.replies = [reply(body={"access_token": "SECRET-A", "refresh_token": "SECRET-R", "expires_in": 7200})]
        out = self.login(x.LOGIN, {"MKT_X_CLIENT_ID": "cid"}, {"state": "wrong", "code": "evil"}, {"state": STATE, "code": "good"})
        self.thread.join()
        self.assertEqual(self.hits, [404, 200])
        f = self.form(0)
        self.assertEqual((f["code"], f["redirect_uri"]), ("good", f"http://127.0.0.1:{self.port}/callback"))
        self.assertEqual(self.auth["code_challenge"], _oauth.challenge(f["code_verifier"]))
        self.assertEqual((self.auth["code_challenge_method"], self.auth["redirect_uri"]), ("S256", f["redirect_uri"]))
        self.assertIn("offline.access", self.auth["scope"])
        self.assertEqual(self.saved()["MKT_X_REFRESH_TOKEN"], "SECRET-R")
        self.assertNotIn("SECRET", json.dumps(out) + "".join(self.logs))
        self.assertIn("https://x.com/i/oauth2/authorize?", self.logs[0])

    def test_login_beats_stale_process_env(self):
        os.environ["MKT_X_REFRESH_TOKEN"] = "OLD"
        self.replies = [reply(body={"access_token": "A", "refresh_token": "NEW", "expires_in": 7200})]
        self.login(x.LOGIN, {"MKT_X_CLIENT_ID": "cid"}, {"state": STATE, "code": "c"})
        self.assertEqual(_oauth.latest(x.LOGIN, {"MKT_X_REFRESH_TOKEN": "OLD"})["MKT_X_REFRESH_TOKEN"], "NEW")

    def test_linkedin_login_saves_author(self):
        self.replies = [reply(body={"access_token": "T", "expires_in": 5184000}), reply(body={"sub": "me1"})]
        os.environ["MKT_LINKEDIN_TOKEN"] = "older"
        out = self.login(linkedin.LOGIN, {"MKT_LINKEDIN_CLIENT_ID": "c", "MKT_LINKEDIN_CLIENT_SECRET": "s"}, {"state": STATE, "code": "c"})
        self.assertEqual(self.saved()["MKT_LINKEDIN_AUTHOR_URN"], "urn:li:person:me1")
        self.assertEqual(self.auth["redirect_uri"], f"http://localhost:{self.port}/callback")
        self.assertNotIn("code_challenge", self.auth)
        self.assertEqual(self.head(1, "Authorization"), "Bearer T")
        self.assertIn("MKT_LINKEDIN_TOKEN", out["warning"])

    def test_pinterest_login_lists_boards(self):
        self.replies = [reply(body={"access_token": "A", "refresh_token": "R", "expires_in": 10, "refresh_token_expires_in": 20}),
                        reply(body={"items": [], "bookmark": "b"}), reply(body={"items": [{"id": "1", "name": "앱"}]})]
        out = self.login(pinterest.LOGIN, {"MKT_PIN_APP_ID": "c", "MKT_PIN_APP_SECRET": "s"}, {"state": STATE, "code": "c"})
        self.assertEqual(out["boards"], [{"id": "1", "name": "앱"}])
        self.assertTrue(self.head(0, "Authorization").startswith("Basic "))
        self.assertIn("MKT_PIN_REFRESH_EXPIRES_AT", self.saved())

    def test_denied_timeout_missing_and_no_refresh(self):
        env = {"MKT_X_CLIENT_ID": "cid"}
        with self.assertRaisesRegex(ChannelError, "access_denied"):
            self.login(x.LOGIN, env, {"state": STATE, "error": "access_denied"})
        with self.assertRaisesRegex(ChannelError, "시간 초과"):
            self.login(x.LOGIN, env, timeout=0.05)
        with self.assertRaisesRegex(ValueError, "MKT_X_CLIENT_ID"):
            self.login(x.LOGIN, {})
        self.replies = [reply(body={"access_token": "A"})]
        with self.assertRaisesRegex(ChannelError, "refresh token"):
            self.login(x.LOGIN, env, {"state": STATE, "code": "c"})
        self.assertFalse(self.env_path.exists())

    def test_binds_loopback_only(self):
        with oauth.CallbackServer(self.port, "s") as s:
            self.assertEqual(s.server_address[0], "127.0.0.1")

    def test_google_url_requests_offline(self):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(
            _oauth.authorize_url(youtube.LOGIN, "c", "r", "s", "v")).query))
        self.assertEqual((q["access_type"], q["prompt"]), ("offline", "consent"))


STATE = object()


class Registry(Base):
    def test_setup_steps_contain_exact_redirect(self):
        for m in (youtube, x, linkedin, pinterest):
            self.assertIn(_oauth.redirect_uri(m.LOGIN), " ".join(m.CHANNEL.setup_steps), m.CHANNEL.id)

    def test_engine_end_to_end(self):
        self.replies = [reply(201, {"data": {"id": "1"}})]
        p = store.create(app="a", channel="x", type="text", text="안녕", link="https://a.com")
        engine.submit(p["id"])
        engine.approve(p["id"], "me", store.content_key(p))
        env = {**XTest.ENV, "MKT_X_CLIENT_ID": "c", "MKT_X_REFRESH_TOKEN": "R"}
        self.assertEqual(engine.publish(p["id"], env)["status"], "published")
        self.assertEqual(self.sent(0), {"text": "안녕"})

    def test_real_video_probe(self):
        import imageio_ffmpeg
        path = str(self.dir / "real.mp4")
        w = imageio_ffmpeg.write_frames(path, (32, 32), fps=10)
        w.send(None)
        [w.send(bytes(32 * 32 * 3)) for _ in range(20)]
        w.close()
        self.assertAlmostEqual(_oauth_media.video_seconds(path), 2.0, delta=0.3)
        bad = self.dir / "bad.mp4"
        bad.write_bytes(b"x" * 100)
        self.assertIsNone(_oauth_media.video_seconds(str(bad)))


if __name__ == "__main__":
    unittest.main()
