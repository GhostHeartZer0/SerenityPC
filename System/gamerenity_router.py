import ctypes
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

DISTILL_SYSTEM_PREFIX = "Distill messy player input into compact routing packet (GAME, LANE, FTS, CMD)."

SYSTEM_HARDWARE_PROFILES: Dict[str, Dict[str, Any]] = {
    "sys1_6gb_32gb": {
        "games": ["genshin", "nms", "div2"],
        "hardware": {"vram_gb": 6, "ram_gb": 32, "cpu": "i7-12700KF"},
        "layer1_gpu": {
            "role": "Instruction Distillation Router/Compressor",
            "model_path": "Training Station/GGUForge/moe_light_cand1_4x2/gemma-3.1-420M-GHZdoctored-genshin.Q8_0.gguf",
            "lora_path": "Training Station/GGUForge/distill_420m/distill_router.lora.gguf",
            "lora_scale": 0.85,
            "llama_kwargs": {"n_gpu_layers": -1, "n_ctx": 1024, "flash_attn": True, "type_k": 8, "type_v": 8},
            "metrics": {"format_compliance_pct": 100.0, "hybrid_game_routing_pct": 100.0, "compression_ratio": 3.4, "avg_ms": 346.7, "vram_delta_mb": 1092.0},
        },
        "fts5_db": "Training Station/GGUForge/gamerenity_fts5.db",
        "layer2_cpu": {
            "role": "CPU/RAM Reasoner (Max-Score Cascade Winner)",
            "model_path": "Models/Doctored/gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf",
            "llama_kwargs": {"n_gpu_layers": 0, "n_threads": 10, "n_threads_batch": 16, "n_ctx": 2048, "flash_attn": True, "type_k": 8, "type_v": 8, "use_mmap": True},
            "metrics": {"cascade_all3_pct": 88.9, "clean_all3_pct": 77.8, "per_domain_cascade_pct": {"genshin": 100.0, "nms": 66.7, "division2": 100.0}, "cpu_tok_per_sec": 9.3, "size_mb": 4058.1},
        },
        "layer2_fast_multimodal": {
            "role": "Fast CPU/RAM or GPU-Idle Multimodal Reasoner",
            "model_path": "Training Station/GGUForge/omni_merged/LFM3-Omni-2B-Merged-SLERP.Q4_K_M.gguf",
            "mmproj_path": "Training Station/GGUForge/mmproj-LFM3-Omni-2B-Doctored.F16.gguf",
            "llama_kwargs": {"n_gpu_layers": 0, "n_threads": 10, "n_threads_batch": 16, "n_ctx": 2048, "flash_attn": True, "type_k": 8, "type_v": 8, "use_mmap": True},
            "idle_hybrid_ot": r"blk\.[0-3]\.=CUDA0,exps=CPU",
            "metrics": {"clean_all3_pct": 83.3, "cascade_all3_pct": 72.2, "cpu_tok_per_sec": 28.4, "gpu_tok_per_sec": 85.7, "size_mb": 1048.7},
        },
        "layer2_fast_static_all3": {
            "role": "Fast All-3 Static DARE-TIES Reasoner",
            "model_path": "Training Station/GGUForge/omni_merged/LFM3-1.7B-Cand2-DARE-All3.Q4_K_M.gguf",
            "llama_kwargs": {"n_gpu_layers": 0, "n_threads": 10, "n_threads_batch": 16, "n_ctx": 2048, "flash_attn": True, "type_k": 8, "type_v": 8, "use_mmap": True},
            "metrics": {"clean_all3_pct": 77.8, "cascade_all3_pct": 77.8, "cpu_tok_per_sec": 28.9, "gpu_tok_per_sec": 86.5, "size_mb": 1048.7},
        },
    },
    "sys2_4gb_8gb": {
        "games": ["genshin", "nms"],
        "hardware": {"vram_gb": 4, "ram_gb": 8},
        "primary_unified": {
            "role": "Unified SLERP Omni + FTS5 Hybrid",
            "model_path": "Training Station/GGUForge/omni_merged/LFM3-Omni-2B-Merged-SLERP.Q4_K_M.gguf",
            "mmproj_path": "Training Station/GGUForge/mmproj-LFM3-Omni-2B-Doctored.F16.gguf",
            "fts5_db": "Training Station/GGUForge/gamerenity_fts5.db",
            "llama_kwargs_full_gpu": {"n_gpu_layers": -1, "n_ctx": 2048, "flash_attn": True, "type_k": 8, "type_v": 8, "use_mmap": True},
            "llama_kwargs_partial_split": {"n_gpu_layers": 8, "n_threads": 8, "n_ctx": 2048, "flash_attn": True, "type_k": 8, "type_v": 8, "use_mmap": True},
            "metrics": {"probe_gn_pct": 70.0, "probe_all3_pct": 83.3, "q8kv_gn_pct": 65.0, "full_gpu_tps": 81.1, "full_gpu_vram_mb": 1342.0, "partial_ngl8_tps": 38.0, "partial_ngl8_vram_mb": 722.0, "size_mb": 1048.7},
        },
        "fallback_ultralow_vram": {
            "role": "Ultra-Low-VRAM 420M + Domain LoRA",
            "model_path": "Training Station/GGUForge/moe_light_cand1_4x2/gemma-3.1-420M-GHZdoctored-genshin.Q8_0.gguf",
            "experts": {
                "genshin": "Training Station/GGUForge/moe_light_cand1_4x2/experts/exp0_genshin.lora.gguf",
                "nms": "Training Station/GGUForge/moe_light_cand1_4x2/experts/exp1_nms.lora.gguf",
            },
            "lora_scale": 0.85,
            "metrics": {"clean_gn_pct": 55.0, "tok_per_sec": 103.7, "size_mb": 430.8},
        },
    },
}

