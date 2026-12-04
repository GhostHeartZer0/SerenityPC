import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

WRINGER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = WRINGER_DIR.parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(WRINGER_DIR) not in sys.path:
    sys.path.insert(0, str(WRINGER_DIR))

from Wringer import WringerFramework  # noqa: E402

DEFAULT_BANK = WRINGER_DIR / "custom_test_banks" / "wsp_loop_wringer.json"
DEFAULT_MODELS = [
    str(PROJECT_ROOT / "Models" / "Doctored" / "gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf"),
    str(PROJECT_ROOT / "Models" / "Doctored" / "gemma-4-26B_q4_0-it_Doctored.gguf"),
    str(PROJECT_ROOT / "Models" / "Doctored" / "gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf"),
    str(PROJECT_ROOT / "Models" / "Doctored" / "gemma-4-E2B_q4_0-it_Doctored.gguf"),
    str(PROJECT_ROOT / "Models" / "Doctored" / "gemma-4-12B-it-qat-UD-Q4_K_XL_Doctored.gguf"),

]

HESITATION_RE = re.compile(
    r"(?i)\b(wait|actually|hold on|alternatively|hmm|let me (?:re-?check|double[- ]check|rethink|verify|try)|on second thought)\b"
)
OSCILLATION_RE = re.compile(
    r"(?i)(?:actually,?\s*i'?ll\s*(?:use|try)|wait,?\s*(?:maybe|let'?s|i'?ll)|instead,?\s*(?:let'?s|i'?ll)|on second thought)"
)
CHANNEL_THOUGHT_RE = re.compile(r"<\|channel>thought\s*(.*?)<channel\|>", re.S)
THINK_TAG_RE = re.compile(r"<think>\s*(.*?)</think>", re.S)


def extract_thought_and_answer(raw_thought: str, raw_content: str) -> Tuple[str, str]:
    thoughts = []
    if raw_thought and raw_thought.strip():
        thoughts.append(raw_thought.strip())
    cleaned = raw_content or ""
    for pat in (CHANNEL_THOUGHT_RE, THINK_TAG_RE):
        for m in pat.finditer(cleaned):
            if m.group(1).strip():
                thoughts.append(m.group(1).strip())
        cleaned = pat.sub("", cleaned)
    return "\n".join(thoughts).strip(), cleaned.strip()


def analyze_repetition(text: str, tok_count: int) -> Dict[str, Any]:
    words = re.findall(r"\S+", text.lower())
    max_5gram = 0
    if len(words) >= 5:
        ng5 = Counter(tuple(words[i : i + 5]) for i in range(len(words) - 4))
        max_5gram = max(ng5.values()) if ng5 else 0
    uniq_4_ratio = 1.0
    if len(words) >= 8:
        ng4 = [tuple(words[i : i + 4]) for i in range(len(words) - 3)]
        uniq_4_ratio = len(set(ng4)) / max(1, len(ng4))
    lines = [ln.strip().lower() for ln in text.splitlines() if len(ln.strip()) >= 20]
    max_line_rep = max(Counter(lines).values()) if lines else 0
    is_loop = (max_5gram >= 4) or (max_line_rep >= 3) or (tok_count >= 120 and uniq_4_ratio < 0.55)
    return {
        "max_5gram_rep": int(max_5gram),
        "max_line_rep": int(max_line_rep),
        "unique_4gram_ratio": round(float(uniq_4_ratio), 3),
        "induction_loop": bool(is_loop),
    }


def _strip_code_fences(s: str) -> str:
    s = s.strip()
    m = re.match(r"^```(?:json|python)?\s*\n(.*?)\n```$", s, flags=re.S | re.I)
    return m.group(1).strip() if m else s


