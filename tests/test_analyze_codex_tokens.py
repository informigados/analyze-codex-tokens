import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "analyze-codex-tokens.py"


def load_module():
    spec = importlib.util.spec_from_file_location("analyze_codex_tokens", SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Failed to load analyzer module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AnalyzeCodexTokensTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module()

    def write_session(self, path, session_id, project, tokens, *, source="cli"):
        path.parent.mkdir(parents=True, exist_ok=True)
        events = [
            {"type": "session_meta", "payload": {
                "id": session_id, "cwd": f"C:\\example\\{project}",
                "timestamp": "2026-01-02T09:00:00", "source": source,
            }},
            {"type": "event_msg", "payload": {"type": "token_count", "info": {
                "total_token_usage": {"input_tokens": tokens - 2, "output_tokens": 2},
            }}},
            {"type": "event_msg", "timestamp": "2026-01-02T09:05:00Z", "payload": {
                "type": "user_message", "message": "Example prompt á 東京 with ```",
            }},
        ]
        path.write_text("\n".join(map(json.dumps, events)) + "\n", encoding="utf-8-sig")

    def run_cli(self, *args, env=None):
        config = ("CODEX_HOME", "OUTPUT_DIR", "REPORT_LANG", "SINCE_DATE",
                  "SINCE_DAYS", "REDACT_PROMPTS", "WRITE_JSON")
        clean_env = {key: value for key, value in os.environ.items() if key not in config}
        clean_env.update(env or {})
        return subprocess.run(
            [sys.executable, str(SCRIPT_PATH), *map(str, args)],
            env=clean_env, capture_output=True, encoding="utf-8", errors="replace",
            timeout=15,
        )

    def test_malformed_and_partial_records_keep_last_valid_usage(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "session.jsonl"
            self.write_session(path, "session", "demo", 10, source={"subagent": "review"})
            with path.open("a", encoding="utf-8") as file:
                file.write('null\n[]\n{"type":"turn_context","payload":null}\n')
                file.write('{"type":"event_msg","payload":{"type":"user_message","message":[]}}\n')
                file.write('{"type":"event_msg","payload":{"type":"token_count","info":'
                           '{"total_token_usage":{"total_tokens":null}}}}\n')
                file.write('{"type":"event_msg","payload":')
            session = self.mod.parse_session(path)
            self.assertEqual(session["project"], "demo")
            self.assertEqual(session["total_tokens"], 10)
            self.assertEqual(session["prompt_count"], 1)
            self.assertTrue(session["is_subagent"])
            self.assertIsNone(session["parent_session_id"])

    def test_cli_deduplicates_and_applies_explicit_filter_over_environment(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            self.write_session(root / "sessions" / "active.jsonl", "demo", "project", 10)
            self.write_session(root / "archived_sessions" / "archive.jsonl", "demo", "project", 12)
            report = root / "export"
            result = self.run_cli(
                "--codex-home", root, "--output-dir", report, "--since-days", "0",
                "--redact-prompts", "--lang", "pt-br", env={"SINCE_DATE": "2030-01-01"},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads((report / "token_report.json").read_text(encoding="utf-8"))
            self.assertEqual(data["metadata"]["range"], "all_time")
            self.assertEqual(data["totals"]["sessions"], 1)
            self.assertEqual(data["totals"]["total_tokens"], 12)
            for content in [result.stdout, *(p.read_text(encoding="utf-8")
                                             for p in report.rglob("*") if p.is_file())]:
                self.assertNotIn("Example prompt", content)
                self.assertIn("[redacted prompt:", content)
            self.assertIn("Análise", (report / "token_report.md").read_text(encoding="utf-8"))

    def test_cli_uses_utc_filter_and_preserves_existing_outputs(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            self.write_session(root / "sessions" / "demo.jsonl", "demo", "project", 8)
            report = root / "export"
            result = self.run_cli(
                "--codex-home", root, "--output-dir", report, "--since-date", "2026-01-02",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            path = report / "prompts" / "project.md"
            original = path.read_text(encoding="utf-8")
            self.assertIn("````\nExample prompt á 東京 with ```\n````", original)
            retry = self.run_cli("--codex-home", root, "--output-dir", report,
                                 "--redact-prompts", "--no-json")
            self.assertEqual(retry.returncode, 1)
            self.assertNotIn("Traceback", retry.stderr)
            self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_cli_handles_windows_filenames_and_collisions(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            for idx, project in enumerate(("AUX", "demo one", "demo_one", "Demo_One")):
                self.write_session(root / "sessions" / f"{idx}.jsonl", str(idx), project, 10)
            result = self.run_cli("--codex-home", root, "--output-dir", root / "export", "--no-json")
            self.assertEqual(result.returncode, 0, result.stderr)
            files = list((root / "export" / "prompts").glob("*.md"))
            self.assertEqual(len(files), 4)
            self.assertEqual(len({path.name.casefold() for path in files}), 4)
            self.assertIn("_AUX.md", {path.name for path in files})
            self.assertFalse((root / "export" / "token_report.json").exists())

    def test_spawn_parent_takes_precedence_and_cycle_skips_root(self):
        source = {"subagent": {"thread_spawn": {"parent_thread_id": "parent"}}}
        self.assertEqual(self.mod.get_parent_session_id(
            {"source": source, "forked_from_id": "fork"}
        ), "parent")
        parent = {"session_id": "parent", "is_subagent": True, "total_tokens": 50}
        child = {"session_id": "child", "is_subagent": True, "total_tokens": 10}
        self.assertEqual(self.mod.compute_descendant_subagent_stats(
            "parent", {"parent": [child], "child": [parent]}
        ), (1, 10))

    def test_cli_version_and_invalid_filters(self):
        version = self.run_cli("--version")
        self.assertEqual(version.returncode, 0)
        self.assertTrue(version.stdout.strip().endswith("1.1.0"))
        for flags in [
            ("--since-days", "-1"),
            ("--since-days", "1000000000"),
            ("--since-date", "2026-1-02"),
            ("--since-days", "1", "--since-date", "2026-01-02"),
        ]:
            with self.subTest(flags=flags):
                result = self.run_cli(*flags)
                self.assertEqual(result.returncode, 2)
                self.assertNotIn("Traceback", result.stderr)

    def test_parse_session_extracts_usage_and_prompt(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            file_path = Path(tmp_dir) / "tmp-test-session.jsonl"
            lines = [
                {
                    "type": "session_meta",
                    "timestamp": "2024-04-10T12:00:00Z",
                    "payload": {
                        "id": "sess-1",
                        "cwd": "C:/work/my-project",
                        "git": {"repository_url": "https://github.com/example/my-project.git"},
                        "base_instructions": {"text": "base rules"},
                    },
                },
                {
                    "type": "turn_context",
                    "payload": {"user_instructions": "specific instruction"},
                },
                {
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {
                                "input_tokens": 1000,
                                "cached_input_tokens": 250,
                                "output_tokens": 100,
                                "reasoning_output_tokens": 30,
                                "total_tokens": 1100,
                            }
                        },
                    },
                },
                {
                    "type": "event_msg",
                    "timestamp": "2024-04-10T12:01:00Z",
                    "payload": {
                        "type": "user_message",
                        "message": "hello analyzer",
                    },
                },
            ]
            file_path.write_text("\n".join(json.dumps(line) for line in lines), encoding="utf-8")

            session = self.mod.parse_session(file_path)
            self.assertIsNotNone(session)
            self.assertEqual(session["session_id"], "sess-1")
            self.assertEqual(session["project"], "my-project")
            self.assertEqual(session["total_tokens"], 1100)
            self.assertEqual(session["usage"]["input_tokens"], 1000)
            self.assertEqual(session["input_output_ratio"], 10.0)
            expected_cached_input_tokens = 250
            expected_output_tokens = 100
            expected_cached_input_to_output_ratio = (
                expected_cached_input_tokens / expected_output_tokens
            )
            self.assertEqual(
                session["cached_input_to_output_ratio"],
                expected_cached_input_to_output_ratio,
            )
            # Backward-compatible alias for cached_input_to_output_ratio.
            self.assertEqual(
                session["cached_output_ratio"],
                session["cached_input_to_output_ratio"],
            )
            self.assertEqual(
                self.mod.get_cached_input_to_output_ratio(session),
                expected_cached_input_to_output_ratio,
            )
            self.assertEqual(session["base_instruction_chars"], len("base rules"))
            self.assertEqual(
                session["max_user_instruction_chars"], len("specific instruction")
            )
            self.assertEqual(
                session["instruction_chars"],
                len("base rules") + len("specific instruction"),
            )
            self.assertEqual(session["prompt_count"], 1)
            self.assertEqual(session["turn_count"], 1)
            self.assertIn("prompts", session)
            self.assertTrue(session["prompts"])
            self.assertEqual(session["prompts"][0]["text"], "hello analyzer")
            self.assertEqual(session["prompts"][0]["timestamp"], "2024-04-10T12:01:00Z")

    def test_summarize_projects_aggregates_totals(self):
        projects = {
            "alpha": [
                {
                    "usage": {
                        "input_tokens": 100,
                        "cached_input_tokens": 10,
                        "output_tokens": 20,
                        "reasoning_output_tokens": 5,
                        "total_tokens": 120,
                    },
                    "is_subagent": False,
                    "total_tokens": 120,
                },
                {
                    "usage": {
                        "input_tokens": 200,
                        "cached_input_tokens": 20,
                        "output_tokens": 30,
                        "reasoning_output_tokens": 6,
                        "total_tokens": 230,
                    },
                    "is_subagent": True,
                    "total_tokens": 230,
                },
            ]
        }

        summaries = self.mod.summarize_projects(projects)
        self.assertEqual(len(summaries), 1)
        summary = summaries[0]
        self.assertEqual(summary["project"], "alpha")
        self.assertEqual(summary["sessions"], 2)
        self.assertEqual(summary["total_tokens"], 350)
        self.assertEqual(summary["subagent_count"], 1)
        self.assertEqual(summary["subagent_tokens"], 230)

    def test_normalize_prompt_for_display(self):
        normalized = self.mod.normalize_prompt_for_display(
            "# Context from my IDE setup:\n"
            "\n"
            "## Open tabs:\n- README.md\n"
            "## Active file: src/main.py\n"
            "## My request for Codex: Explain this function\n"
            "# Files mentioned by the user: src/main.py\n"
            "\n"
            "[Doc](https://example.com)"
        )
        self.assertIn("Context:", normalized)
        self.assertIn("Open tabs:", normalized)
        self.assertIn("Active file:", normalized)
        self.assertIn("User request:", normalized)
        self.assertIn("Files:", normalized)
        self.assertNotIn("[Doc](", normalized)
        self.assertIn("Doc", normalized)

    def test_normalize_prompt_for_display_empty_string(self):
        normalized = self.mod.normalize_prompt_for_display("")
        self.assertEqual(normalized, "")

    def test_normalize_prompt_for_display_without_markers(self):
        text = "Explain the function in src/main.py"
        normalized = self.mod.normalize_prompt_for_display(text)
        self.assertEqual(normalized, text)

    def test_normalize_prompt_for_display_malformed_markdown_link(self):
        text = "See [Doc](https://example.com and [broken](not-a-url"
        normalized = self.mod.normalize_prompt_for_display(text)
        self.assertIn("Doc", normalized)
        self.assertNotIn("[Doc](", normalized)
        self.assertNotIn("https://example.com", normalized)
        self.assertIn("broken", normalized)
        self.assertNotIn("[broken](", normalized)

    def test_normalize_lang_code_aliases(self):
        self.assertEqual(self.mod.normalize_lang_code("en"), "en")
        self.assertEqual(self.mod.normalize_lang_code("pt"), "pt-br")
        self.assertEqual(self.mod.normalize_lang_code("pt-PT"), "pt-pt")
        self.assertEqual(self.mod.normalize_lang_code("es-es"), "es")
        self.assertEqual(self.mod.normalize_lang_code("unsupported"), "en")

    def test_translation_fallback_and_language_switch(self):
        with patch.object(self.mod, "REPORT_LANG", "es"):
            self.assertEqual(self.mod.tr("table_project"), "Proyecto")
            self.assertEqual(
                self.mod.tr("date_range_since", date="2026-03-30"),
                "Desde 2026-03-30",
            )
        with patch.object(self.mod, "REPORT_LANG", "unsupported"):
            self.assertEqual(self.mod.tr("table_project"), "Project")

    def test_parse_optional_int_env_valid_integer(self):
        with patch.dict(os.environ, {"TEST_OPTIONAL_INT": "42"}, clear=False):
            self.assertEqual(self.mod.parse_optional_int_env("TEST_OPTIONAL_INT"), 42)

    def test_parse_optional_int_env_invalid_input_returns_none(self):
        with patch.dict(os.environ, {"TEST_OPTIONAL_INT": "not-an-int"}, clear=False):
            self.assertIsNone(self.mod.parse_optional_int_env("TEST_OPTIONAL_INT"))

    def test_parse_optional_int_env_empty_string_returns_none(self):
        with patch.dict(os.environ, {"TEST_OPTIONAL_INT": ""}, clear=False):
            self.assertIsNone(self.mod.parse_optional_int_env("TEST_OPTIONAL_INT"))

    def test_parse_optional_int_env_zero_value_returns_none(self):
        with patch.dict(os.environ, {"TEST_OPTIONAL_INT": "0"}, clear=False):
            self.assertIsNone(self.mod.parse_optional_int_env("TEST_OPTIONAL_INT"))

    def test_parse_optional_int_env_missing_var_returns_none(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(self.mod.parse_optional_int_env("TEST_OPTIONAL_INT"))

    def test_default_output_dir_includes_language_and_timestamp(self):
        fixed_now = datetime(2026, 4, 1, 12, 34, 56)
        with patch.object(self.mod, "datetime") as mock_datetime:
            mock_datetime.now.return_value = fixed_now
            output_dir = self.mod.default_output_dir("pt-br")
        self.assertEqual(output_dir.parent.name, "reports")
        self.assertEqual(output_dir.name, "pt-br-2026-04-01_123456")

    def test_resolve_output_dir_reports_root_builds_timestamped_subfolder(self):
        output_dir = self.mod.resolve_output_dir("reports", "es")
        self.assertEqual(output_dir.parent.name, "reports")
        self.assertRegex(output_dir.name, r"^es-\d{4}-\d{2}-\d{2}_\d{6}$")

    def test_resolve_output_dir_language_subdir_builds_timestamped_subfolder(self):
        output_dir = self.mod.resolve_output_dir("reports/pt-br", "pt-br")
        self.assertEqual(output_dir.parent.name, "reports")
        self.assertRegex(output_dir.name, r"^pt-br-\d{4}-\d{2}-\d{2}_\d{6}$")

    def test_resolve_output_dir_custom_path_is_kept(self):
        output_dir = self.mod.resolve_output_dir("reports/custom-folder", "pt-br")
        self.assertEqual(output_dir, Path("reports/custom-folder"))

    def test_make_safe_filename_sanitizes_special_characters(self):
        value = self.mod.make_safe_filename("My: unsafe/file*name?.txt")
        self.assertTrue(value)
        self.assertNotIn("/", value)
        self.assertNotIn("\\", value)
        self.assertNotIn(":", value)
        self.assertNotIn("*", value)
        self.assertNotIn("?", value)

    def test_make_safe_filename_respects_limit(self):
        value = self.mod.make_safe_filename("abcdefghijklmnopqrstuvwxyz", limit=10)
        self.assertLessEqual(len(value), 10)

    def test_make_safe_filename_uses_fallback_for_empty_or_only_special_chars(self):
        self.assertEqual(self.mod.make_safe_filename(""), "unknown")
        self.assertEqual(self.mod.make_safe_filename("!!!@@@###"), "unknown")
        self.assertEqual(
            self.mod.make_safe_filename("!!!@@@###", fallback="report"),
            "report",
        )

    def test_short_session_id(self):
        self.assertEqual(self.mod.short_session_id("1234567890"), "12345678...")
        self.assertEqual(self.mod.short_session_id("12345678"), "12345678")
        self.assertEqual(self.mod.short_session_id("1234"), "1234")
        self.assertEqual(self.mod.short_session_id("1234567890", size=10), "1234567890")
        self.assertEqual(self.mod.short_session_id(""), "?")
        self.assertEqual(self.mod.short_session_id(None), "?")
        self.assertEqual(self.mod.short_session_id(1234567890), "12345678...")
        self.assertEqual(
            self.mod.short_session_id(["a", "b", "c"], size=6),
            "['a', ...",
        )
        self.assertEqual(
            self.mod.short_session_id({"k": "v"}, size=4),
            "{'k'...",
        )
        self.assertEqual(self.mod.short_session_id("1234567890", size=5), "12345...")
        self.assertEqual(self.mod.short_session_id("12345", size=5), "12345")
        self.assertEqual(self.mod.short_session_id("1234", size=5), "1234")
        self.assertEqual(self.mod.short_session_id("1234567890", size=0), "")
        with self.assertRaises(ValueError):
            self.mod.short_session_id("1234567890", size=-1)
        with self.assertRaises(TypeError):
            self.mod.short_session_id("1234567890", size=None)
        with self.assertRaises(TypeError):
            self.mod.short_session_id("1234567890", size=3.5)
        with self.assertRaises(TypeError):
            self.mod.short_session_id("1234567890", size="5")

    def test_redact_prompt_text(self):
        redacted = self.mod.redact_prompt_text("secret prompt content")
        self.assertTrue(redacted.startswith("[redacted prompt:"))
        self.assertIn(str(len("secret prompt content")), redacted)

    def test_get_first_prompt_text_with_redaction(self):
        with patch.object(self.mod, "REDACT_PROMPTS", True):
            excerpt = self.mod.get_first_prompt_text(
                {"prompts": [{"text": "secret prompt content"}]},
                limit=120,
            )
            self.assertTrue(excerpt.startswith("[redacted prompt:"))

    def test_get_first_prompt_text_without_redaction(self):
        with patch.object(self.mod, "REDACT_PROMPTS", False):
            excerpt = self.mod.get_first_prompt_text(
                {"prompts": [{"text": "secret prompt content"}]},
                limit=120,
            )
            self.assertEqual(excerpt, "secret prompt content")

    def test_compute_cached_input_to_output_ratio_with_normal_values(self):
        expected_cached_input_tokens = 250
        expected_output_tokens = 100
        expected_ratio = expected_cached_input_tokens / expected_output_tokens
        ratio = self.mod.compute_cached_input_to_output_ratio(
            {
                "usage": {
                    "cached_input_tokens": expected_cached_input_tokens,
                    "output_tokens": expected_output_tokens,
                }
            }
        )
        self.assertEqual(ratio, expected_ratio)

    def test_compute_cached_input_to_output_ratio_with_zero_output_tokens(self):
        ratio = self.mod.compute_cached_input_to_output_ratio(
            {"usage": {"cached_input_tokens": 250, "output_tokens": 0}}
        )
        self.assertIsNone(ratio)

    def test_compute_cached_input_to_output_ratio_with_zero_cached_input_tokens(self):
        ratio = self.mod.compute_cached_input_to_output_ratio(
            {"usage": {"cached_input_tokens": 0, "output_tokens": 100}}
        )
        self.assertEqual(ratio, 0.0)

    def test_compute_cached_input_to_output_ratio_with_missing_usage(self):
        ratio = self.mod.compute_cached_input_to_output_ratio({})
        self.assertIsNone(ratio)

    def test_compute_cached_input_to_output_ratio_with_missing_cached_input_tokens(self):
        ratio = self.mod.compute_cached_input_to_output_ratio(
            {"usage": {"output_tokens": 100}}
        )
        self.assertEqual(ratio, 0.0)

    def test_compute_cached_input_to_output_ratio_with_missing_output_tokens(self):
        ratio = self.mod.compute_cached_input_to_output_ratio(
            {"usage": {"cached_input_tokens": 250}}
        )
        self.assertIsNone(ratio)

    def test_get_cached_input_to_output_ratio_falls_back_to_cached_output_ratio(self):
        session = {"cached_output_ratio": 2.5}
        cached_ratio = self.mod.get_cached_input_to_output_ratio(session)
        self.assertEqual(cached_ratio, 2.5)

    def test_parse_session_uses_last_token_count_event(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            file_path = Path(tmp_dir) / "tmp-test-session.jsonl"
            lines = [
                {
                    "type": "session_meta",
                    "timestamp": "2024-04-10T12:00:00Z",
                    "payload": {
                        "id": "sess-2",
                        "cwd": "C:/work/my-project",
                        "git": {"repository_url": "https://github.com/example/my-project.git"},
                    },
                },
                {
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {
                                "input_tokens": 200,
                                "cached_input_tokens": 50,
                                "output_tokens": 20,
                                "reasoning_output_tokens": 5,
                                "total_tokens": 220,
                            }
                        },
                    },
                },
                {
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {
                                "input_tokens": 500,
                                "cached_input_tokens": 120,
                                "output_tokens": 50,
                                "reasoning_output_tokens": 12,
                                "total_tokens": 550,
                            }
                        },
                    },
                },
            ]
            file_path.write_text("\n".join(json.dumps(line) for line in lines), encoding="utf-8")

            session = self.mod.parse_session(file_path)
            self.assertIsNotNone(session)
            self.assertEqual(session["usage"]["input_tokens"], 500)
            self.assertEqual(session["usage"]["cached_input_tokens"], 120)
            self.assertEqual(session["usage"]["output_tokens"], 50)
            self.assertEqual(session["usage"]["reasoning_output_tokens"], 12)
            self.assertEqual(session["usage"]["total_tokens"], 550)
            expected_cached_input_tokens = 120
            expected_output_tokens = 50
            expected_cached_input_to_output_ratio = (
                expected_cached_input_tokens / expected_output_tokens
            )
            self.assertEqual(
                session["cached_input_to_output_ratio"],
                expected_cached_input_to_output_ratio,
            )
            # Backward-compatible alias for cached_input_to_output_ratio.
            self.assertEqual(
                session["cached_output_ratio"],
                session["cached_input_to_output_ratio"],
            )


if __name__ == "__main__":
    unittest.main()
