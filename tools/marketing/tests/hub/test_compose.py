import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from hub import engine, store
from hub.__main__ import main
from hub.commands import compose as cli
from hub.compose import facts as facts_mod, media, run, text
from hub.compose.facts import AppFacts
from hub.compose.profiles import PROFILES, Profile
from hub.contract import Channel
from marketing_auto.llm import FixtureProvider, ProviderUnavailable
from template.fonts import FONT_FILES

FACTS = AppFacts({"id": "daily_memo", "name": "미, 메모"}, ("입력 칸은 제목과 내용 두 개다", "추가 버튼은 하나다",
                 "수정일과 생성일이 자동으로 기록된다"), ("Flutter로 만들었다",), frozenset({1, 2}))
P = Profile("a", "{name}{obj} 소개해요.", "", (10, 120), 2)
GOOD = "미, 메모를 소개해요. 입력 칸은 제목과 내용 두 개예요. 추가 버튼은 하나예요. 수정일과 생성일이 자동으로 기록돼요."


def reply(body=GOOD, title="", tags=("메모",)):
    return json.dumps({"title": title, "text": body, "tags": list(tags)}, ensure_ascii=False)


def fake(cid="fake", **kw):
    return Channel(**{"id": cid, "label": cid, "types": {"text": (0, 0)}, "text_max": 300, **kw})


class Text(unittest.TestCase):
    def errs(self, body, p=P, title="", tags=(), others=()):
        return " / ".join(text.lint(text.Copy(title, body, tuple(tags)), p, FACTS, 300, others))

    def test_polite(self):
        for a, b in (("칸은 두 개다", "칸은 두 개예요."), ("기록된다", "기록돼요."), ("남는다", "남아요."), ("모아 본다", "모아 봐요."),
                     ("만들었다", "만들었어요."), ("정렬이 빠르다", "'정렬이 빠르다'라고 정리할 수 있어요.")):
            self.assertEqual(text.polite(a), b)
        self.assertEqual(text.fill("{name}{obj} / {name}예요", "달력"), "달력을 / 달력이에요")

    def test_lint_passes_good(self):
        self.assertEqual(self.errs(GOOD), "")

    def test_lint_catches(self):
        for body, want in ((GOOD + " 최고예요.", "금지어"), (GOOD + " 30가지가 있어요.", "숫자 30"), (GOOD + " 동기화도 돼요.", "주장 '동기화'"),
                           (GOOD + " 바로 됩니다.", "해요체"), (GOOD + " 지금 기록해.", "해요체"), (GOOD + " 만든 사람입니다요.", "해요체"), (GOOD + " 버튼은 하나다요.", "해요체"),
                           (GOOD + " 자동으로 기록죠.", "해요체"), (GOOD + " 칸은 두 개요.", "해요체"), (GOOD + " #메모", "해시태그"),
                           (GOOD + " https://a.com 봐요.", "주소"), (GOOD + " 좋아요\U0001F600", "이모지"), (GOOD + " 簡単해요.", "한자"),
                           ("미메모를 소개해요. 칸은 두 개예요.", "앱 이름"), (GOOD * 5, "이하로"), ("미, 메모예요.", "이상으로"),
                           ("## 제목\n" + GOOD, "마크다운")):
            self.assertIn(want, self.errs(body), body)
        self.assertIn("비슷", self.errs(GOOD, others=[GOOD + " 네."]))
        self.assertIn("title 이 비어", self.errs(GOOD, Profile("a", "", "", (10, 120), 2, 20)))

    def test_tags(self):
        self.assertEqual(text.clean_tags(["#메모", "무료", "최고앱", "a b", "메모"], P, FACTS), ("미메모", "메모"))
        self.assertEqual(text.clean_tags(["Flutter", "한글", "show-dev"], PROFILES["devto"], FACTS), ("flutter", "mobile", "showdev"))
        self.assertEqual(text.clean_tags(["메모"], PROFILES["discord"], FACTS), ())

    def test_retry_feeds_reasons(self):
        seen = []

        class Spy(FixtureProvider):
            def generate(self, messages, schema):
                seen.append(messages[-1]["content"])
                return super().generate(messages, schema)
        fb = text.template_copy(P, FACTS, 0, 3)
        g = text.generate(Spy(["말이 아님", reply(GOOD + " 최고예요."), reply()]), "L", P, FACTS, 300, fallback=fb)
        self.assertEqual((g.source, g.attempts, g.copy.text), ("llm", 3, GOOD))
        self.assertIn("JSON 형식 오류", seen[1])
        self.assertIn("금지어 '최고'", seen[2])
        self.assertIn("첫 문장: 미, 메모를 소개해요.", seen[0])
        self.assertNotIn("이전 답", seen[0])

    def test_falls_back_after_three(self):
        p = FixtureProvider([reply("최고")] * 3)
        fb = text.template_copy(P, FACTS, 0, 3)
        g = text.generate(p, "L", P, FACTS, 300, fallback=fb)
        self.assertEqual((g.source, g.copy, p._i), ("template", fb, 3))
        self.assertIn("검사 실패", g.reason)

    def test_templates_differ_and_pass_own_lint(self):
        for app in ("daily_memo", "luck_insight", "world_of_beast"):
            facts, used = facts_mod.load(app), []
            for turn, (cid, p) in enumerate(PROFILES.items()):
                c = text.best_template(p, facts, turn, used, lambda c: [])
                errs = [e for e in text.lint(c, p, facts, 10 ** 6) if "이상으로 쓴다" not in e]
                self.assertEqual(errs, [], f"{app} {cid}: {c}")
                self.assertNotIn(c.text, used)
                used.append(c.text)


