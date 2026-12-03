import gc
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from crucible.pipeline_wizards import _score_answer

RESONANT_BANDS_M = [
    (320.0, 520.0, "RESONANT_420M_ACTIVE"),
    (1650.0, 2250.0, "RESONANT_1.7B_2.1B_COMPACT"),
    (3400.0, 4300.0, "RESONANT_4.2B_MOE"),
]

DIAGNOSTIC_PROMPTS: Dict[str, List[Dict[str, Any]]] = {
    "genshin": [
        {"prompt": "[genshin] Explain Elemental Gauge Theory for Vaporize (Pyro on Hydro vs Hydro on Pyro).", "keywords": ["vaporize", "pyro", "hydro", "gauge", "1.5x", "2x"]},
        {"prompt": "[genshin] How does Dendro + Electro Quicken interact with Aggravate and Spread?", "keywords": ["quicken", "aggravate", "spread", "dendro", "electro"]},
        {"prompt": "[genshin] What does 4-piece Viridescent Venerer shred and how is it triggered?", "keywords": ["swirl", "elemental", "res", "40%", "anemo"]},
        {"prompt": "[genshin] How does Bennett's Elemental Burst buff ATK and what base stats scale it?", "keywords": ["base", "atk", "burst", "hp", "heal"]},
        {"prompt": "[genshin] Explain Energy Funneling in Genshin Impact team rotations.", "keywords": ["particles", "energy", "swap", "active", "recharge"]},
    ],
    "nms": [
        {"prompt": "[nms] How do you acquire and install a Cadmium, Emeril, or Indium Hyperdrive?", "keywords": ["anomaly", "hyperdrive", "cadmium", "emeril", "indium"]},
        {"prompt": "[nms] What is the Vesper Sail on a Solar Starship and what bonuses does it grant?", "keywords": ["vesper", "sail", "pulse", "fuel", "maneuverability"]},
        {"prompt": "[nms] Explain the Awakenings main quest progression to unlock the Space Anomaly.", "keywords": ["awakenings", "hyperdrive", "warp", "anomaly", "nada"]},
        {"prompt": "[nms] How does Oxygen + Chlorine refining multiply Chlorine in a Medium Refiner?", "keywords": ["oxygen", "chlorine", "refiner", "expand", "units"]},
        {"prompt": "[nms] How do you locate a Portal and use 16 Glyphs to travel to specific coordinates?", "keywords": ["monolith", "portal", "glyphs", "charge", "coordinates"]},
    ],
    "division2": [
        {"prompt": "[division2] In The Summit with multiple Directives active, how do you counter Cool Skills and Ragers?", "keywords": ["directives", "cool", "skills", "ragers", "emp"]},
        {"prompt": "[division2] Explain the fastest way to level Expertise using printer filament and weapon proficiency.", "keywords": ["expertise", "filament", "proficiency", "donate", "bench"]},
        {"prompt": "[division2] How do you counter Rogue Agents or Hunters when soloing Heroic Summit floors?", "keywords": ["hunter", "rogue", "emp", "foam", "cover"]},
        {"prompt": "[division2] Explain Striker's Battlegear stack building with ACS-12 and chest/backpack talents.", "keywords": ["striker", "stacks", "acs-12", "chest", "backpack"]},
        {"prompt": "[division2] Emergency triage: surrounded by Rushers and a Black Tusk Warhound, what do you target first?", "keywords": ["rushers", "warhound", "weakpoint", "emp", "cover"]},
    ],
}


