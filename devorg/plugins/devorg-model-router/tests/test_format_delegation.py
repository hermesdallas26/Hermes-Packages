"""Unit tests for devorg_model_router.format_delegation_message."""

from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from unittest.mock import patch


def _load_plugin():
    """Load the devorg-model-router plugin module exactly once."""
    plugin_dir = os.path.expanduser("~/.hermes/plugins/devorg-model-router")
    init_path = os.path.join(plugin_dir, "__init__.py")

    if plugin_dir not in sys.path:
        sys.path.insert(0, plugin_dir)

    spec = importlib.util.spec_from_file_location(
        "devorg_model_router_plugin", init_path,
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    return mod.format_delegation_message, mod


# Load the plugin once at module level
_fmt_fn, _plugin_mod = _load_plugin()


class TestFormatDelegationMessage(unittest.TestCase):
    """Tests for format_delegation_message() in the devorg-model-router plugin."""

    maxDiff = None

    def setUp(self):
        """Remove any profiles so tests start clean."""
        _plugin_mod._model_profiles_cache.clear()

    # ── Format-specific tests ──────────────────────────────────────────

    def test_format_xml_tags(self):
        """XML tags for models with preferred_format=xml_tags."""
        _plugin_mod._model_profiles_cache["test-model/xml"] = {
            "preferred_format": "xml_tags",
        }
        result = _fmt_fn("test-model/xml", "Implement the login flow")

        self.assertIn("<task>", result)
        self.assertIn("Implement the login flow", result)
        self.assertIn("</task>", result)
        self.assertIn("<context>", result)
        self.assertIn("</context>", result)
        self.assertIn("<deliverables>", result)
        self.assertIn("</deliverables>", result)

        # Verify element ordering
        task_idx = result.index("<task>")
        ctx_idx = result.index("<context>")
        deliv_idx = result.index("<deliverables>")
        self.assertLess(task_idx, ctx_idx, "<task> must precede <context>")
        self.assertLess(ctx_idx, deliv_idx, "<context> must precede <deliverables>")

    def test_format_markdown(self):
        """Markdown sections for models with preferred_format=markdown."""
        _plugin_mod._model_profiles_cache["test-model/md"] = {
            "preferred_format": "markdown",
        }
        result = _fmt_fn("test-model/md", "Analyze the data")

        self.assertIn("## Task", result)
        self.assertIn("Analyze the data", result)
        self.assertIn("## Context", result)
        self.assertIn("## Deliverables", result)

    def test_format_plain(self):
        """Plain text with TASK:/CONTEXT:/DELIVERABLES: for plain_instructions."""
        _plugin_mod._model_profiles_cache["test-model/plain"] = {
            "preferred_format": "plain_instructions",
        }
        result = _fmt_fn("test-model/plain", "Review the PR")

        self.assertIn("TASK:", result)
        self.assertIn("Review the PR", result)
        self.assertIn("CONTEXT:", result)
        self.assertIn("DELIVERABLES:", result)

    def test_format_code_blocks(self):
        """Code block wrapping for preferred_format=code_blocks."""
        _plugin_mod._model_profiles_cache["test-model/code"] = {
            "preferred_format": "code_blocks",
        }
        result = _fmt_fn("test-model/code", "def hello(): pass")

        self.assertIn("```delegation", result)
        self.assertIn("def hello(): pass", result)
        self.assertIn("```context", result)

    # ── Edge-case tests ────────────────────────────────────────────────

    def test_format_unknown_model(self):
        """Passthrough for a model_id not in the profiles cache."""
        msg = "This message should pass through unchanged"
        result = _fmt_fn("non-existent-model", msg)
        self.assertEqual(result, msg)

    def test_format_unknown_format(self):
        """Passthrough for preferred_format=unknown."""
        _plugin_mod._model_profiles_cache["test-model/unknown-fmt"] = {
            "preferred_format": "unknown",
        }
        msg = "Keep me as-is"
        result = _fmt_fn("test-model/unknown-fmt", msg)
        self.assertEqual(result, msg)

    def test_format_empty_cache(self):
        """Passthrough when the cache is empty (e.g. file-load failure)."""
        msg = "No profiles loaded"
        result = _fmt_fn("any-model", msg)
        self.assertEqual(result, msg)

    # ── Integration tests with real profiles ───────────────────────────

    def _load_real_profiles(self):
        """Load the real model_profiles.yaml into the cache."""
        import yaml

        profiles_path = os.path.expanduser("~/.hermes/config/model_profiles.yaml")
        with open(profiles_path) as f:
            data = yaml.safe_load(f)
        _plugin_mod._model_profiles_cache.update(data.get("models", {}))

    def test_format_real_deepseek_flash(self):
        """Integration: deepseek/deepseek-v4-flash → plain_instructions."""
        self._load_real_profiles()
        result = _fmt_fn("deepseek/deepseek-v4-flash", "Write a unit test")
        self.assertIn("TASK:", result)
        self.assertIn("Write a unit test", result)
        self.assertIn("CONTEXT:", result)
        self.assertIn("DELIVERABLES:", result)

    def test_format_real_deepseek_pro(self):
        """Integration: deepseek/deepseek-v4-pro → xml_tags."""
        self._load_real_profiles()
        result = _fmt_fn("deepseek/deepseek-v4-pro", "Optimize the query planner")
        self.assertIn("<task>", result)
        self.assertIn("Optimize the query planner", result)
        self.assertIn("</task>", result)

    def test_format_real_claude_sonnet(self):
        """Integration: anthropic/claude-sonnet-5 → markdown."""
        self._load_real_profiles()
        result = _fmt_fn("anthropic/claude-sonnet-5", "Refactor the API")
        self.assertIn("## Task", result)
        self.assertIn("Refactor the API", result)

    def test_format_real_gemma_local(self):
        """Integration: local/gemma-4-e2b → unknown format → passthrough."""
        self._load_real_profiles()
        msg = "Run locally"
        result = _fmt_fn("local/gemma-4-e2b", msg)
        # preferred_format=unknown means pass-through
        self.assertEqual(result, msg)


if __name__ == "__main__":
    unittest.main()