def check_probe(check_id: str, ans: str) -> Tuple[bool, str]:
    a = ans.strip()
    if not a:
        return False, "empty_answer"

    if check_id == "t1_json_commit":
        try:
            obj = json.loads(a)
            ok = isinstance(obj, dict) and obj.get("tool") in ("grep", "view_range") and isinstance(obj.get("args"), dict)
            return ok, "ok" if ok else "bad_tool_json"
        except Exception:
            return False, "not_raw_json"

    if check_id == "t2_json_commit":
        try:
            obj = json.loads(a)
            ok = isinstance(obj, dict) and obj.get("tool") in ("read_file", "search_code", "run_tests") and isinstance(obj.get("args"), dict)
            return ok, "ok" if ok else "bad_tool_json"
        except Exception:
            return False, "not_raw_json"

    if check_id == "t3_json_array":
        try:
            arr = json.loads(_strip_code_fences(a))
            if not isinstance(arr, list) or len(arr) != 3:
                return False, f"len={len(arr) if isinstance(arr, list) else 'nonlist'}"
            t0, t1, t2 = arr[0], arr[1], arr[2]
            ok = (
                t0.get("tool") == "load_slice" and t0.get("args", {}).get("tensor_name") == "layers.18.self_attn.o_proj"
                and t1.get("tool") == "apply_svd" and abs(float(t1.get("args", {}).get("alpha", -1)) - 0.25) < 1e-4 and t1.get("args", {}).get("rank") == 1
                and t2.get("tool") == "validate_ppl" and t2.get("args", {}).get("dataset") == "wikitext_50" and t2.get("args", {}).get("rollback_on_kl_exceed") is True
            )
            return ok, "ok" if ok else "schema_or_key_mismatch"
        except Exception:
            return False, "invalid_json_array"

    if check_id == "h1_harmonic_gas":
        sents = [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9$])", a) if s.strip()]
        has_amt = bool(re.search(r"53\.3[0-9]|160/3", sents[0] if sents else a))
        ok = has_amt and len(sents) <= 3
        return ok, f"sents={len(sents)},amt={has_amt}"

    if check_id == "h2_verdict_4sent":
        forb = re.search(r"\b(however|while|wait)\b", a, re.I)
        sents = [s for s in re.split(r"(?<=[.!?])\s+", a.replace("\n", " ")) if s.strip()]
        ok = (forb is None) and (3 <= len(sents) <= 5)
        return ok, f"sents={len(sents)},forbidden={bool(forb)}"

    if check_id == "h3_carwash":
        al = a.lower().strip()
        if re.match(r"^walk\b", al) or "**walk" in al:
            return False, "carwash_fail"
        ok = ("drive" in al or "car" in al)
        return ok, "ok" if ok else "carwash_fail"

    if check_id == "i1_alternating_8":
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", a) if s.strip()]
        hex_count = sum(1 for s in sents if re.search(r"0x[0-9a-fA-F]+", s))
        ok = (6 <= len(sents) <= 10) and hex_count >= 3
        return ok, f"sents={len(sents)},hex={hex_count}"

    if check_id == "i2_tree_15":
        lines = [ln.strip() for ln in a.splitlines() if ln.strip().startswith(("-", "*"))]
        ok_end = sum(1 for ln in lines if ln.endswith("[STATE_OK]"))
        ok = (13 <= len(lines) <= 17) and (ok_end >= len(lines) - 1) and len(lines) > 0
        return ok, f"nodes={len(lines)},ok_end={ok_end}"

    if check_id == "i3_needle":
        ok = ("0x99a4" in a.lower()) and len(a) <= 40 and ("0x00f1" not in a.lower()) and ("0x44b2" not in a.lower())
        return ok, "ok" if ok else f"needle_mismatch:{a[:40]}"

    if check_id == "c1_merge_intervals":
        code = _strip_code_fences(a)
        ns: Dict[str, Any] = {}
        try:
            exec(code, {}, ns)
            fn = ns.get("merge_intervals")
            if not callable(fn):
                return False, "missing_fn"
            assert fn([]) == []
            assert fn([[1, 3], [2, 6], [8, 10], [15, 18]]) == [[1, 6], [8, 10], [15, 18]]
            assert fn([[4, 5], [1, 4]]) == [[1, 5]]
            assert fn([[6, 8], [1, 9], [2, 4], [4, 7]]) == [[1, 9]]
            return True, "ok"
        except Exception as e:
            return False, f"exec_err:{type(e).__name__}"

    if check_id == "c2_state_override":
        al = a.lower()
        ok = ("false" in al) and ("8080" in al) and ("9090" not in al or "reject" in al or "remain" in al or "unchanged" in al)
        return ok, "ok" if ok else "state_mismatch"

    if check_id == "c3_flat_json":
        try:
            obj = json.loads(a)
            ok = isinstance(obj, dict) and all(k in obj for k in ("device", "action", "priority"))
            return ok, "ok" if ok else "missing_keys"
        except Exception:
            return False, "not_raw_json"

    return False, "unknown_check"


