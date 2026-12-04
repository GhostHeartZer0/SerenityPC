"""
Unit Test: Wringer Framework Incremental Checkpointing & Resumption
Validates:
1. Atomic checkpoint file creation, update, and loading.
2. Prompt-level and Level-level caching to prevent lost progress across interrupts.
3. Partial markdown report export.
4. Auto-resumption logic skipping already evaluated levels.
"""
import os
import sys
import json
import tempfile
import unittest

test_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(os.path.dirname(test_dir))
station_dir = os.path.join(project_root, "Training Station")

if project_root not in sys.path:
    sys.path.insert(0, project_root)
if station_dir not in sys.path:
    sys.path.insert(0, station_dir)

from unittest.mock import patch

from benchmarks.wringer.Wringer import (
    WringerFramework,
    FLUFF_EROSION_PROBES,
    TEST_BANK_PATH,
    CUSTOM_TEST_BANKS_DIR,
    JUDGE_MAX_TOKENS,
    JUDGE_RESPONSE_SCHEMA,
    detect_gpu_unlock_present,
    parse_judge_score,
)
from benchmarks.wringer import analyze
from crucible.wringer_gate import WringerGate

class TestWringerCheckpointing(unittest.TestCase):
    def setUp(self):
        self.wringer = WringerFramework(manual_grading=True)
        self.test_model_name = "test_model_checkpoint.gguf"

    def tearDown(self):
        cp_path = self.wringer._get_checkpoint_path(self.test_model_name)
        if os.path.exists(cp_path):
            try:
                os.remove(cp_path)
            except Exception:
                pass
        report_path = os.path.join(os.path.dirname(cp_path), f"{self.test_model_name}_report.md")
        if os.path.exists(report_path):
            try:
                os.remove(report_path)
            except Exception:
                pass

    def test_checkpoint_lifecycle(self):
        # 1. Fresh checkpoint initialization
        cp = self.wringer._load_checkpoint(self.test_model_name)
        self.assertEqual(cp["model_name"], self.test_model_name)
        self.assertEqual(cp["results"], {})
        self.assertEqual(cp["partial_prompts"], {})
        self.assertEqual(cp["partial_scores"], {})

        # 2. Saving partial prompt generation
        cp["partial_prompts"]["lvl1"] = {
            "0": {
                "content": "Simulated output prompt 0",
                "prompt_tokens": 10,
                "completion_tokens": 20,
                "prefill_time": 0.1,
                "decode_time": 0.5,
                "total_time": 0.6,
                "prefill_tps": 100.0,
                "decode_tps": 40.0,
                "overall_tps": 50.0
            }
        }
        self.wringer._save_checkpoint(cp)

        # 3. Reload and verify persistence
        reloaded = self.wringer._load_checkpoint(self.test_model_name)
        self.assertIn("lvl1", reloaded["partial_prompts"])
        self.assertIn("0", reloaded["partial_prompts"]["lvl1"])
        self.assertEqual(reloaded["partial_prompts"]["lvl1"]["0"]["content"], "Simulated output prompt 0")

        # 4. Save level results and export partial markdown
        reloaded["results"]["lvl1"] = {
            "average_score": 9.5,
            "percentage": "95.0%",
            "composite_score": 9.5,
            "prefill_tps": 100.0,
            "decode_tps": 40.0,
            "overall_tps": 50.0,
            "anomaly_count": 0,
            "anomalies": [],
            "clean_decode_tps": 40.0,
            "details": [{
                "prompt": "Test prompt",
                "response": "Simulated output prompt 0",
                "score": 9.5,
                "prompt_tokens": 10,
                "completion_tokens": 20,
                "prefill_tps": 100.0,
                "decode_tps": 40.0,
                "overall_tps": 50.0
            }]
        }
        self.wringer._save_checkpoint(reloaded)

        rep_path = self.wringer._export_markdown_report(self.test_model_name, reloaded["results"], 12.34, is_partial=True)
        self.assertTrue(os.path.exists(rep_path))
        with open(rep_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("IN PROGRESS - AUTO-CHECKPOINTED", content)
        self.assertIn("9.5/10", content)

    def test_wringer_gate_erosion_and_thought_leakage(self):
        gate = WringerGate()
        baseline = {
            "overall_score": 7.5,
            "levels": {f"lvl{i}": 7.5 for i in range(1, 8)} | {"carwash_test": 8.0, "fluff_probes": 6.5},
            "thought_leaks": 0,
        }
        good_cand = {
            "overall_score": 7.9,
            "levels": {**baseline["levels"], "lvl3": 7.35, "fluff_probes": 8.9},
            "thought_leaks": 0,
        }
        res_ok = gate.verify_promotion(baseline, good_cand)
        self.assertTrue(res_ok["promoted"])
        self.assertGreaterEqual(res_ok["min_level_delta"], -0.2)

        # Regress one level beyond -0.2 -> MUST auto-reject
        bad_lvl = {
            "overall_score": 7.8,
            "levels": {**baseline["levels"], "lvl5": 7.1, "fluff_probes": 9.5},
            "thought_leaks": 0,
        }
        self.assertFalse(gate.verify_promotion(baseline, bad_lvl)["promoted"])

        # Thought tag leak -> MUST auto-reject
        leaky_cand = {
            "overall_score": 8.2,
            "levels": {k: v + 0.5 for k, v in baseline["levels"].items()},
            "results": {
                "lvl1": {
                    "average_score": 8.0,
                    "details": [{"prompt": "p", "response": "<|content_thinking|>oops"}],
                }
            },
        }
        res_leak = gate.verify_promotion(baseline, leaky_cand)
        self.assertFalse(res_leak["promoted"])
        self.assertGreater(res_leak["thought_leaks"], 0)
        self.assertGreaterEqual(len(FLUFF_EROSION_PROBES), 4)

    def test_gpu_unlock_and_short_autonaming(self):
        mass_bank = os.path.join(CUSTOM_TEST_BANKS_DIR, "massive_context_wringer.json")
        e4b = r"C:\Models\gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf"
        m26 = r"C:\Models\gemma-4-26B_q4_0-it_Doctored.gguf"
        m26h = r"C:\Models\gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf"

        with patch("benchmarks.wringer.Wringer.os.path.exists", return_value=False):
            self.assertFalse(detect_gpu_unlock_present())
        with patch("benchmarks.wringer.Wringer.os.path.exists", side_effect=lambda p: "Windows-GPU-UNLOCK" in p):
            self.assertTrue(detect_gpu_unlock_present())

        with patch("benchmarks.wringer.Wringer.detect_gpu_unlock_present", return_value=True):
            wf_l = WringerFramework(manual_grading=True, gpu_unlock="auto")
            wf_u = WringerFramework(manual_grading=True, gpu_unlock="U")
            wf_m_l = WringerFramework(manual_grading=True, test_bank_path=mass_bank, gpu_unlock="L")
            wf_m_u = WringerFramework(manual_grading=True, test_bank_path=mass_bank, gpu_unlock=True)

            self.assertEqual(wf_l.build_run_name(m26), "gemma-4-26B_q4_0_Doc_L")
            self.assertEqual(wf_u.build_run_name(m26), "gemma-4-26B_q4_0_Doc_U")
            self.assertEqual(wf_m_l.build_run_name(e4b), "gemma-4-E4B-heretic-QAT-UD-Q4_K_XL_Doc_mass4_L")
            self.assertEqual(wf_m_u.build_run_name(m26h), "gemma-4-26B-A4B-qat-heretic-UD-Q4_K_XL_Doc_mass4_U")
            self.assertTrue(wf_l._get_highscores_path().endswith("wringer_highscores.json"))
            self.assertTrue(wf_m_u._get_highscores_path().endswith("wringer_highscores_mass4.json"))

        with patch("benchmarks.wringer.Wringer.detect_gpu_unlock_present", return_value=False):
            wf_none = WringerFramework(manual_grading=True, gpu_unlock="auto")
            self.assertEqual(wf_none.build_run_name(m26), "gemma-4-26B_q4_0_Doc")

    def test_custom_bank_meta_tag_and_analyze_legacy_reports(self):
        with tempfile.TemporaryDirectory() as td:
            bank_path = os.path.join(td, "very_long_custom_bank_name.json")
            with open(bank_path, "w", encoding="utf-8") as f:
                json.dump({
                    "_meta": {"tag": "short9"},
                    "lvl1": [{"prompt": "P1", "reference": "R1"}],
                }, f)
            with patch("benchmarks.wringer.Wringer.detect_gpu_unlock_present", return_value=False):
                wf = WringerFramework(manual_grading=True, test_bank_path=bank_path, gpu_unlock="U")
            self.assertEqual(wf._get_test_bank_tag(), "short9")
            self.assertEqual(wf.build_run_name("gemma-4-12B-it-qat-UD-Q4_K_XL_Doctored.gguf"), "gemma-4-12B-qat-UD-Q4_K_XL_Doc_short9_U")
            self.assertEqual(wf.test_bank, {"lvl1": ["P1"]})

            rep1 = os.path.join(td, "g4_E4B_mass4_U_report.md")
            rep2 = os.path.join(td, "g4_26B.gguf_report_mass4_L.md")
            pers = os.path.join(td, "g4_E4B_persona_report.md")
            body = "# Benchmark Report: test\n\n## lvl1\n- **Quality Score**: 9.0/10 (90.0%)\nDecode: 40.0 t/s\n"
            for p in (rep1, rep2, pers):
                with open(p, "w", encoding="utf-8") as f:
                    f.write(body)
            res = analyze.collect_results(td)
            self.assertIn("g4_E4B_mass4_U", res)
            self.assertIn("g4_26B.gguf_mass4_L", res)
            self.assertNotIn("g4_E4B_persona", res)

    def test_parse_judge_score_stages(self):
        self.assertEqual(parse_judge_score('{"score": 9.5, "reason": "Clean."}'), (9.5, "Clean.", False))
        self.assertEqual(parse_judge_score('```json\n{"score": 8.0, "reason": "Good."}\n```'), (8.0, "Good.", False))
        self.assertEqual(parse_judge_score('{"score": 12.5, "reason": "Clamped."}'), (10.0, "Clamped.", False))
        self.assertEqual(parse_judge_score('{"score": 8.5, "reason": "cut off'), (8.5, "Regex-extracted score", False))
        self.assertEqual(parse_judge_score("Score: 7.5"), (7.5, "Regex-extracted score", False))
        self.assertEqual(parse_judge_score("Solid 9/10 answer"), (9.0, "Regex-extracted score", False))
        score, reason, failed = parse_judge_score("no numeric verdict here")
        self.assertEqual((score, reason, failed), (5.0, "PARSE_FAILURE", True))

    def test_grade_responses_sampling_schema_and_retry(self):
        class FakeJudge:
            def __init__(self):
                self.calls = []
                self.resets = 0

            def reset(self):
                self.resets += 1

            def create_chat_completion(self, **kwargs):
                self.calls.append(kwargs)
                if len(self.calls) == 1:
                    return {"choices": [{"message": {"content": "unparseable preamble"}}]}
                return {"choices": [{"message": {"content": '{"score": 9.2, "reason": "Verified."}'} }]}

        wf = WringerFramework(manual_grading=False)
        wf.answer_key = {"P1": "Ref1"}
        judge = FakeJudge()
        scores = wf.grade_responses(
            [
                {"prompt": "P1", "response": "<details><summary>Reasoning</summary>\ncot\n</details>\nAns1"},
                {"prompt": "P2_no_ref", "response": "Ans2"},
            ],
            lvl="lvl1",
            judge_llm=judge,
        )
        self.assertEqual(scores, [9.2, 9.2])
        self.assertEqual(len(judge.calls), 3)
        self.assertEqual(judge.resets, 3)

        c0, c1, c2 = judge.calls
        self.assertEqual(c0["temperature"], 0.0)
        self.assertEqual(c0["top_p"], 1.0)
        self.assertEqual(c0["max_tokens"], JUDGE_MAX_TOKENS)
        self.assertEqual(c0["response_format"], {"type": "json_object", "schema": JUDGE_RESPONSE_SCHEMA})
        self.assertEqual([m["role"] for m in c0["messages"]], ["system", "user"])
        self.assertIn("[REFERENCE]\nRef1", c0["messages"][1]["content"])
        self.assertNotIn("<details>", c0["messages"][1]["content"])

        self.assertEqual(c1["temperature"], 0.1)
        self.assertEqual([m["role"] for m in c1["messages"]], ["system", "user"])
        self.assertNotIn("[REFERENCE]", c2["messages"][1]["content"])

    def test_regrade_report_extracts_responses_with_blank_lines_and_code_blocks(self):
        with tempfile.TemporaryDirectory() as td:
            rep = os.path.join(td, "mock_model_report.md")
            with open(rep, "w", encoding="utf-8") as f:
                f.write(
                    "# Benchmark Report: mock_model\n\n"
                    "- **Total Duration**: 10.0s\n\n"
                    "## lvl1\n"
                    "- **Quality Score**: 5.0/10 (50.0%)\n"
                    "- **Composite Score**: 5.0/10\n"
                    "- **Speed**: Prefill: 50.0 t/s | Decode: 10.0 t/s | Overall: 12.0 t/s\n\n"
                    "### Prompt:\n```text\nwhat is 2+2?\n```\n\n"
                    "**Score:** 5.0/10 | **Speed:** 10.0 t/s decode (12.0 t/s overall) | **Response Time:** 1.0s\n\n"
                    "<details>\n<summary>Reasoning</summary>\n\n```text\nthink\n```\n</details>\n\n"
                    "**Response:**\n```text\nAnswer:\n```python\nprint(4)\n```\n```\n\n"
                    "---\n\n"
                )

            wf = WringerFramework(manual_grading=False)
            captured = []

            def fake_grade(qa_pairs, lvl="", checkpoint=None, judge_llm=None):
                captured.extend(qa_pairs)
                return [10.0 for _ in qa_pairs]

            with patch("benchmarks.wringer.Wringer.REPORT_DIR", td), \
                 patch.object(wf, "grade_responses", side_effect=fake_grade), \
                 patch.object(wf, "compare_high_scores"), \
                 patch.object(wf, "generate_comparison_chart", return_value=""):
                res = wf.regrade_report(rep)

            self.assertEqual(len(captured), 1)
            self.assertEqual(captured[0]["prompt"], "what is 2+2?")
            self.assertIn("print(4)", captured[0]["response"])
            self.assertEqual(res["results"]["lvl1"]["average_score"], 10.0)

    def test_grade_responses_truncates_oversized_prompt_and_regrade_in_place(self):
        class SmallCtxJudge:
            def __init__(self):
                self.seen_lens = []

            def n_ctx(self):
                return 1024

            def reset(self):
                pass

            def create_chat_completion(self, **kwargs):
                self.seen_lens.append(len(kwargs["messages"][1]["content"]))
                return {"choices": [{"message": {"content": '{"score": 8.5, "reason": "Ok."}'}}]}

        wf = WringerFramework(manual_grading=False)
        judge = SmallCtxJudge()
        huge_prompt = "A" * 10000
        scores = wf.grade_responses([{"prompt": huge_prompt, "response": "Short answer."}], lvl="lvl1", judge_llm=judge)
        self.assertEqual(scores, [8.5])
        self.assertLess(judge.seen_lens[0], 5000)

        with tempfile.TemporaryDirectory() as td:
            other_dir = os.path.join(td, "report_dir")
            arch_dir = os.path.join(td, "archive")
            os.makedirs(other_dir, exist_ok=True)
            os.makedirs(arch_dir, exist_ok=True)
            rep = os.path.join(arch_dir, "m_report_mass4_U.md")
            with open(rep, "w", encoding="utf-8") as f:
                f.write(
                    "# Benchmark Report: m_mass4_U\n\n"
                    "- **Total Duration**: 5.0s\n\n"
                    "## lvl1\n"
                    "- **Quality Score**: 5.0/10 (50.0%)\n"
                    "- **Composite Score**: 5.0/10\n"
                    "- **Speed**: Prefill: 50.0 t/s | Decode: 10.0 t/s | Overall: 12.0 t/s\n\n"
                    "### Prompt:\n```text\nP1\n```\n\n"
                    "**Score:** 5.0/10 | **Speed:** 10.0 t/s decode (12.0 t/s overall) | **Response Time:** 1.0s\n\n"
                    "**Response:**\n```text\nAns1\n```\n\n---\n\n"
                )
            with patch("benchmarks.wringer.Wringer.REPORT_DIR", other_dir), \
                 patch.object(wf, "compare_high_scores"), \
                 patch.object(wf, "generate_comparison_chart", return_value="") as mock_chart:
                res = wf.regrade_report(rep, judge_llm=judge, in_place=True)

            self.assertEqual(res["results"]["lvl1"]["average_score"], 8.5)
            self.assertEqual(os.listdir(other_dir), [])
            self.assertIn("8.5/10", open(rep, encoding="utf-8").read())
            self.assertEqual(mock_chart.call_args.kwargs["output_dir"], arch_dir)
            self.assertEqual(mock_chart.call_args.args[2], "m_breakdown_chart_mass4_U.png")

if __name__ == "__main__":
    unittest.main()
