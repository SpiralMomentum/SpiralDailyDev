"""config / bridge 테스트."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import marketing_auto.bridge  # noqa: F401  (기존 렌더러 경로 설정)
from marketing_auto.config import load_config


class ConfigTest(unittest.TestCase):
    def test_defaults(self):
        c = load_config(env={}, env_file=Path("/nonexistent"))
        self.assertEqual((c.llm, c.ollama_host, c.seed), ("ollama", "http://localhost:11434", 42))
        self.assertEqual((c.model, c.llm_cmd), ("qwen3:14b", ""))

    def test_env_overrides_file(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / ".env"
            f.write_text("MKT_AUTO_LLM=fixture\nMKT_AUTO_SEED=7\n", encoding="utf-8")
            self.assertEqual(load_config(env={}, env_file=f).llm, "fixture")
            self.assertEqual(load_config(env={}, env_file=f).seed, 7)
            self.assertEqual(load_config(env={"MKT_AUTO_LLM": "command"}, env_file=f).llm, "command")

    def test_non_numeric_seed_is_value_error(self):
        with self.assertRaises(ValueError) as cm:
            load_config(env={"MKT_AUTO_SEED": "abc"}, env_file=Path("/nonexistent"))
        self.assertIn("MKT_AUTO_SEED", str(cm.exception))
        self.assertIn("정수", str(cm.exception))


class BridgeTest(unittest.TestCase):
    def test_bridge_exports_existing_symbols(self):
        from marketing_auto import bridge
        self.assertIn("screen_crop", bridge.STYLES)
        self.assertEqual(bridge.kind("화면 노출 높이 40% < 하한 60%"), "visible_height")
        self.assertEqual(bridge.WORK_DIR, bridge.AUTO_DIR / "work")

    def test_stdlib_copy_not_shadowed(self):
        import copy
        import marketing_auto.bridge  # noqa: F401
        self.assertEqual(copy.deepcopy({"a": [1]}), {"a": [1]})


if __name__ == "__main__":
    unittest.main()