class Images(unittest.TestCase):
    def test_pads_without_cropping(self):
        img = Image.new("RGB", (100, 100), "#102030")
        img.paste("white", (10, 50, 90, 100))            # 아래 끝에 걸친 카드
        out = media.fit_canvas(img, (100, 150))
        self.assertEqual(out.size, (100, 150))
        self.assertEqual(out.crop((0, 50, 100, 150)).tobytes(), img.tobytes())
        self.assertEqual(out.getpixel((50, 0)), (16, 32, 48))

    def test_wide_and_alpha(self):
        out = media.fit_canvas(Image.new("RGBA", (50, 100), (0, 0, 0, 0)), (160, 90))
        self.assertEqual((out.size, out.mode, out.getpixel((0, 45))), ((160, 90), "RGB", (255, 255, 255)))

    def test_specs_and_types(self):
        self.assertEqual(media.image_spec(fake("x", default_aspect="16x9")), ((1600, 900), 5 * 1024 ** 2))
        self.assertEqual(media.image_spec(fake("bluesky"))[1], 1_000_000)
        self.assertEqual(media.pick_type(fake(types={"text": (0, 0), "article": (0, 1), "carousel": (2, 10)})), "carousel")
        self.assertEqual(media.pick_type(fake(types={"image": (1, 1), "video": (1, 1)}, default_aspect="9x16")), "video")
        self.assertEqual(media.wanted_images(fake(types={"article": (0, 1)}), "article"), 0)

    def test_old_plain_speech_images_skipped(self):
        self.assertFalse(media.voice_clean([{"headline": "제목과 내용만 입력해", "body": ""}]))
        self.assertFalse(media.voice_clean([{"headline": "두 개", "body": "입력 칸은 두 개다"}]))
        self.assertTrue(media.voice_clean([{"headline": "날짜는 [[자동으로]]\n남아요", "body": "수정일, 생성일"}]))

    @unittest.skipUnless(Path(FONT_FILES["system_sd_gothic"]).exists(), "macOS 전용 글꼴로 그린다")
    def test_renders_when_no_existing(self):
        from variations import load_app
        with tempfile.TemporaryDirectory() as d, mock.patch.object(media, "existing_images", return_value=()):
            m = media.select(fake(types={"image": (1, 1)}), load_app("daily_memo"), 0, Path(d))
            self.assertEqual((m.origin, Image.open(m.files[0]).size), ("rendered", (1080, 1350)))

    def test_video_gets_audio_and_size(self):
        with tempfile.TemporaryDirectory() as d:
            raw = Path(d) / "raw.mp4"
            media.encode((Image.new("RGB", (320, 320), "red") for _ in range(105)), (320, 320), raw)
            out, warns = media.finish_video(raw, Path(d) / "video.mp4")
            m = media.probe(out)
            self.assertEqual((m["w"], m["h"], m["vcodec"], m["acodec"], warns), (1080, 1920, "h264", "aac", ()))