GAME_SIGNATURES: Dict[str, Tuple[str, ...]] = {
    "genshin": ("genshin impact", "genshinimpact.exe", "yuanshen.exe"),
    "nms": ("no man's sky", "nms.exe"),
    "div2": ("tom clancy's the division 2", "the division 2", "thedivision2.exe"),
}


def get_foreground_window_title() -> str:
    """Return active Windows foreground window title via user32 (empty on non-Windows)."""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, buf, 512)
        return buf.value or ""
    except Exception:
        return ""


def _running_process_names() -> str:
    try:
        res = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3,
        )
        return res.stdout.lower() if res.returncode == 0 else ""
    except Exception:
        return ""


def detect_running_game(
    window_title: Optional[str] = None,
    process_names: Optional[Iterable[str]] = None,
) -> Optional[str]:
    """Detect active supported game ('genshin', 'nms', 'div2') from window title or processes."""
    title_low = (window_title if window_title is not None else get_foreground_window_title()).lower()
    for game, sigs in GAME_SIGNATURES.items():
        if any(s in title_low for s in sigs):
            return game
    procs = " ".join(p.lower() for p in process_names) if process_names is not None else _running_process_names()
    for game, sigs in GAME_SIGNATURES.items():
        if any(s in procs for s in sigs):
            return game
    return None


_REPO_ROOT = Path(__file__).resolve().parents[1]


def _resolve_repo_path(p_str: str) -> Path:
    p = Path(p_str)
    return p if p.is_absolute() else (_REPO_ROOT / p)


def resolve_game_model(
    game_key: str,
    cfg_path: str = "Training Station/station_config.json",
    gguforge_root: str = "Training Station/GGUForge",
) -> Optional[str]:
    """Resolve forged GGUF path for a game key from station_config overrides or newest GGUForge artifact."""
    key = str(game_key or "").strip().lower()
    if not key:
        return None
    cp = _resolve_repo_path(cfg_path)
    if cp.exists():
        try:
            cfg = json.loads(cp.read_text(encoding="utf-8"))
            mapped = ((cfg.get("models") or {}).get("gamerenity_active_models") or {}).get(key)
            if mapped:
                mp = _resolve_repo_path(str(mapped))
                if mp.exists():
                    return str(mp)
        except Exception:
            pass
    gf = _resolve_repo_path(gguforge_root)
    if not gf.exists():
        return None
    cands = [
        g
        for g in gf.glob(f"dr_zero_{key}_*/cycle_*/*.gguf")
        if not g.name.endswith("_f16.gguf")
    ]
    if not cands:
        return None
    cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return str(cands[0])