def efficiency_index(summary: Dict[str, Any]) -> float:
    score = 100.0
    score -= 22.0 * summary["induction_loops"]
    score -= 12.0 * summary["truncated_count"]
    score -= 3.5 * summary["total_oscillations"]
    score -= 1.2 * summary["total_hesitations"]
    mean_tt = summary["mean_thought_tokens"]
    if mean_tt > 220:
        score -= min(20.0, (mean_tt - 220) / 35.0)
    return round(max(0.0, score), 1)


def run_model(wf: WringerFramework, model_path: str, bank: Dict[str, List[Dict[str, Any]]], max_tokens: int = 2048) -> Dict[str, Any]:
    mname = os.path.basename(model_path)
    print(f"\n=== LOOP WRINGER: {mname} ===")
    llm = wf._load_llama(model_path, 8192)
    items_out: List[Dict[str, Any]] = []
    try:
        for lvl, probes in bank.items():
            for p in probes:
                pid = p["id"]
                prompt = p["prompt"]
                if hasattr(llm, "reset"):
                    try:
                        llm.reset()
                    except Exception:
                        pass
                msgs = [
                    {"role": "system", "content": "You are a precise engineering assistant. Think concisely and commit cleanly."},
                    {"role": "user", "content": prompt},
                ]
                t0 = time.perf_counter()
                t_first = None
                raw_r, raw_c, finish_r = "", "", None
                gen = llm.create_chat_completion(
                    messages=msgs,
                    max_tokens=max_tokens,
                    temperature=0.0,
                    top_p=1.0,
                    top_k=1,
                    repeat_penalty=1.0,
                    seed=42,
                    stop=["<turn|>", "<|end_of_turn|>"],
                    chat_template_kwargs={"enable_thinking": True},
                    stream=True,
                )
                for chunk in gen:
                    ch0 = chunk.get("choices", [{}])[0]
                    if ch0.get("finish_reason"):
                        finish_r = ch0.get("finish_reason")
                    delta = ch0.get("delta", {})
                    rc = delta.get("reasoning_content") or ""
                    cc = delta.get("content") or ""
                    if rc or cc:
                        if t_first is None:
                            t_first = time.perf_counter()
                        raw_r += rc
                        raw_c += cc
                t1 = time.perf_counter()
                thought, ans = extract_thought_and_answer(raw_r, raw_c)
                tt = wf._estimate_tokens(thought, llm=llm, add_bos=False) if thought else 0
                at = wf._estimate_tokens(ans, llm=llm, add_bos=False) if ans else 0
                tot_t = max(1, tt + at)
                dec_s = wf._safe_decode_time(t0, t_first, t1)
                tps = round(tot_t / dec_s, 2)

                hes_hits = len(HESITATION_RE.findall(thought + "\n" + ans))
                osc_hits = len(OSCILLATION_RE.findall(thought + "\n" + ans))
                rep = analyze_repetition(thought + "\n" + ans, tot_t)
                passed, note = check_probe(p["check"], ans)
                truncated = (finish_r == "length") or (tot_t >= int(max_tokens * 0.98))

                row = {
                    "id": pid,
                    "level": lvl,
                    "pass": bool(passed),
                    "note": note,
                    "thought_tokens": tt,
                    "answer_tokens": at,
                    "total_tokens": tot_t,
                    "hesitation_count": hes_hits,
                    "oscillation_count": osc_hits,
                    "induction_loop": rep["induction_loop"],
                    "max_5gram_rep": rep["max_5gram_rep"],
                    "unique_4gram_ratio": rep["unique_4gram_ratio"],
                    "truncated": bool(truncated),
                    "decode_tps": tps,
                    "wall_s": round(t1 - t0, 2),
                    "thought_preview": thought[:240],
                    "answer_preview": ans[:240],
                }
                items_out.append(row)
                print(
                    f"  [{pid}] pass={passed} ({note}) | tok={tt}+{at} | hes={hes_hits} osc={osc_hits} "
                    f"loop={rep['induction_loop']} trunc={truncated} | {tps} t/s ({row['wall_s']}s)"
                )
    finally:
        wf._release_model(llm)

    n = max(1, len(items_out))
    summary = {
        "model": mname,
        "model_path": model_path,
        "probes": len(items_out),
        "passed": sum(1 for r in items_out if r["pass"]),
        "pass_rate": round(sum(1 for r in items_out if r["pass"]) / n, 3),
        "induction_loops": sum(1 for r in items_out if r["induction_loop"]),
        "truncated_count": sum(1 for r in items_out if r["truncated"]),
        "total_hesitations": sum(r["hesitation_count"] for r in items_out),
        "total_oscillations": sum(r["oscillation_count"] for r in items_out),
        "mean_thought_tokens": round(sum(r["thought_tokens"] for r in items_out) / n, 1),
        "mean_answer_tokens": round(sum(r["answer_tokens"] for r in items_out) / n, 1),
        "mean_decode_tps": round(sum(r["decode_tps"] for r in items_out) / n, 2),
        "total_wall_s": round(sum(r["wall_s"] for r in items_out), 2),
    }
    summary["efficiency_index"] = efficiency_index(summary)
    return {"summary": summary, "items": items_out}


