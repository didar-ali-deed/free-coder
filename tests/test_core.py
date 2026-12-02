import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import nullcontext

from freecoder.agent import Agent
from freecoder.models import NoModelsError, load_candidates
from freecoder.permissions import is_dangerous, key_for
from freecoder.tools import ToolError, Tools, truncate


class ToolsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.tools = Tools(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_paths_cannot_escape_project(self):
        with self.assertRaises(ToolError):
            self.tools.read_file("../outside.txt")

    def test_read_file_supports_line_pages(self):
        (self.root / "notes.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
        page = self.tools.read_file("notes.txt", 2, 2)
        self.assertTrue(page.startswith("2\ttwo"))
        self.assertIn("file has 3 lines", page)

    def test_binary_file_cannot_be_overwritten_as_text(self):
        (self.root / "image.bin").write_bytes(b"\x00\xff")
        with self.assertRaises(ToolError):
            self.tools.write_file("image.bin", "text")

    def test_invalid_utf8_cannot_be_rewritten_lossily(self):
        (self.root / "legacy.txt").write_bytes(b"bad: \xff")
        with self.assertRaises(ToolError):
            self.tools.edit_file("legacy.txt", "bad", "good")

    def test_truncate_respects_output_limit(self):
        self.assertLessEqual(len(truncate("x" * 1000, 100)), 100)


class PermissionTests(unittest.TestCase):
    def test_dangerous_and_indirect_commands_require_confirmation(self):
        for command in ("rm -rf build", "Remove-Item -Recurse build", "git push --force",
                        "echo ok && echo next", "powershell -Command Remove-Item x"):
            with self.subTest(command=command):
                self.assertTrue(is_dangerous(command))

    def test_compound_commands_cannot_be_remembered(self):
        self.assertIsNone(key_for("run_command", {"command": "python -m compileall .; echo done"}))


class ModelConfigTests(unittest.TestCase):
    def test_invalid_models_json_has_actionable_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "models.json"
            config.write_text("{broken", encoding="utf-8")
            with patch("freecoder.models.Path.cwd", return_value=Path(tmp)), \
                    patch("freecoder.models.PROJECT_DIR", Path(tmp) / "missing"):
                with self.assertRaises(NoModelsError):
                    load_candidates()

    def test_model_entries_are_validated(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "models.json").write_text(json.dumps([{"model": "", "key_env": "TOKEN"}]))
            with patch("freecoder.models.Path.cwd", return_value=Path(tmp)), \
                    patch("freecoder.models.PROJECT_DIR", Path(tmp) / "missing"):
                with self.assertRaises(NoModelsError):
                    load_candidates()


class HistoryTests(unittest.TestCase):
    def test_trim_bounds_a_single_oversized_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = Agent(object(), Path(tmp))
            agent.messages = [{"role": "user", "content": "x" * 5000}]
            agent.trim(1000)
            self.assertLessEqual(agent._total_chars(), 1000)
            self.assertIn("output truncated", agent.messages[0]["content"])

    def test_trim_drops_old_turns_at_user_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = Agent(object(), Path(tmp))
            agent.messages = [
                {"role": "user", "content": "old" * 100},
                {"role": "assistant", "content": "answer"},
                {"role": "user", "content": "latest"},
            ]
            agent.trim(50)
            self.assertEqual(agent.messages[0]["role"], "user")
            self.assertIn("latest", agent.messages[0]["content"])


class CliTests(unittest.TestCase):
    def test_failed_one_shot_request_returns_nonzero(self):
        from freecoder import __main__ as cli

        class FakeLLM:
            def describe(self):
                return ["provider/model"]

        class FakeAgent:
            def __init__(self, *args, **kwargs):
                pass

            def run_turn(self, text):
                raise RuntimeError("provider unavailable")

        with patch.object(cli, "load_env", return_value=[]), \
                patch.object(cli, "load_candidates", return_value=[]), \
                patch.object(cli, "LLM", return_value=FakeLLM()), \
                patch("freecoder.agent.Agent", FakeAgent), \
                patch.object(cli.ui, "Spinner", side_effect=lambda _: nullcontext()), \
                patch.object(cli.ui, "info"), patch.object(cli.ui, "warn"), patch.object(cli.ui, "error"):
            self.assertEqual(cli.main(["task"]), 1)


if __name__ == "__main__":
    unittest.main()