def inspect_model_resonance(entry_path: Path) -> Dict[str, Any]:
    """Inspect HF checkpoint or GGUF for tensor-core multiples, resonant bands, and multimodal traits."""
    name_low = entry_path.name.lower()
    is_dir = entry_path.is_dir()
    has_mmproj = is_dir and any("mmproj" in f.name.lower() for f in entry_path.iterdir() if f.is_file())
    is_multimodal = has_mmproj or any(k in name_low for k in ("omni", "vl", "vision", "e2b", "mmproj"))
    is_teacher = "26b" in name_low or "heretic" in name_low

    hidden_size = inter_size = num_heads = num_layers = 0
    est_params_m = 0.0
    cfg_file = (entry_path / "config.json") if is_dir else None
    if cfg_file and cfg_file.exists():
        try:
            cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            tc = cfg.get("text_config") or cfg
            hidden_size = int(tc.get("hidden_size") or 0)
            inter_size = int(tc.get("intermediate_size") or (hidden_size * 4 if hidden_size else 0))
            num_heads = int(tc.get("num_attention_heads") or 0)
            num_layers = int(tc.get("num_hidden_layers") or 0)
            vocab_size = int(tc.get("vocab_size") or 262144)
            is_multimodal = is_multimodal or bool(cfg.get("vision_config") or cfg.get("audio_config"))
            if hidden_size and num_layers:
                embed_m = (vocab_size * hidden_size) / 1e6
                layer_m = num_layers * ((4 * hidden_size * hidden_size) + (3 * hidden_size * inter_size)) / 1e6
                est_params_m = round(embed_m + layer_m, 1)
        except Exception:
            pass

    if est_params_m == 0.0:
        for tag, val in (
            ("270m", 270.0), ("28l", 323.8), ("324m", 324.0), ("420m", 420.0),
            ("1b", 1000.0), ("1.7b", 1730.0), ("2b", 2170.0), ("e2b", 2300.0),
            ("e4b", 4500.0), ("26b", 26000.0), ("30b", 30000.0),
        ):
            if tag in name_low:
                est_params_m = val
                break
        if est_params_m == 0.0 and entry_path.is_file() and entry_path.suffix.lower() == ".gguf":
            est_params_m = round((entry_path.stat().st_size / (1024 * 1024)) * 1.4, 1)

    resonant_band = "OFF_RESONANCE"
    score = 0.0
    for low, high, label in RESONANT_BANDS_M:
        if low <= est_params_m <= high:
            resonant_band = label
            score += 15.0
            break

    tensor_aligned = (hidden_size % 64 == 0 and inter_size % 64 == 0) if hidden_size > 0 else True
    if tensor_aligned:
        score += 5.0
    if is_multimodal and not is_teacher:
        score += 10.0

    est_vram_gb = round((entry_path.stat().st_size / (1024 ** 3)) + 0.25, 2) if entry_path.is_file() else round((est_params_m * 0.55) / 1024.0 + 0.25, 2)

    return {
        "name": entry_path.name,
        "path": str(entry_path),
        "is_dir": is_dir,
        "est_params_m": est_params_m,
        "hidden_size": hidden_size,
        "intermediate_size": inter_size,
        "num_heads": num_heads,
        "num_layers": num_layers,
        "tensor_aligned": tensor_aligned,
        "is_multimodal": is_multimodal,
        "is_teacher": is_teacher,
        "resonant_band": resonant_band,
        "resonance_score": score,
        "est_vram_gb": est_vram_gb,
    }


def scan_resonant_repository(root_dir: str = "S:/LLM") -> List[Dict[str, Any]]:
    """Recursively scan S:/LLM for HF checkpoints and .gguf models."""
    root = Path(root_dir)
    if not root.exists():
        return []
    found: List[Dict[str, Any]] = []
    seen = set()

    def _walk(d: Path, depth: int = 0) -> None:
        if depth > 3 or d.name.startswith("."):
            return
        if (d / "config.json").is_file():
            p_str = str(d.resolve())
            if p_str not in seen:
                seen.add(p_str)
                found.append(inspect_model_resonance(d))
            return
        for child in sorted(d.iterdir()):
            if child.name.startswith("."):
                continue
            if child.is_dir():
                _walk(child, depth + 1)
            elif child.suffix.lower() == ".gguf" and "mmproj" not in child.name.lower():
                p_str = str(child.resolve())
                if p_str not in seen:
                    seen.add(p_str)
                    found.append(inspect_model_resonance(child))

    _walk(root)
    found.sort(key=lambda x: (not x["is_teacher"], x["resonance_score"], -abs(x["est_params_m"] - 1700.0)), reverse=True)
    return found