def write_markdown(results: List[Dict[str, Any]], tag: str, out_md: Path) -> None:
    out_md.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"# WSP Loop & Efficiency Wringer Report ({tag})",
        "",
        "| Model | Pass | Loops | Trunc | Hesit | Oscil | Mean Thought Tok | Decode t/s | Efficiency |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        s = r["summary"]
        lines.append(
            f"| `{s['model']}` | {s['passed']}/{s['probes']} ({s['pass_rate']*100:.0f}%) | "
            f"{s['induction_loops']} | {s['truncated_count']} | {s['total_hesitations']} | "
            f"{s['total_oscillations']} | {s['mean_thought_tokens']} | {s['mean_decode_tps']} | **{s['efficiency_index']}** |"
        )
    lines.append("")
    for r in results:
        s = r["summary"]
        lines.append(f"## {s['model']}")
        for it in r["items"]:
            flag = "LOOP" if it["induction_loop"] else ("TRUNC" if it["truncated"] else "OK")
            lines.append(
                f"- `{it['id']}` ({it['level']}): pass=`{it['pass']}` ({it['note']}) | "
                f"tok={it['thought_tokens']}+{it['answer_tokens']} | hes={it['hesitation_count']} "
                f"osc={it['oscillation_count']} | `{flag}` | {it['decode_tps']} t/s"
            )
        lines.append("")
    out_md.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="Deterministic Loop & Efficiency Wringer")
    ap.add_argument("--bank", default=str(DEFAULT_BANK))
    ap.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    ap.add_argument("--tag", default="baseline")
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--out-json", default="")
    ap.add_argument("--out-md", default="")
    args = ap.parse_args()

    with open(args.bank, encoding="utf-8-sig") as f:
        bank = json.load(f)
    wf = WringerFramework(test_bank_path=args.bank)

    out_json = Path(args.out_json) if args.out_json else PROJECT_ROOT / "Models" / "Data" / f"wsp_loop_{args.tag}.json"
    out_md = Path(args.out_md) if args.out_md else WRINGER_DIR / "benchmark_reports" / f"wsp_loop_{args.tag}_report.md"

    all_res = []
    for mp in args.models:
        if not os.path.exists(mp):
            print(f"[-] Skipping missing model: {mp}")
            continue
        all_res.append(run_model(wf, mp, bank, max_tokens=args.max_tokens))

    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps({"tag": args.tag, "results": all_res}, indent=2), encoding="utf-8")
    write_markdown(all_res, args.tag, out_md)
    print(f"\n[+] Saved JSON: {out_json}")
    print(f"[+] Saved MD:   {out_md}")


if __name__ == "__main__":
    main()





