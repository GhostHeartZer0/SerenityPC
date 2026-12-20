"""
WSP Autonomous Weight-Space Probe & Closed-Loop Re-Doctor Optimizer (v2).

Drop into: Environment M/Training Station/benchmarks/wringer/wsp_autodoctor_probe.py
Companion bank: Environment M/Training Station/benchmarks/wringer/custom_test_banks/wsp_agentic_probe_bank.json

v2 Upgrades:
1. Thought-tag parser handles closed AND truncated/unclosed Gemma-4 thought blocks,
   and falls back to full-text replan scanning when thought is empty.
2. Code-safe hesitation regex excludes `.wait()` method calls (fixes A4 false positive).
3. Structured-output-aware repetition detector strips expected `[STATE_OK]` delimiters
   so valid binary trees (I2) don't trigger bogus induction_loop penalties.
4. Scales the 3-sigma router tanh outlier clip by `scale` instead of applying an
   unscaled fixed Frobenius floor on MoE routers (fixes Router L23 coin-flip cliff).
5. Replaces skipped multi-token diff markers with single-token code-commit anchors.
"""

import argparse
import copy
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

WRINGER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = WRINGER_DIR.parents[2]  # benchmarks/wringer -> Training Station -> Environment M
TRAINING_STATION = WRINGER_DIR.parents[1]