def run_zero_shot_probe(model_path: str, domains: Optional[List[str]] = None, dry_run: bool = False) -> Dict[str, Any]:
    """Run diagnostic probe (20 prompts scaled across domains) for recall, formatting, tok/s, and VRAM."""
    domains = domains or ["genshin", "nms", "division2"]
    prompts: List[Dict[str, Any]] = []
    for dom in domains:
        base_list = DIAGNOSTIC_PROMPTS.get(dom, [])
        for i in range(max(1, 20 // len(domains))):
            if base_list:
                item = dict(base_list[i % len(base_list)])
                item["domain"] = dom
                prompts.append(item)
    prompts = prompts[:20]

    if dry_run or not str(model_path).lower().endswith(".gguf") or not Path(model_path).exists():
        return {
            "model": model_path,
            "mode": "dry_run",
            "score_20": 12.0,
            "pct": 60.0,
            "tok_per_sec": 95.0,
            "bos_dup_flags": 0,
            "swa_warning": "gemma" in Path(model_path).name.lower(),
            "prompt_count": len(prompts),
        }

    from llama_cpp import Llama
    p = Path(model_path)
    llm = None
    try:
        try:
            llm = Llama(model_path=str(p), n_ctx=2048, n_gpu_layers=-1, verbose=False)
        except Exception:
            from llama_cpp import llama_chat_format
            _orig_j2 = llama_chat_format.Jinja2ChatFormatter
            class _SafeJ2:
                def __init__(self, *a, **kw):
                    pass
                def to_chat_handler(self):
                    return None
            llama_chat_format.Jinja2ChatFormatter = _SafeJ2
            try:
                llm = Llama(model_path=str(p), n_ctx=2048, n_gpu_layers=-1, chat_format="chatml", verbose=False)
            finally:
                llama_chat_format.Jinja2ChatFormatter = _orig_j2

        is_gemma = "gemma" in p.name.lower()
        gen_kw: Dict[str, Any] = (
            {"temperature": 1.0, "top_k": 64, "top_p": 0.95, "min_p": 0.01, "repeat_penalty": 1.0}
            if is_gemma
            else {"temperature": 0.1}
        )

        total_score = 0.0
        total_tokens = 0
        bos_dups = 0
        t0 = time.perf_counter()
        for item in prompts:
            out = llm.create_chat_completion(
                messages=[{"role": "user", "content": item["prompt"]}],
                max_tokens=192,
                **gen_kw,
            )
            txt = str((out.get("choices") or [{}])[0].get("message", {}).get("content") or "")
            if "<bos><bos>" in txt or "<start_of_turn><start_of_turn>" in txt:
                bos_dups += 1
            total_tokens += int((out.get("usage") or {}).get("completion_tokens") or max(1, len(txt.split())))
            if _score_answer(txt, item["keywords"], "") >= 50.0:
                total_score += 1.0
        dt = max(0.01, time.perf_counter() - t0)
        n_p = max(len(prompts), 1)
        return {
            "model": str(p),
            "name": p.name,
            "size_mb": round(p.stat().st_size / (1024 * 1024), 1),
            "mode": "live_gguf",
            "score_20": round(20.0 * total_score / n_p, 1),
            "pct": round(100.0 * total_score / n_p, 1),
            "tok_per_sec": round(total_tokens / dt, 1),
            "bos_dup_flags": bos_dups,
            "prompt_count": len(prompts),
        }
    finally:
        if llm is not None:
            del llm
        gc.collect()
