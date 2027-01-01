"""llm 백엔드 테스트."""
from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import marketing_auto.bridge  # noqa: F401  (기존 렌더러 경로 설정)
from marketing_auto.config import Config
from marketing_auto.llm import (
    CachedProvider, CommandProvider, FixtureProvider, OllamaProvider,
    ProviderUnavailable, extract_json, make_provider,
)

MSGS = [{"role": "user", "content": "hello"}]


class ExtractJsonTest(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(extract_json('{"a": 1}'), {"a": 1})

    def test_fenced(self):
        self.assertEqual(extract_json('설명\n```json\n{"a": {"b": 1}}\n```'), {"a": {"b": 1}})

    def test_prose_around(self):
        self.assertEqual(extract_json('결과: {"a": [1, 2]} 끝'), {"a": [1, 2]})

    def test_braces_in_string(self):
        self.assertEqual(extract_json('x {"a": "}{ \\" }"} y'), {"a": '}{ " }'})

    def test_garbage(self):
        self.assertRaises(ValueError, extract_json, "no json")

    def test_unbalanced(self):
        self.assertRaises(ValueError, extract_json, '{"a": 1')


class FixtureTest(unittest.TestCase):
    def test_sequence_then_repeat_last(self):
        p = FixtureProvider(["a", "b"])
        self.assertEqual([p.generate([], {}) for _ in range(3)], ["a", "b", "b"])
        self.assertEqual(p.name, "fixture")


class CommandTest(unittest.TestCase):
    def test_echo(self):
        self.assertIn("hello", CommandProvider("cat").generate(MSGS, {}))

    def test_prompt_format(self):
        out = CommandProvider("cat").generate(MSGS, {"type": "object"})
        self.assertIn("[user]\nhello", out)
        self.assertIn('"type": "object"', out)

    def test_missing_binary(self):
        self.assertRaises(ProviderUnavailable, CommandProvider("nope-xyz").generate, [], {})

    def test_nonzero_exit(self):
        with self.assertRaises(RuntimeError) as cm:
            CommandProvider("sh -c 'echo boom >&2; exit 3'").generate([], {})
        self.assertIn("boom", str(cm.exception))

    def test_timeout(self):
        self.assertRaises(RuntimeError, CommandProvider("sleep 5", timeout=1).generate, [], {})


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.received.append((self.path, body))
        status, payload = self.server.reply
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class OllamaTest(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), _Handler)
        self.server.received = []
        self.server.reply = (200, {"message": {"content": "ok"}})
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.host = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_request_shape(self):
        schema = {"type": "object"}
        out = OllamaProvider(self.host, "m1", 7).generate(MSGS, schema)
        self.assertEqual(out, "ok")
        path, body = self.server.received[0]
        self.assertEqual(path, "/api/chat")
        self.assertEqual(body, {
            "model": "m1", "messages": MSGS, "format": schema, "stream": False, "think": False,
            "options": {"temperature": 0, "seed": 7},
        })

    def test_http_error(self):
        self.server.reply = (500, b"internal kaboom")
        with self.assertRaises(RuntimeError) as cm:
            OllamaProvider(self.host, "m", 1).generate([], {})
        self.assertIn("500", str(cm.exception))
        self.assertIn("kaboom", str(cm.exception))

    def test_model_not_installed_404_is_unavailable(self):
        self.server.reply = (404, b'{"error":"model \'m\' not found"}')
        with self.assertRaises(ProviderUnavailable) as cm:
            OllamaProvider(self.host, "gemma-x", 1).generate([], {})
        self.assertIn("ollama pull gemma-x", str(cm.exception))

    def test_bad_response_body_is_runtime_error(self):
        for reply in (b"not json", {"nope": 1}, {"message": None}):
            self.server.reply = (200, reply)
            with self.assertRaises(RuntimeError, msg=repr(reply)) as cm:
                OllamaProvider(self.host, "m", 1).generate([], {})
            self.assertIn("ollama", str(cm.exception))

    def test_timeout_is_runtime_error(self):
        from unittest import mock
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
            with self.assertRaises(RuntimeError) as cm:
                OllamaProvider(self.host, "m", 1).generate([], {})
        self.assertIn("시간 초과", str(cm.exception))

    def test_cache_tag(self):
        self.assertEqual(OllamaProvider("http://h:1/", "m", 7).cache_tag, "m@seed7@http://h:1@nothink")
        self.assertEqual(CommandProvider("claude -p").cache_tag, "claude -p")

    def test_unreachable(self):
        self.assertRaises(ProviderUnavailable, OllamaProvider("http://127.0.0.1:9", "m", 42).generate, [], {})