def resolve_active_game_model(
    cfg_path: str = "Training Station/station_config.json",
    gguforge_root: str = "Training Station/GGUForge",
) -> Tuple[Optional[str], Optional[str]]:
    """Return (game_key, gguf_path) if a configured game is currently running."""
    game = detect_running_game()
    if not game:
        return None, None
    return game, resolve_game_model(game, cfg_path=cfg_path, gguforge_root=gguforge_root)


_GAME_ALIASES: Dict[str, str] = {
    "genshin": "genshin",
    "genshin_impact": "genshin",
    "genshin-impact": "genshin",
    "nms": "nms",
    "nomanssky": "nms",
    "no_mans_sky": "nms",
    "div2": "div2",
    "division2": "div2",
    "thedivision2": "div2",
    "general": "general",
}

_DOMAIN_KW_HINTS: Dict[str, Tuple[str, ...]] = {
    "genshin": ("genshin", "vaporize", "melt", "quicken", "aggravate", "spread", "viridescent", "swirl", "bennett", "energy funnel", "pyro", "hydro", "dendro", "electro", "abyss"),
    "nms": ("nms", "no man", "hyperdrive", "cadmium", "emeril", "indium", "vesper", "solar starship", "awakenings", "space anomaly", "chlorine", "refiner", "portal", "glyph", "sentinel"),
    "div2": ("div2", "division", "summit", "cool skills", "ragers", "expertise", "filament", "rogue", "hunter", "striker", "acs-12", "warhound", "rusher"),
}


def _infer_game_from_text(text: str) -> str:
    low = text.lower()
    for game, kws in _DOMAIN_KW_HINTS.items():
        if any(k in low for k in kws):
            return game
    return "general"


def parse_distilled_instruction(
    raw_text: str,
    fallback_query: str = "",
    domain_hint: str = "",
) -> Dict[str, str]:
    """Parse Layer 1 GAME/LANE/FTS/CMD distillation output with deterministic fallback."""
    txt = str(raw_text or "").strip()
    gm = re.search(r"(?im)^GAME:\s*([a-z0-9_-]+)", txt)
    lm = re.search(r"(?im)^LANE:\s*([a-z0-9_-]+)", txt)
    fm = re.search(r"(?im)^FTS:\s*(.+)$", txt)
    cm = re.search(r"(?im)^CMD:\s*(.+)$", txt)

    cmd = (cm.group(1).strip() if cm else txt) or str(fallback_query or "").strip()
    raw_game = _GAME_ALIASES.get(gm.group(1).strip().lower(), "") if gm else ""
    hint_norm = _GAME_ALIASES.get(str(domain_hint or "").strip().lower(), "")
    kw_game = _infer_game_from_text(f"{cmd} {fallback_query}")
    if kw_game in ("genshin", "nms", "div2"):
        game = kw_game
    elif raw_game in ("genshin", "nms", "div2"):
        game = raw_game
    elif hint_norm in ("genshin", "nms", "div2"):
        game = hint_norm
    else:
        game = raw_game or "general"

    return {
        "game": game,
        "lane": lm.group(1).strip().lower() if lm else "combat",
        "fts": fm.group(1).strip() if fm else "NONE",
        "cmd": cmd,
    }


def build_layer2_prompt(
    distilled: Dict[str, str],
    fts_hits: Optional[List[Dict[str, str]]] = None,
) -> str:
    """Format compact Layer 2 prompt from distilled packet and optional FTS5 rows."""
    game = str(distilled.get("game") or "general").strip().lower()
    cmd = str(distilled.get("cmd") or "").strip()
    prefix = f"[{game}] " if game and game != "general" else ""
    prompt = f"{prefix}{cmd}".strip()
    if fts_hits:
        refs = [f"- {h.get('response', '').strip()}" for h in fts_hits[:2] if h.get("response")]
        if refs:
            prompt = f"Verified FTS5:\n" + "\n".join(refs) + f"\n\n{prompt}"
    return prompt


