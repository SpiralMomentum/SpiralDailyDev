import json
import os
import subprocess
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from PIL import Image

from channels import _meta, facebook as fb, instagram as ig, threads as th
from common import hosting, http_api
from hub import rest
from hub.contract import AmbiguousPublish, ChannelError, missing_env, validate_post
from hub.env import channel_env

TOKEN = "TOKEN123"
IG = channel_env(ig.CHANNEL, {"MKT_IG_USER_ID": "77", "MKT_IG_TOKEN": TOKEN})
TH = channel_env(th.CHANNEL, {"MKT_THREADS_USER_ID": "88", "MKT_THREADS_TOKEN": TOKEN})
FB = channel_env(fb.CHANNEL, {"MKT_FB_PAGE_ID": "99", "MKT_FB_PAGE_TOKEN": TOKEN})
APP = {"MKT_META_APP_ID": "app", "MKT_META_APP_SECRET": "SECRET456"}
S3 = {"MKT_STORAGE_ENDPOINT": "https://s3.x", "MKT_STORAGE_BUCKET": "b", "MKT_STORAGE_ACCESS_KEY": "k",
      "MKT_STORAGE_SECRET_KEY": "s", "MKT_STORAGE_PUBLIC_BASE": "https://cdn.x"}


def post(type="text", text="본문", media=(), **kw):
    return {"id": "p1", "type": type, "text": text, "title": "", "media": list(media), "link": "", "tags": [], "options": {},
            "ai_generated": False, **kw}


class Base(unittest.TestCase):
    """send: 기존 http_api 호출 기록, sent: hub.rest 호출 기록. 둘 다 네트워크에 나가지 않는다."""

    def setUp(self):
        self.old, self.new, self.old_replies, self.new_replies = [], [], [], []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for target, kw in (
                (mock.patch.object(http_api, "send", side_effect=self.send), None),
                (mock.patch.object(rest, "transport", side_effect=self.transport), None),
                (mock.patch("time.sleep"), None),
                (mock.patch("urllib.request.urlopen", side_effect=AssertionError("네트워크 금지")), None),
                (mock.patch.dict(os.environ, {"MKT_STATE_DIR": tmp.name, "MKT_ENV_FILE": str(self.dir / "none")}), None)):
            target.start(); self.addCleanup(target.stop)
        self.host = mock.patch.object(hosting, "to_public_url", side_effect=lambda m, provider, env=None: (
            m if m.startswith("https") else f"https://cdn.x/{provider}/{Path(m).name}")).start()
        self.drop = mock.patch.object(hosting, "delete_public_url").start()
        self.addCleanup(mock.patch.stopall)

    def image(self, name="a.jpg", size=(1080, 1350), fmt="JPEG"):
        p = self.dir / name
        Image.new("RGB", size).save(p, fmt)
        return str(p)

    def video(self, name="v.mp4", size="540x960", seconds=3):
        import imageio_ffmpeg
        p = self.dir / name
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        f"color=c=red:s={size}:r=24:d={seconds}", "-pix_fmt", "yuv420p", str(p)], check=True)
        return str(p)

    def send(self, req, timeout=60):
        body = (req.data or b"").decode() or urllib.parse.urlsplit(req.full_url).query
        call = (req.get_method(), req.full_url.split("?")[0], dict(urllib.parse.parse_qsl(body)))
        self.old.append(call)
        for part, reply in self.old_replies:
            if part in call[1]:
                if isinstance(reply, Exception):
                    raise reply
                return reply(call) if callable(reply) else reply
        raise AssertionError(f"예상 밖 호출 {call[:2]}")

    def transport(self, req, timeout):
        self.new.append(req)
        for method, part, reply in self.new_replies:
            if method == req.get_method() and part in req.full_url:
                reply = reply.pop(0) if isinstance(reply, list) else reply
                if isinstance(reply, Exception):
                    raise reply
                status, body = reply if isinstance(reply, tuple) else (200, reply)
                return rest.Response(status, {}, body if isinstance(body, bytes) else json.dumps(body).encode())
        raise AssertionError(f"예상 밖 호출 {req.get_method()} {req.full_url}")

    def form(self, n=-1):
        return dict(urllib.parse.parse_qsl((self.new[n].data or b"").decode()))