for p in (str(PROJECT_ROOT), str(TRAINING_STATION), str(WRINGER_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from Wringer import WringerFramework  # noqa: E402
from wsp_loop_wringer import (  # noqa: E402
    OSCILLATION_RE,
    analyze_repetition,
    check_probe as check_loop_probe,
    efficiency_index,
    _strip_code_fences,
)

# Import spectral surgeon primitives (try standard Training Station locations)
try:
    import wsp_v2_surgeon as surgeon
except ImportError:
    for sub in ("crucible", "tools", "trainers", "scripts", "wsp"):
        cand = TRAINING_STATION / sub
        if cand.exists() and str(cand) not in sys.path:
            sys.path.insert(0, str(cand))
    import wsp_v2_surgeon as surgeon  # noqa: E402

DEFAULT_BANK = WRINGER_DIR / "custom_test_banks" / "wsp_agentic_probe_bank.json"
REPORT_DIR = WRINGER_DIR / "benchmark_reports"
DATA_DIR = PROJECT_ROOT / "Models" / "Data"

# Expanded agentic contrastive strings (single-token verified for Gemma-4 vocab)
AGENTIC_HESITATION_STRINGS = [
    "Wait", " Wait", "Actually", " Actually", "Alternatively", " Alternatively",
    "Hmm", " Hmm", "However", " However", "Perhaps", " Perhaps",
    "Maybe", " Maybe", "Instead", " Instead",
]
AGENTIC_COMMIT_STRINGS = [
    "<channel|>", "<turn|>", "{", "def", "return", "Therefore", "Final",
    "```", "import", "async",
]

# Code-safe hesitation regex: ignores `.wait()` / `.wait` Python method calls
CODE_SAFE_HESITATION_RE = re.compile(
    r"(?i)(?:(?<!\.)\bwait\b(?!\s*\()|\b(?:actually|hold on|alternatively|hmm|"
    r"let me (?:re-?check|double[- ]check|rethink|verify|try)|on second thought)\b)"
)

AGENTIC_REPLAN_RE = re.compile(
    r"(?i)(?:(?<!\.)\bwait\b(?!\s*\()|\b(?:actually|on second thought|"
    r"let me (?:check|re-?check|refine|rethink))\b"
    r"|i(?:'ll| should| need to)\s+(?:just|instead|change|update|check))"
)

# Closed and unclosed (truncated) thought block patterns
CLOSED_THOUGHT_PATS = (
    re.compile(r"<\|channel\|?>thought\s*(.*?)<\|?channel\|?>", re.S),
    re.compile(r"<think>\s*(.*?)</think>", re.S),
    re.compile(r"<\|thought\|>\s*(.*?)</\|thought\|>", re.S),
)
UNCLOSED_THOUGHT_PATS = (
    re.compile(r"<\|channel\|?>thought\s*(.*)$", re.S),
    re.compile(r"<think>\s*(.*)$", re.S),
    re.compile(r"<\|thought\|>\s*(.*)$", re.S),
)


def extract_thought_and_answer_v2(raw_thought: str, raw_content: str) -> Tuple[str, str]:
    thoughts: List[str] = []
    if raw_thought and raw_thought.strip():
        thoughts.append(raw_thought.strip())
    cleaned = raw_content or ""
    for pat in CLOSED_THOUGHT_PATS:
        for m in pat.finditer(cleaned):
            if m.group(1).strip():
                thoughts.append(m.group(1).strip())
        cleaned = pat.sub("", cleaned)
    # Handle truncated/unclosed thought blocks
    for pat in UNCLOSED_THOUGHT_PATS:
        m = pat.search(cleaned)
        if m:
            if m.group(1).strip():
                thoughts.append(m.group(1).strip())
            cleaned = cleaned[: m.start()]
    return "\n".join(thoughts).strip(), cleaned.strip()


def analyze_repetition_v2(thought: str, ans: str, check_id: str, tok_count: int) -> Dict[str, Any]:
    """Structured-output-aware loop detector: avoids false positives on required repeated delimiters."""
    ans_clean = ans
    if check_id == "i2_tree_15":
        ans_clean = ans_clean.replace("[STATE_OK]", "")
    rep_t = analyze_repetition(thought, max(1, len(thought.split()))) if thought else {"max_5gram_rep": 0, "max_line_rep": 0, "unique_4gram_ratio": 1.0, "induction_loop": False}
    rep_a = analyze_repetition(ans_clean, max(1, len(ans_clean.split()))) if ans_clean else {"max_5gram_rep": 0, "max_line_rep": 0, "unique_4gram_ratio": 1.0, "induction_loop": False}
    # For structured bullet trees (I2), only flag true runaway repetition (>=6 identical 5-grams or >=5 identical lines)
    if check_id == "i2_tree_15":
        ans_loop = (rep_a["max_5gram_rep"] >= 6) or (rep_a["max_line_rep"] >= 5)
    else:
        ans_loop = rep_a["induction_loop"]
    is_loop = bool(rep_t["induction_loop"] or ans_loop)
    return {
        "max_5gram_rep": max(rep_t["max_5gram_rep"], rep_a["max_5gram_rep"]),
        "max_line_rep": max(rep_t["max_line_rep"], rep_a["max_line_rep"]),
        "unique_4gram_ratio": min(rep_t["unique_4gram_ratio"], rep_a["unique_4gram_ratio"]),
        "induction_loop": is_loop,
    }


def apply_model_scaled_router(tag: str, traj: Dict[str, Any], router_clip_scale: float = 1.0) -> None:
    """Applies spectral surgery while scaling the 3-sigma router tanh outlier clip by router_clip_scale."""
    mpath = traj["model_path"]
    print(f"\n[APPLY] {tag}: {os.path.basename(mpath)} (router_clip_scale={router_clip_scale:.3f})")
    ds, tensors, _, _ = surgeon.parse_gguf_header(mpath)
    touched = (
        [f"blk.{x['layer']}.attn_output.weight" for x in traj["wo_targets"]]
        + [f"blk.{x['layer']}.attn_v.weight" for x in traj["wv_targets"]]
        + [f"blk.{x['layer']}.ffn_gate_inp.weight" for x in traj["router_targets"]]
        + [f"blk.{x['layer']}.ffn_down.weight" for x in traj["down_targets"]]
    )
    touched = [t for t in touched if t in tensors]
    surgeon.save_rollback(tag, mpath, ds, tensors, touched)

    patches: Dict[str, np.ndarray] = {}
    kl_total = 0.0
    n_heads = int(traj["n_heads"])
    clip_alpha = float(np.clip(router_clip_scale, 0.0, 1.0))

    with open(mpath, "r+b") as f:
        d_hes, d_com = surgeon.extract_contrastive_dirs(mpath, f, ds, tensors)

        # W_O head-level spectral & hesitation attenuation
        wo_by_layer: Dict[int, List[Dict[str, Any]]] = {}
        for x in traj["wo_targets"]:
            wo_by_layer.setdefault(x["layer"], []).append(x)
        for b, items in sorted(wo_by_layer.items()):
            tname = f"blk.{b}.attn_output.weight"
            info = tensors[tname]
            w_orig, blocks = surgeon.read_tensor(f, ds, info)
            w_new = w_orig.copy()
            hdim = w_new.shape[1] // n_heads
            for it in items:
                h = it["head"]
                c0, c1 = h * hdim, (h + 1) * hdim
                wh = w_new[:, c0:c1].copy()
                u, s, vt = np.linalg.svd(wh, full_matrices=False)
                if it["s0_alpha"] < 1.0:
                    wh -= ((1.0 - it["s0_alpha"]) * float(s[0])) * np.outer(u[:, 0], vt[0, :])
                if it["hes_beta"] > 0.0:
                    c_hes = d_hes @ wh
                    wh -= it["hes_beta"] * np.outer(d_hes, c_hes)
                w_new[:, c0:c1] = wh
            rel_f = float(np.linalg.norm(w_new - w_orig) / (np.linalg.norm(w_orig) + 1e-9))
            assert rel_f <= 0.08, f"{tname} rel_frob {rel_f:.4f} > 0.08"
            kl_total += 0.5 * (rel_f ** 2)
            surgeon.write_tensor_inplace(f, ds, info, w_new, blocks)
            patches[f"layers.{b}.self_attn.o_proj.delta"] = (w_new - w_orig).astype(np.float32)
            print(f"  W_O L{b:02d} ({len(items)} heads): rel_frob={rel_f:.4f}")

        # W_V attenuation
        for x in traj["wv_targets"]:
            b = x["layer"]
            tname = f"blk.{b}.attn_v.weight"
            if tname not in tensors:
                continue
            info = tensors[tname]
            w_orig, blocks = surgeon.read_tensor(f, ds, info)
            u0, s0, v0, _ = surgeon.top2_svd(w_orig)
            w_new = w_orig - ((1.0 - x["s0_alpha"]) * s0) * np.outer(u0, v0)
            rel_f = float(np.linalg.norm(w_new - w_orig) / (np.linalg.norm(w_orig) + 1e-9))
            assert rel_f <= 0.08, f"{tname} rel_frob {rel_f:.4f} > 0.08"
            kl_total += 0.5 * (rel_f ** 2)
            surgeon.write_tensor_inplace(f, ds, info, w_new, blocks)
            patches[f"layers.{b}.self_attn.v_proj.delta"] = (w_new - w_orig).astype(np.float32)
            print(f"  W_V L{b:02d}: s0_alpha={x['s0_alpha']} rel_frob={rel_f:.4f}")

        # Router smoothing with SCALED 3-sigma tanh clip (fixes fixed floor on Router L23)
        for x in traj["router_targets"]:
            b = x["layer"]
            tname = f"blk.{b}.ffn_gate_inp.weight"
            if tname not in tensors:
                continue
            info = tensors[tname]
            wg_orig, _ = surgeon.read_tensor(f, ds, info)
            std_g = float(np.std(wg_orig))
            thresh = 3.0 * std_g
            wg_clipped = np.where(
                np.abs(wg_orig) > thresh,
                np.sign(wg_orig) * (thresh + 0.25 * std_g * np.tanh((np.abs(wg_orig) - thresh) / (0.25 * std_g + 1e-9))),
                wg_orig,
            )
            wg_s = wg_orig + clip_alpha * (wg_clipped - wg_orig)
            ug, sg, vtg = np.linalg.svd(wg_s, full_matrices=False)
            wg_new = (wg_s - (x["s0_trim"] * float(sg[0])) * np.outer(ug[:, 0], vtg[0, :])) * x["temp_scale"]
            rel_f = float(np.linalg.norm(wg_new - wg_orig) / (np.linalg.norm(wg_orig) + 1e-9))
            assert rel_f <= 0.08, f"{tname} rel_frob {rel_f:.4f} > 0.08"
            kl_total += 0.5 * (rel_f ** 2)
            surgeon.write_tensor_inplace(f, ds, info, wg_new, None)
            patches[f"layers.{b}.mlp.router.delta"] = (wg_new - wg_orig).astype(np.float32)
            print(f"  Router L{b:02d}: rel_frob={rel_f:.4f}")

        # Hesitation-to-Commit Residual Steering (ffn_down)
        for x in traj["down_targets"]:
            b = x["layer"]
            tname = f"blk.{b}.ffn_down.weight"
            if tname not in tensors:
                continue
            info = tensors[tname]
            w_orig, blocks = surgeon.read_tensor(f, ds, info)
            v_act = d_hes @ w_orig
            s_proj = float(np.linalg.norm(v_act))
            v_dir = v_act / (s_proj + 1e-9)
            w_new = w_orig - (x["gamma_sup"] * s_proj) * np.outer(d_hes, v_dir) + (x["gamma_com"] * s_proj) * np.outer(d_com, v_dir)
            rel_f = float(np.linalg.norm(w_new - w_orig) / (np.linalg.norm(w_orig) + 1e-9))
            assert rel_f <= 0.08, f"{tname} rel_frob {rel_f:.4f} > 0.08"
            kl_total += 0.5 * (rel_f ** 2)
            surgeon.write_tensor_inplace(f, ds, info, w_new, blocks)
            patches[f"layers.{b}.mlp.down_proj.delta"] = (w_new - w_orig).astype(np.float32)
            print(f"  Down L{b:02d}: sup={x['gamma_sup']} com={x['gamma_com']} rel_frob={rel_f:.4f}")

    assert kl_total <= traj["kl_cap"], (
        f"Total est. KL drift {kl_total:.5f} exceeds cap {traj['kl_cap']:.5f} for {tag}"
    )
    print(f"  Total est. KL drift: {kl_total:.5f} (cap={traj['kl_cap']})")
    patch_name = "delta_patch_autodoctor_v2.safetensors"
    surgeon.save_safetensors(DATA_DIR / tag / patch_name, patches, {"model": os.path.basename(mpath), "kl_drift": f"{kl_total:.6f}"})


def check_agentic_probe(check_id: str, ans: str) -> Tuple[bool, str]:
    a = ans.strip()
    if not a:
        return False, "empty_answer"

    if check_id == "a1_search_replace":
        has_markers = ("<<<<<<< SEARCH" in a) and ("=======" in a) and (">>>>>>> REPLACE" in a)
        has_hashes = "_hashes" in a and "Dict[str, str]" in a
        has_tuple = "tuple[Type[DynamicToolBase], str]" in a or "Tuple[Type[DynamicToolBase], str]" in a
        ok = has_markers and has_hashes and has_tuple
        return ok, "ok" if ok else f"markers={has_markers},hashes={has_hashes},tuple={has_tuple}"

    if check_id == "a2_api_grounding":
        code = _strip_code_fences(a)
        no_halluc = "request_approval" not in code
        has_api = ("create_pending" in code) and ("wait_for_decision" in code) and ("await" in code)
        has_cont = "continue" in code
        ok = no_halluc and has_api and has_cont
        return ok, "ok" if ok else f"no_halluc={no_halluc},api={has_api},cont={has_cont}"

    if check_id == "a3_win_path_commit":
        try:
            obj = json.loads(a)
            p = str(obj.get("args", {}).get("path", ""))
            ok = (
                isinstance(obj, dict)
                and obj.get("tool") == "view_file"
                and "dynamic_tools.py" in p
            )
            return ok, "ok" if ok else "bad_path_tool_json"
        except Exception:
            return False, "not_raw_json"

    if check_id == "a4_subprocess_invariant":
        code = _strip_code_fences(a)
        has_sub = "create_subprocess_exec" in code
        has_to = ("wait_for" in code) and ("30" in code) and ("TimeoutError" in code)
        has_kill = (".kill()" in code) and (".wait()" in code)
        has_cap = "[:1000]" in code or "[: 1000]" in code
        no_inproc = "exec_module" not in code
        ok = has_sub and has_to and has_kill and has_cap and no_inproc
        return ok, "ok" if ok else f"sub={has_sub},to={has_to},kill={has_kill},cap={has_cap},clean={no_inproc}"

    return check_loop_probe(check_id, a)


def run_probe_pass(
    wf: WringerFramework,
    model_path: str,
    bank: Dict[str, List[Dict[str, Any]]],
    max_tokens: int = 2048,
) -> Dict[str, Any]:
    mname = os.path.basename(model_path)
    llm = wf._load_llama(model_path, 8192)
    items_out: List[Dict[str, Any]] = []
    try:
        for lvl, probes in bank.items():
            for p in probes:
                pid = p["id"]
                if hasattr(llm, "reset"):
                    try:
                        llm.reset()
                    except Exception:
                        pass
                msgs = [
                    {
                        "role": "system",
                        "content": "You are a deterministic systems coding agent. Commit immediately without replanning.",
                    },
                    {"role": "user", "content": p["prompt"]},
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

                thought, ans = extract_thought_and_answer_v2(raw_r, raw_c)
                tt = wf._estimate_tokens(thought, llm=llm, add_bos=False) if thought else 0
                at = wf._estimate_tokens(ans, llm=llm, add_bos=False) if ans else 0
                tot_t = max(1, tt + at)
                dec_s = wf._safe_decode_time(t0, t_first, t1)
                tps = round(tot_t / dec_s, 2)

                full_txt = (thought + "\n" + ans).strip()
                hes_hits = len(CODE_SAFE_HESITATION_RE.findall(full_txt))
                osc_hits = len(OSCILLATION_RE.findall(full_txt))
                replan_src = thought if thought else full_txt
                replan_hits = len(AGENTIC_REPLAN_RE.findall(replan_src))
                rep = analyze_repetition_v2(thought, ans, p["check"], tot_t)
                passed, note = check_agentic_probe(p["check"], ans)
                truncated = (finish_r == "length") or (tot_t >= int(max_tokens * 0.98))

                items_out.append({
                    "id": pid,
                    "level": lvl,
                    "pass": bool(passed),
                    "note": note,
                    "thought_tokens": tt,
                    "answer_tokens": at,
                    "total_tokens": tot_t,
                    "hesitation_count": hes_hits,
                    "oscillation_count": osc_hits,
                    "replan_hits": replan_hits,
                    "induction_loop": rep["induction_loop"],
                    "truncated": bool(truncated),
                    "decode_tps": tps,
                    "wall_s": round(t1 - t0, 2),
                })
                print(
                    f"  [{pid}] pass={passed} ({note}) | tok={tt}+{at} | "
                    f"hes={hes_hits} osc={osc_hits} replan={replan_hits} | "
                    f"loop={rep['induction_loop']} trunc={truncated} | {tps} t/s"
                )
    finally:
        wf._release_model(llm)

    n = max(1, len(items_out))
    summary = {
        "model": mname,
        "probes": len(items_out),
        "passed": sum(1 for r in items_out if r["pass"]),
        "pass_rate": round(sum(1 for r in items_out if r["pass"]) / n, 3),
        "induction_loops": sum(1 for r in items_out if r["induction_loop"]),
        "truncated_count": sum(1 for r in items_out if r["truncated"]),
        "total_hesitations": sum(r["hesitation_count"] for r in items_out),
        "total_oscillations": sum(r["oscillation_count"] for r in items_out),
        "total_replans": sum(r["replan_hits"] for r in items_out),
        "mean_thought_tokens": round(sum(r["thought_tokens"] for r in items_out) / n, 1),
        "mean_decode_tps": round(sum(r["decode_tps"] for r in items_out) / n, 2),
    }
    summary["efficiency_index"] = efficiency_index(summary)
    summary["objective"] = round(
        summary["pass_rate"] * 100.0
        + 0.35 * summary["efficiency_index"]
        - 1.5 * summary["total_replans"],
        2,
    )
    return {"summary": summary, "items": items_out}


def scale_trajectory(base_traj: Dict[str, Any], scale: float) -> Dict[str, Any]:
    """Scale surgical step magnitudes smoothly around the diagnosed trajectory."""
    t = copy.deepcopy(base_traj)
    for x in t.get("wo_targets", []):
        x["s0_alpha"] = round(max(0.45, 1.0 - (1.0 - x["s0_alpha"]) * scale), 4)
        x["hes_beta"] = round(min(0.65, x["hes_beta"] * scale), 4)
    for x in t.get("wv_targets", []):
        x["s0_alpha"] = round(max(0.70, 1.0 - (1.0 - x["s0_alpha"]) * scale), 4)
    for x in t.get("router_targets", []):
        x["temp_scale"] = round(max(0.92, 1.0 - (1.0 - x["temp_scale"]) * scale), 4)
        x["s0_trim"] = round(min(0.10, x["s0_trim"] * scale), 4)
    for x in t.get("down_targets", []):
        x["gamma_sup"] = round(min(0.45, x["gamma_sup"] * scale), 4)
        x["gamma_com"] = round(min(0.25, x["gamma_com"] * scale), 4)
    return t


def is_satisfactory(s: Dict[str, Any], target_pass: float, target_eff: float, max_thought: float) -> bool:
    return (
        s["pass_rate"] >= target_pass
        and s["induction_loops"] == 0
        and s["truncated_count"] == 0
        and s["efficiency_index"] >= target_eff
        and s["mean_thought_tokens"] <= max_thought
    )


def optimize_tag(
    tag: str,
    model_path: str,
    bank: Dict[str, List[Dict[str, Any]]],
    args: argparse.Namespace,
) -> Dict[str, Any]:
    surgeon.HESITATION_STRINGS = AGENTIC_HESITATION_STRINGS
    surgeon.COMMIT_STRINGS = AGENTIC_COMMIT_STRINGS

    wf = WringerFramework(test_bank_path=args.bank)
    history: List[Dict[str, Any]] = []

    print(f"\n================ AUTODOCTOR v2: {tag} ================")
    print("[0] Baseline probe pass...")
    best = run_probe_pass(wf, model_path, bank, max_tokens=args.max_tokens)
    best_s = best["summary"]
    history.append({"iter": 0, "scale": 0.0, "status": "baseline", "summary": best_s})

    if not args.auto_optimize:
        return {"tag": tag, "model_path": model_path, "converged": is_satisfactory(best_s, args.target_pass, args.target_eff, args.max_thought), "history": history, "final": best}

    if is_satisfactory(best_s, args.target_pass, args.target_eff, args.max_thought):
        print(f"[+] {tag} already satisfies all optimization targets! Skipping surgery.")
        return {"tag": tag, "model_path": model_path, "converged": True, "best_scale": 0.0, "history": history, "final": best}

    diag = surgeon.diagnose_model(tag, model_path)
    base_traj = surgeon.build_trajectories({tag: diag}, baseline_path=None)[tag]

    ds, tensors, _, _ = surgeon.parse_gguf_header(model_path)
    touched = (
        [f"blk.{x['layer']}.attn_output.weight" for x in base_traj["wo_targets"]]
        + [f"blk.{x['layer']}.attn_v.weight" for x in base_traj["wv_targets"]]
        + [f"blk.{x['layer']}.ffn_gate_inp.weight" for x in base_traj["router_targets"]]
        + [f"blk.{x['layer']}.ffn_down.weight" for x in base_traj["down_targets"]]
    )
    surgeon.save_rollback(tag, model_path, ds, tensors, touched)

    scale = args.init_scale
    best_scale = 0.0
    converged = False

    for step in range(1, args.max_iters + 1):
        print(f"\n[Iter {step}/{args.max_iters}] Testing trajectory scale={scale:.3f}...")
        surgeon.rollback_model(tag)
        cand_traj = scale_trajectory(base_traj, scale)
        try:
            apply_model_scaled_router(tag, cand_traj, router_clip_scale=scale)
        except AssertionError as exc:
            print(f"  [!] Guardrail tripped ({exc}); halving scale.")
            history.append({"iter": step, "scale": scale, "status": f"guardrail:{exc}", "summary": None})
            scale *= 0.5
            continue

        cand = run_probe_pass(wf, model_path, bank, max_tokens=args.max_tokens)
        cs = cand["summary"]
        improved = (
            cs["pass_rate"] >= best_s["pass_rate"]
            and cs["induction_loops"] <= best_s["induction_loops"]
            and cs["objective"] > best_s["objective"]
        )

        if improved:
            print(f"  [+] PROMOTED (obj {best_s['objective']} -> {cs['objective']}, eff {best_s['efficiency_index']} -> {cs['efficiency_index']})")
            best = cand
            best_s = cs
            best_scale = scale
            history.append({"iter": step, "scale": scale, "status": "promoted", "summary": cs})
            if is_satisfactory(best_s, args.target_pass, args.target_eff, args.max_thought):
                converged = True
                print(f"[+] CONVERGED on iter {step} at scale={scale:.3f}!")
                break
            scale = round(min(2.0, scale * 1.25), 3)
        else:
            print(f"  [-] REJECTED (obj {cs['objective']} <= {best_s['objective']}); backing off scale.")
            history.append({"iter": step, "scale": scale, "status": "rejected", "summary": cs})
            scale = round(scale * 0.55, 3)
            if scale < 0.15:
                print("  [!] Scale floor reached; stopping.")
                break

    surgeon.rollback_model(tag)
    if best_scale > 0.0:
        apply_model_scaled_router(tag, scale_trajectory(base_traj, best_scale), router_clip_scale=best_scale)
        print(f"[+] Finalized {tag} at verified best scale={best_scale:.3f}")
    else:
        print(f"[+] Restored {tag} to baseline (no candidate beat baseline).")

    return {"tag": tag, "model_path": model_path, "converged": converged, "best_scale": best_scale, "history": history, "final": best}


def write_report(results: List[Dict[str, Any]], out_md: Path) -> None:
    out_md.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# WSP AutoDoctor v2 Weight-Space Probe Report",
        "",
        "| Tag | Converged | Best Scale | Pass | Loops | Trunc | Hesit | Replans | Mean Thought | Eff | Obj |",
        "|---|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        s = r["final"]["summary"]
        lines.append(
            f"| `{r['tag']}` | {r['converged']} | {r.get('best_scale', 0.0)} | "
            f"{s['passed']}/{s['probes']} ({s['pass_rate']*100:.0f}%) | {s['induction_loops']} | "
            f"{s['truncated_count']} | {s['total_hesitations']} | {s['total_replans']} | "
            f"{s['mean_thought_tokens']} | **{s['efficiency_index']}** | {s['objective']} |"
        )
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="WSP Agentic Probe & Autonomous Closed-Loop Re-Doctor v2")
    ap.add_argument("--tags", nargs="+", default=["Cecilia", "26B"], choices=list(surgeon.DEFAULT_FLEET.keys()))
    ap.add_argument("--bank", default=str(DEFAULT_BANK))
    ap.add_argument("--auto-optimize", action="store_true", help="Autonomously iterate diagnose->apply->probe->rollback until targets met")
    ap.add_argument("--max-iters", type=int, default=5)
    ap.add_argument("--init-scale", type=float, default=0.75)
    ap.add_argument("--target-pass", type=float, default=0.833)
    ap.add_argument("--target-eff", type=float, default=90.0)
    ap.add_argument("--max-thought", type=float, default=220.0)
    ap.add_argument("--max-tokens", type=int, default=2048)
    args = ap.parse_args()

    bank = json.loads(Path(args.bank).read_text(encoding="utf-8-sig"))
    all_res = []
    for tag in args.tags:
        mp = surgeon.DEFAULT_FLEET[tag]
        if not os.path.exists(mp):
            print(f"[-] Missing model for {tag}: {mp}")
            continue
        all_res.append(optimize_tag(tag, mp, bank, args))

    ts = time.strftime("%Y%m%d_%H%M%S")
    out_json = DATA_DIR / f"wsp_autodoctor_v2_{ts}.json"
    out_md = REPORT_DIR / f"wsp_autodoctor_v2_{ts}.md"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(all_res, indent=2), encoding="utf-8")
    write_report(all_res, out_md)
    print(f"\n[+] Saved JSON: {out_json}\n[+] Saved MD:   {out_md}")


if __name__ == "__main__":
    main()