class Run(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.shots = self.dir / "shots"
        self.shots.mkdir()
        for i in range(2):
            Image.new("RGB", (100, 100), "red").save(self.shots / f"{i}.png")
        self.chs = {c.id: c for c in (fake("a"), fake("b"), fake("pic", types={"carousel": (2, 4)}))}
        for p in (mock.patch.dict(os.environ, {"MKT_STATE_DIR": str(self.dir / "state")}),
                  mock.patch.object(run, "all_channels", return_value=self.chs),
                  mock.patch.object(engine, "get_channel", side_effect=self.chs.__getitem__)):
            p.start(); self.addCleanup(p.stop)

    def go(self, chs=None, **kw):
        return run.compose_app("daily_memo", chs or list(self.chs.values()), out=self.dir / "out", log=lambda s: None,
                               **{"media_dir": self.shots, **kw})

    def test_drafts_with_source_and_never_approved(self):
        r = self.go(provider_for=lambda c: FixtureProvider([reply()]) if c == "a" else None, link="https://a.com/x", campaign="c1",
                    schedule="2027-02-01T10:00:00+09:00")
        self.assertTrue(r["ok"])
        self.assertEqual([x["source"] for x in r["results"]], ["compose:llm:fixture:fixture", "compose:template", "compose:template"])
        posts = store.list_posts()
        self.assertEqual({p["status"] for p in posts}, {"draft"})
        self.assertEqual(len({p["text"] for p in posts}), 3)
        p = store.get(r["results"][0]["id"])
        self.assertEqual((p["text"], p["scheduled_at"], p["ai_generated"]), (GOOD, "2027-02-01T01:00:00+00:00", False))
        self.assertIn("utm_campaign=daily_memo_c1", p["link"])
        self.assertEqual(len(store.get(r["results"][2]["id"])["media"]), 2)

    def test_submit_goes_to_pending_only(self):
        self.go(submit=True)
        self.assertEqual({p["status"] for p in store.list_posts()}, {"pending"})
        self.assertTrue(all(p["approval"] is None for p in store.list_posts()))

    def test_dry_run_saves_nothing(self):
        r = self.go(dry_run=True)
        self.assertEqual((store.list_posts(), r["results"][0]["status"]), ([], "dry-run"))

    def test_one_failure_does_not_block(self):
        bad = fake("bad", validate=lambda p: 1 / 0)
        r = self.go([bad, self.chs["a"]])
        self.assertEqual((r["ok"], r["failed"], r["results"][1]["status"]), (False, ["bad"], "draft"))

    def test_same_text_rejected_for_second_channel(self):
        r = self.go([self.chs["a"], self.chs["b"]], provider_for=lambda c: FixtureProvider([reply()]))
        self.assertEqual([x["source"] for x in r["results"]], ["compose:llm:fixture:fixture", "compose:template"])
        self.assertIn("비슷", r["results"][1]["fallback_reason"])

    def test_unavailable_model_tried_once(self):
        calls = []

        class Down:
            name = model = "down"

            def generate(self, m, s):
                calls.append(1)
                raise ProviderUnavailable("ollama serve 실행 필요")
        r = self.go(provider_for=lambda c: Down())
        self.assertEqual((len(calls), len(r["templates"])), (1, 3))
        self.assertIn("ollama serve", r["results"][2]["fallback_reason"])

    def test_channel_validate_reason_retries(self):
        ch = fake("v", validate=lambda p: ["인사 금지"] if "안녕" in p["text"] else [])
        r = self.go([ch], provider_for=lambda c: FixtureProvider([reply("안녕하세요. " + GOOD), reply()]))
        self.assertEqual((r["results"][0]["attempts"], r["results"][0]["text"]), (2, GOOD))

    def test_input_errors(self):
        for kw in ({"link": "http://a.com"}, {"media_dir": self.dir / "none"}, {"schedule": "2027-02-01T10:00:00"}):
            with self.assertRaises((ValueError, store.StoreError)):
                self.go(**kw)
        with self.assertRaises(ValueError):
            run.compose_app("../x", [], log=lambda s: None)
        with self.assertRaisesRegex(ValueError, "zzz"):
            run.pick_channels("a,zzz", self.chs)
        self.assertEqual(store.list_posts(), [])

    def test_missing_link_warns_and_is_not_invented(self):
        r = self.go()
        self.assertIn("확인된 앱 링크가 없어", r["warnings"][0])
        self.assertEqual({p["link"] for p in store.list_posts()}, {""})

    def test_cli(self):
        fx = self.dir / "f.yaml"
        fx.write_text(json.dumps({"a": json.loads(reply())}, ensure_ascii=False))
        buf = io.StringIO()
        with mock.patch("hub.registry.all_channels", return_value=self.chs), mock.patch.object(run, "OUT_DIR", self.dir / "o"), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            code = main(["compose", "--app", "daily_memo", "--channels", "a", "--llm", "fixture", "--fixture", str(fx)])
            bad = main(["compose", "--app", "nope", "--channels", "a", "--llm", "none"])
        self.assertEqual((code, bad, json.loads(buf.getvalue().splitlines()[0])["results"][0]["text"]), (0, 2, GOOD))
        with self.assertRaises(ValueError):
            cli.provider_factory("fixture", None, None)


if __name__ == "__main__":
    unittest.main()