def container_replies(status_key):
    ids = iter(range(1, 99))
    return [("_limit", {"data": [{"quota_usage": 1, "config": {"quota_total": 100}}]}),
            ("/media", lambda c: {"id": f"c{next(ids)}"}), ("/threads", lambda c: {"id": f"c{next(ids)}"}),
            ("/c", {status_key: "FINISHED"}), ("/m1", {"id": "m1", "permalink": "https://link/m1"})]


class Instagram(Base):
    def setUp(self):
        super().setUp()
        self.old_replies = container_replies("status_code")
        self.new_replies = [("POST", "/media_publish", {"id": "m1"})]

    def test_imports_top_level_package(self):
        self.assertEqual((ig.pub.__name__, th.pub.__name__), ("instagram.publisher", "threads.publisher"))

    def test_image(self):
        r = ig.publish(IG, post("image", "본문 #메모", [self.image()], tags=["메모", "생산성 앱"], ai_generated=True))
        self.assertEqual((r.media_id, r.permalink, r.extra["container_id"]), ("m1", "https://link/m1", "c1"))
        create = next(c for c in self.old if c[1].endswith("/77/media"))
        self.assertEqual(create[2], {"image_url": "https://cdn.x/uguu/a.jpg", "caption": "본문 #메모\n\n#생산성앱",
                                     "is_ai_generated": "true", "access_token": TOKEN})
        self.assertEqual(self.new[0].full_url, "https://graph.facebook.com/v24.0/77/media_publish")
        self.assertEqual(self.form(), {"creation_id": "c1", "access_token": TOKEN})
        self.drop.assert_not_called()

    def test_carousel_children_then_parent(self):
        ig.publish(IG, post("carousel", media=[self.image("a.jpg"), self.image("b.jpg")], ai_generated=True))
        made = [c[2] for c in self.old if c[1].endswith("/77/media")]
        self.assertEqual([m.get("is_ai_generated") for m in made], [None, None, "true"])
        self.assertEqual((made[2]["children"], made[0]["is_carousel_item"]), ("c1,c2", "true"))

    def test_reel(self):
        # cover 는 기존 publisher 가 직접 확인한다
        mock.patch.object(ig.pub, "to_public_url", side_effect=lambda m, provider: m).start()
        ig.publish(IG, post("video", media=["https://a.com/v.mp4"], options={"share_to_feed": False, "cover": "https://a.com/c.jpg"}))
        made = next(c[2] for c in self.old if c[1].endswith("/77/media"))
        self.assertEqual((made["media_type"], made["share_to_feed"], made["video_url"]), ("REELS", "false", "https://a.com/v.mp4"))

    def test_final_call_never_retried(self):
        for reply, kind in (((500, {}), AmbiguousPublish), (TimeoutError(), AmbiguousPublish), ((200, b"<html>"), AmbiguousPublish),
                            ((200, {}), AmbiguousPublish), ((400, {"error": {"code": 1, "message": "unknown"}}), AmbiguousPublish),
                            ((400, {"error": {"code": 9007, "message": f"not ready {TOKEN}"}}), ChannelError)):
            with self.subTest(reply=reply):
                self.new.clear()
                self.new_replies = [("POST", "/media_publish", reply)]
                with self.assertRaises(ChannelError) as c:
                    ig.publish(IG, post("image", media=[self.image()]))
                self.assertIs(type(c.exception), kind)
                self.assertNotIn(TOKEN, str(c.exception))
                self.assertEqual(len(self.new), 1)

    def test_permalink_failure_is_still_success(self):
        self.old_replies[-1] = ("/m1", http_api.ApiError(400, {"error": {"code": 100}}))
        self.assertEqual(ig.publish(IG, post("image", media=[self.image()])).permalink, None)

    def test_prepare_failures_are_not_ambiguous(self):
        cases = ({"status_code": "ERROR", "status": f"bad {TOKEN}"}, http_api.ApiError(503, {}), ValueError("x"))
        for reply in cases:
            self.old_replies[3] = ("/c", reply)
            with self.subTest(reply=reply), self.assertRaises(ChannelError) as c:
                ig.publish(IG, post("image", media=[self.image()]))
            self.assertNotIsInstance(c.exception, AmbiguousPublish)
            self.assertNotIn(TOKEN, str(c.exception))
        self.assertEqual(self.new, [])

    def test_quota(self):
        self.old_replies[0] = ("_limit", {"data": [{"quota_usage": 50, "config": {"quota_total": 50}}]})
        with self.assertRaisesRegex(ChannelError, "50/50"):
            ig.publish(IG, post("image", media=[self.image()]))
        self.host.assert_not_called()

    def test_storage_used_and_cleaned_unless_ambiguous(self):
        env, p = {**IG, **S3}, post("image", media=[self.image()])
        ig.publish(env, p)
        self.drop.assert_called_once_with("https://cdn.x/s3/a.jpg", env)
        self.drop.reset_mock(side_effect=True)
        self.drop.side_effect = RuntimeError("x")  # 정리 실패는 결과에 영향 없음
        self.assertEqual(ig.publish(env, p).media_id, "m1")
        self.drop.reset_mock(side_effect=True)
        self.new_replies = [("POST", "/media_publish", (400, {"error": {"code": 100}}))]
        with self.assertRaises(ChannelError):
            ig.publish(env, p)
        self.drop.assert_called_once()
        self.drop.reset_mock()
        self.new_replies = [("POST", "/media_publish", (502, b""))]
        with self.assertRaises(AmbiguousPublish):
            ig.publish(env, p)
        self.drop.assert_not_called()

    def test_validate(self):
        def errs(p):
            return validate_post(ig.CHANNEL, p)
        self.assertEqual(errs(post("image", media=[self.image()])), [])
        self.assertEqual(errs(post("carousel", media=[self.image()] * 20)), [])
        self.assertTrue(errs(post("carousel", media=[self.image()] * 21)))
        self.assertTrue(errs(post("image", media=[self.image("a.png", fmt="PNG")])))
        self.assertTrue(errs(post("image", media=[self.image("w.jpg", (1000, 100))])))
        self.assertTrue(errs(post("image", "가" * 2198, [self.image()], tags=["태그"])))
        self.assertEqual(errs(post("video", media=[self.video()])), [])
        self.assertRegex(errs(post("video", media=[self.video("s.mp4", seconds=1)]))[0], "길이")
        self.assertTrue(errs(post("video", media=["https://a/v.mp4"], options={"cover": "/etc/passwd"})))
        self.assertTrue(errs(post("text")))

    def test_token_info(self):
        self.assertIn("MKT_META_APP_ID", ig.token_info(IG).note)
        self.old_replies = [("/debug_token", {"data": {"is_valid": True, "expires_at": 1800000000}})]
        info = ig.token_info({**IG, **APP})
        self.assertEqual((info.expires_at, info.refreshable), ("2027-01-15T08:00:00+00:00", True))
        self.assertEqual(self.old[0][2], {"input_token": TOKEN, "access_token": "app|SECRET456"})
        self.old_replies = [("/debug_token", {"data": {"is_valid": True, "expires_at": 0}})]
        info = ig.token_info({**IG, **APP})
        self.assertEqual((info.expires_at, info.refreshable), (None, False))

    def test_refresh(self):
        with self.assertRaises(ChannelError):
            ig.refresh(IG)
        self.old_replies = [("/debug_token", {"data": {"is_valid": True, "expires_at": 0}})]
        self.assertEqual(ig.refresh({**IG, **APP}), {})
        self.old_replies = [("/debug_token", {"data": {"is_valid": True, "expires_at": 1800000000}}),
                            ("/oauth/access_token", {"access_token": "NEW"})]
        self.assertEqual(ig.refresh({**IG, **APP}), {"MKT_IG_TOKEN": "NEW"})
        self.assertEqual(self.old[-1][2], {"grant_type": "fb_exchange_token", "client_id": "app", "client_secret": "SECRET456",
                                           "fb_exchange_token": TOKEN, "set_token_expires_in_60_days": "true"})
        self.old_replies[1] = ("/oauth/access_token", http_api.ApiError(400, {"error": {"message": f"{TOKEN} SECRET456"}}))
        with self.assertRaises(ChannelError) as c:
            ig.refresh({**IG, **APP})
        self.assertNotRegex(str(c.exception), f"{TOKEN}|SECRET456")

    def test_metrics(self):
        self.old_replies = [("/m1/insights", {"data": [{"name": "views", "values": [{"value": 7}]},
                                                       {"name": "likes", "total_value": {"value": 2}}]})]
        self.assertEqual(ig.metrics(IG, "m1"), {"views": 7.0, "likes": 2.0})
        self.assertEqual(self.old[0][2]["metric"], "views,likes,comments,shares")
        self.old_replies = [("/m1/insights", http_api.ApiError(403, {"error": {"code": 10}}))]
        with self.assertRaisesRegex(ChannelError, "권한"):
            ig.metrics(IG, "m1")

    def test_delete(self):
        self.old_replies = [("/m1", {"success": True})]
        ig.delete(IG, "m1")
        self.assertEqual(self.old[0][0], "DELETE")
        self.old_replies = [("/m1", {})]
        with self.assertRaises(ChannelError):
            ig.delete(IG, "m1")