def _strip_thoughts(raw_text: str) -> str:
    if not raw_text:
        return ""
    cleaned = re.sub(
        r"(?is)(?:<\|channel\|?>|<channel\|>)\s*(?:thought|analysis|reasoning).*?(?:<\|channel\|?>\s*(?:final|text|assistant)|<channel\|>|</channel\|?>|$)",
        "",
        raw_text,
    )
    cleaned = re.sub(r"(?is)<(?:think|thought|\|thought\|)>.*?(?:</(?:think|thought|\|thought\|)>|$)", "", cleaned)
    try:
        from System.thought_isolation import ThoughtIsolation
        return ThoughtIsolation.strip_control_tags(cleaned)
    except ImportError:
        cleaned = re.sub(r"(?is)</?(?:think|thought|\|thought\|)>", "", cleaned)
        cleaned = re.sub(r"(?is)</?\|?channel\|?>\s*(?:thought|text|final|assistant|analysis|reasoning)?", "", cleaned)
        return cleaned.strip()


def _lookup_fts5(query: str, domain: str, fts_db: Optional[str]) -> List[Dict[str, str]]:
    station_dir = str(Path(__file__).resolve().parents[1] / "Training Station")
    if station_dir not in sys.path:
        sys.path.insert(0, station_dir)
    from crucible.qa_router import query_fts5
    dom = domain if domain in ("genshin", "nms", "div2") else None
    db_p = Path(fts_db) if fts_db else None
    return query_fts5(query, domain=dom, limit=2, db_path=db_p)


def run_cascade_query(
    raw_query: str,
    layer1_llm: Any,
    layer2_llm: Any,
    *,
    domain_hint: str = "",
    fts_db: Optional[str] = None,
    max_tokens_l1: int = 72,
    max_tokens_l2: int = 192,
) -> Dict[str, Any]:
    """Execute 2-layer GPU-distill -> FTS5 -> CPU/RAM-reason cascade query."""
    t1 = time.perf_counter()
    l1_in = f"{DISTILL_SYSTEM_PREFIX}\nInput: {raw_query}"
    l1_out = layer1_llm.create_chat_completion(
        messages=[{"role": "user", "content": l1_in}],
        max_tokens=max_tokens_l1,
        temperature=0.15,
    )
    l1_ms = round((time.perf_counter() - t1) * 1000.0, 1)
    l1_choice = (l1_out.get("choices") or [{}])[0] if isinstance(l1_out, dict) else {}
    l1_msg = l1_choice.get("message") if isinstance(l1_choice, dict) else {}
    l1_raw = str(l1_msg.get("content") or "") if isinstance(l1_msg, dict) else ""
    distilled = parse_distilled_instruction(l1_raw, fallback_query=raw_query, domain_hint=domain_hint)

    fts_hits: List[Dict[str, str]] = []
    fts_q = distilled["fts"]
    if distilled["lane"] == "fts5" or (fts_q and fts_q.upper() != "NONE"):
        fts_hits = _lookup_fts5(fts_q if fts_q.upper() != "NONE" else distilled["cmd"], distilled["game"], fts_db)

    l2_prompt = build_layer2_prompt(distilled, fts_hits=fts_hits)
    t2 = time.perf_counter()
    l2_out = layer2_llm.create_chat_completion(
        messages=[{"role": "user", "content": l2_prompt}],
        max_tokens=max_tokens_l2,
        temperature=0.1,
    )
    l2_dt = max(1e-4, time.perf_counter() - t2)
    l2_ms = round(l2_dt * 1000.0, 1)
    l2_choice = (l2_out.get("choices") or [{}])[0] if isinstance(l2_out, dict) else {}
    l2_msg = l2_choice.get("message") if isinstance(l2_choice, dict) else {}
    l2_raw = str(l2_msg.get("content") or "") if isinstance(l2_msg, dict) else ""
    response = _strip_thoughts(l2_raw)
    comp_toks = int((l2_out.get("usage") or {}).get("completion_tokens") or max(1, len(response.split())))
    comp_ratio = round(len(raw_query.split()) / max(1, len(distilled["cmd"].split())), 2)

    return {
        "distilled": distilled,
        "fts_hits": fts_hits,
        "layer2_prompt": l2_prompt,
        "response": response,
        "l1_ms": l1_ms,
        "l2_ms": l2_ms,
        "l2_tps": round(comp_toks / l2_dt, 1),
        "compression_ratio": comp_ratio,
    }