class _Counting:
    name = "c"
    model = "m"

    def __init__(self):
        self.calls = 0

    def generate(self, messages, schema):
        self.calls += 1
        return f"r{self.calls}"


class CacheTest(unittest.TestCase):
    def test_hits_once(self):
        with tempfile.TemporaryDirectory() as d:
            inner = _Counting()
            p = CachedProvider(inner, Path(d) / "sub")
            self.assertEqual((p.name, p.model), ("c", "m"))
            self.assertEqual(p.generate(MSGS, {}), "r1")
            self.assertEqual(p.generate(MSGS, {}), "r1")
            self.assertEqual(inner.calls, 1)
            self.assertEqual(p.generate(MSGS, {"x": 1}), "r2")
            self.assertEqual([f.suffix for f in (Path(d) / "sub").iterdir()], [".json"] * 2)

    def test_persists_across_instances(self):
        with tempfile.TemporaryDirectory() as d:
            CachedProvider(_Counting(), Path(d)).generate(MSGS, {})
            inner = _Counting()
            self.assertEqual(CachedProvider(inner, Path(d)).generate(MSGS, {}), "r1")
            self.assertEqual(inner.calls, 0)


class _Tagged(_Counting):
    def __init__(self, tag):
        super().__init__()
        self.cache_tag = tag


class CacheRobustTest(unittest.TestCase):
    def test_corrupt_file_is_miss_and_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            CachedProvider(_Counting(), Path(d)).generate(MSGS, {})
            (f,) = Path(d).iterdir()
            for bad in ("{broken", '{"other": 1}', "[]"):
                f.write_text(bad, encoding="utf-8")
                inner = _Counting()
                self.assertEqual(CachedProvider(inner, Path(d)).generate(MSGS, {}), "r1")
                self.assertEqual(inner.calls, 1, bad)
                self.assertEqual(json.loads(f.read_text(encoding="utf-8")), {"response": "r1"})

    def test_cache_tag_separates_keys(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(CachedProvider(_Tagged("m@seed1@h"), Path(d)).generate(MSGS, {}), "r1")
            inner = _Tagged("m@seed2@h")
            CachedProvider(inner, Path(d)).generate(MSGS, {})
            self.assertEqual(inner.calls, 1)
            self.assertEqual(len(list(Path(d).iterdir())), 2)

    def test_without_cache_tag_uses_model(self):
        self.assertEqual(CachedProvider(_Counting(), Path("/x")).cache_tag, "m")


class MakeProviderTest(unittest.TestCase):
    def cfg(self, **kw):
        base = dict(llm="ollama", model="m", ollama_host="http://h", llm_cmd="cat", seed=42)
        return Config(**{**base, **kw})

    def test_ollama(self):
        p = make_provider(self.cfg(), Path("/x"))
        self.assertIsInstance(p, CachedProvider)
        self.assertEqual((p.name, p.model), ("ollama", "m"))

    def test_ollama_needs_model(self):
        with self.assertRaises(ValueError) as cm:
            make_provider(self.cfg(model=""), Path("/x"))
        self.assertIn("MKT_AUTO_MODEL", str(cm.exception))

    def test_command(self):
        p = make_provider(self.cfg(llm="command"), Path("/x"))
        self.assertIsInstance(p, CachedProvider)
        self.assertEqual(p.model, "cat")

    def test_fixture_and_unknown(self):
        self.assertRaises(ValueError, make_provider, self.cfg(llm="fixture"), Path("/x"))
        self.assertRaises(ValueError, make_provider, self.cfg(llm="zzz"), Path("/x"))


if __name__ == "__main__":
    unittest.main()