class Threads(Base):
    def setUp(self):
        super().setUp()
        self.old_replies = container_replies("status")
        self.new_replies = [("POST", "/threads_publish", {"id": "m1"})]

    def test_text(self):
        r = th.publish(TH, post(link="https://a.com", tags=["#메모앱", "둘째"], ai_generated=True))
        self.assertEqual((r.media_id, r.permalink), ("m1", "https://link/m1"))
        made = next(c[2] for c in self.old if c[1].endswith("/88/threads"))
        self.assertEqual(made, {"media_type": "TEXT", "text": "본문", "link_attachment": "https://a.com", "topic_tag": "메모앱",
                                "is_made_with_ai": "true", "access_token": TOKEN})
        self.assertEqual(self.new[0].full_url, "https://graph.threads.net/v1.0/88/threads_publish")
        self.assertEqual(self.form(), {"creation_id": "c1", "access_token": TOKEN})

    def test_image_puts_link_in_text(self):
        th.publish(TH, post("image", media=[self.image()], link="https://a.com"))
        made = next(c[2] for c in self.old if c[1].endswith("/88/threads"))
        self.assertEqual(made["text"], "본문\n\nhttps://a.com")
        self.assertNotIn("link_attachment", made)

    def test_final_not_retried(self):
        self.new_replies = [("POST", "/threads_publish", (500, b""))]
        with self.assertRaisesRegex(AmbiguousPublish, "컨테이너 c1"):
            th.publish(TH, post())
        self.assertEqual(len(self.new), 1)

    def test_validate(self):
        def errs(p):
            return validate_post(th.CHANNEL, p)
        self.assertEqual(errs(post(text="가" * 500)), [])
        self.assertTrue(errs(post(text="가" * 501)))
        self.assertEqual(errs(post(text="\U0001F600" * 125)), [])
        self.assertRegex(errs(post(text="\U0001F600" * 126))[0], "504자")
        self.assertTrue(errs(post("image", "가" * 495, [self.image()], link="https://a.com")))
        self.assertTrue(errs(post(text=" ".join(f"https://a.com/{i}" for i in range(5)), link="https://b.com")))
        self.assertTrue(errs(post(tags=["a.b"])))
        self.assertTrue(errs(post("video", media=[self.image()])))

    def test_token_and_refresh(self):
        self.old_replies = [("/debug_token", {"data": {"is_valid": True, "expires_at": 1800000000}}),
                            ("/refresh_access_token", {"access_token": "NEW", "expires_in": 5183944})]
        self.assertTrue(th.token_info(TH).refreshable)
        with mock.patch.object(th.pub, "refresh_token", side_effect=AssertionError):
            self.assertEqual(th.refresh(TH), {"MKT_THREADS_TOKEN": "NEW"})
        self.assertEqual(self.old[-1][1:], ("https://graph.threads.net/refresh_access_token",
                                            {"grant_type": "th_refresh_token", "access_token": TOKEN}))

    def test_metrics(self):
        rows = {"views": 9, "likes": 1, "replies": 2, "reposts": 3, "quotes": 4, "shares": 5}
        self.old_replies = [("/m1/insights", {"data": [{"name": k, "values": [{"value": v}]} for k, v in rows.items()]})]
        self.assertEqual(th.metrics(TH, "m1"), {"views": 9.0, "likes": 1.0, "comments": 2.0, "shares": 12.0})


class Facebook(Base):
    LINK = ("GET", "fields=permalink_url", {"permalink_url": "https://www.facebook.com/p"})
    DONE = ("GET", "fields=status", {"status": {"video_status": "ready", "publishing_phase": {"status": "complete"}}})

    def test_text(self):
        self.new_replies = [("POST", "/99/feed", {"id": "99_1"}), self.LINK]
        r = fb.publish(FB, post(link="https://a.com", tags=["메모"]))
        self.assertEqual((r.media_id, r.permalink), ("99_1", "https://www.facebook.com/p"))
        self.assertEqual(self.new[0].full_url, "https://graph.facebook.com/v27.0/99/feed")
        self.assertEqual(self.form(0), {"message": "본문\n\n#메모", "link": "https://a.com", "access_token": TOKEN})

    def test_permalink_failure(self):
        self.new_replies = [("POST", "/99/feed", {"id": "99_1"}), ("GET", "99_1", OSError())]
        self.assertIsNone(fb.publish(FB, post()).permalink)

    def test_image_upload(self):
        self.new_replies = [("POST", "/99/photos", {"id": "5", "post_id": "99_5"}), self.LINK]
        r = fb.publish(FB, post("image", media=[self.image()], link="https://a.com"))
        self.assertEqual((r.media_id, r.extra["photo_id"]), ("99_5", "5"))
        body = self.new[0].data
        self.assertIn(b'name="source"; filename="a.jpg"', body)
        self.assertIn('name="caption"\r\n\r\n본문\n\nhttps://a.com'.encode(), body)

    def test_carousel(self):
        self.new_replies = [("POST", "/99/photos", [{"id": "5"}, {"id": "6"}]), ("POST", "/99/feed", {"id": "99_7"}), self.LINK]
        fb.publish(FB, post("carousel", media=[self.image("a.jpg"), "https://a.com/b.jpg"]))
        self.assertIn(b'name="published"\r\n\r\nfalse', self.new[0].data)
        self.assertEqual(self.form(1)["url"], "https://a.com/b.jpg")
        self.assertEqual(self.form(2), {"message": "본문", "attached_media[0]": '{"media_fbid": "5"}',
                                        "attached_media[1]": '{"media_fbid": "6"}', "access_token": TOKEN})

    def test_carousel_upload_failure_not_ambiguous(self):
        self.new_replies = [("POST", "/99/photos", (500, b""))]
        with self.assertRaises(ChannelError) as c:
            fb.publish(FB, post("carousel", media=["https://a.com/a.jpg", "https://a.com/b.jpg"]))
        self.assertNotIsInstance(c.exception, AmbiguousPublish)

    def test_final_errors(self):
        for reply, kind in (((500, b""), AmbiguousPublish), ((400, {"error": {"code": 200, "message": TOKEN}}), ChannelError)):
            self.new.clear()
            self.new_replies = [("POST", "/99/feed", reply)]
            with self.assertRaises(ChannelError) as c:
                fb.publish(FB, post())
            self.assertIs(type(c.exception), kind)
            self.assertNotIn(TOKEN, str(c.exception))
            self.assertEqual(len(self.new), 1)

    def reel(self, finish={"success": True}, status=DONE, media=None, **kw):
        self.new.clear()
        self.new_replies = [("POST", "rupload", {"success": True}),
                            ("POST", "/99/video_reels", [{"video_id": "42", "upload_url": "https://evil.example/"}, finish]),
                            status, self.LINK]
        return fb.publish(FB, post("video", media=[media or self.video()], **kw))

    def test_reel(self):
        r = self.reel(ai_generated=True)
        self.assertEqual((r.media_id, r.extra), ("42", {"format": "reel"}))
        up = self.new[1]
        head = {k.lower(): v for k, v in up.header_items()}
        self.assertEqual(up.full_url, "https://rupload.facebook.com/video-upload/v27.0/42")
        self.assertEqual((head["authorization"], head["offset"], head["file_size"]), (f"OAuth {TOKEN}", "0", str(len(up.data))))
        self.assertEqual(self.form(2), {"video_id": "42", "upload_phase": "finish", "video_state": "PUBLISHED",
                                        "description": "본문", "is_ai_generated": "true", "access_token": TOKEN})

    def test_reel_from_url(self):
        self.reel(media="https://a.com/v.mp4", options={"format": "reel"})
        self.assertEqual({k.lower(): v for k, v in self.new[1].header_items()}["file_url"], "https://a.com/v.mp4")

    def test_reel_outcomes(self):
        failed = ("GET", "fields=status", {"status": {"video_status": "processing", "processing_phase": {
            "status": "not_started", "error": {"message": "Resolution too low"}}}})
        with self.assertRaisesRegex(ChannelError, "Resolution too low") as c:
            self.reel(status=failed)
        self.assertNotIsInstance(c.exception, AmbiguousPublish)
        busy = ("GET", "fields=status", {"status": {"video_status": "processing", "publishing_phase": {"status": "not_started"}}})
        self.assertTrue(self.reel(status=busy).extra["processing"])
        self.assertTrue(self.reel(status=("GET", "fields=status", (500, b""))).extra["processing"])
        with self.assertRaises(AmbiguousPublish):
            self.reel(finish=(503, b""))

    def test_landscape_goes_to_videos(self):
        self.new_replies = [("POST", "/99/videos", {"id": "43"}), self.DONE, self.LINK]
        r = fb.publish(FB, post("video", media=[self.video(size="640x360")], title="제목"))
        self.assertEqual((r.media_id, r.extra["format"]), ("43", "video"))
        self.assertEqual(self.new[0].full_url, "https://graph-video.facebook.com/v27.0/99/videos")
        self.assertIn(b'name="source"; filename="v.mp4"', self.new[0].data)

    def test_validate(self):
        def errs(p):
            return validate_post(fb.CHANNEL, p)
        self.assertEqual(errs(post()), [])
        self.assertEqual(errs(post("image", media=[self.image()])), [])
        big = self.dir / "big.jpg"
        big.write_bytes(Path(self.image()).read_bytes() + b"0" * fb.IMAGE_MAX_BYTES)
        self.assertRegex(errs(post("image", media=[str(big)]))[0], "4MB")
        self.assertTrue(errs(post("image", media=[self.image("a.jpg", fmt="BMP")])))
        self.assertTrue(errs(post("video", media=[self.image()])))
        self.assertTrue(errs(post("carousel", media=[self.image()] * 11)))
        wide = self.video(size="640x360")
        self.assertEqual(errs(post("video", media=[wide])), [])
        self.assertRegex(errs(post("video", media=[wide], options={"format": "reel"}))[0], "9:16")
        (self.dir / "bad.mp4").write_bytes(b"x")
        self.assertRegex(errs(post("video", media=[str(self.dir / "bad.mp4")]))[0], "읽을 수 없음")

    def test_metrics(self):
        def rows(**kw):
            return {"data": [{"name": k, "values": [{"value": v}]} for k, v in kw.items()]}
        self.new_replies = [("GET", "/99_1/insights", rows(post_media_view=9, post_clicks=3, post_reactions_like_total=2,
                                                           post_activity_by_action_type={"comment": 1, "share": 4, "like": 2}))]
        self.assertEqual(fb.metrics(FB, "99_1"), {"views": 9.0, "clicks": 3.0, "likes": 2.0, "comments": 1.0, "shares": 4.0})
        self.new_replies = [("GET", "/42/video_insights", [rows(fb_reels_total_plays=8, post_video_likes_by_reaction_type={"A": 1, "B": 2},
                                                                post_video_social_actions={"COMMENT": 5})])]
        self.assertEqual(fb.metrics(FB, "42"), {"views": 8.0, "likes": 3.0, "comments": 5.0})
        self.new_replies = [("GET", "/42/video_insights", [(400, b"{}"), rows(total_video_views=6)])]
        self.assertEqual(fb.metrics(FB, "42"), {"views": 6.0})
        self.new_replies = [("GET", "/99_1/insights", (403, {"error": {"message": TOKEN}}))]
        with self.assertRaisesRegex(ChannelError, "read_insights") as c:
            fb.metrics(FB, "99_1")
        self.assertNotIn(TOKEN, str(c.exception))

    def test_check_token_delete(self):
        self.new_replies = [("GET", "/99?", {"id": "99", "name": "n"}), ("DELETE", "/99_1", {"success": True})]
        self.assertEqual(fb.check(FB)["name"], "n")
        fb.delete(FB, "99_1")
        self.assertIn("만료일이 없음", fb.token_info(FB).note)
        self.old_replies = [("/debug_token", {"data": {"is_valid": False, "expires_at": 0}})]
        self.assertIn("유효하지 않은", fb.token_info({**FB, **APP}).note)


class Common(Base):
    def test_only_token_and_id_required(self):
        self.assertEqual(missing_env(ig.CHANNEL, channel_env(ig.CHANNEL, {})), ["MKT_IG_USER_ID", "MKT_IG_TOKEN"])
        self.assertEqual(missing_env(th.CHANNEL, channel_env(th.CHANNEL, {})), ["MKT_THREADS_USER_ID", "MKT_THREADS_TOKEN"])
        self.assertEqual(missing_env(fb.CHANNEL, channel_env(fb.CHANNEL, {})), ["MKT_FB_PAGE_ID", "MKT_FB_PAGE_TOKEN"])

    def test_partial_storage_falls_back(self):
        self.assertEqual(_meta.media_provider({**S3, "MKT_STORAGE_BUCKET": ""}, "uguu"), "uguu")
        self.assertEqual(_meta.media_provider(S3, "uguu"), "s3")


if __name__ == "__main__":
    unittest.main()
