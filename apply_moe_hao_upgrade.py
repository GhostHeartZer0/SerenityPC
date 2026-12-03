#!/usr/bin/env python3
"""
SerenityPC v1.10.0 -> MoE-Aware HAO Upgrade Patcher
---------------------------------------------------
Upgrades MoE memory placement so routed experts stay in System RAM (`exps=CPU`)
while the full non-expert spine (attention, norms, router, embeddings, LM head)
and KV cache stay in VRAM, with automatic support for llama.cpp v1.0.0's
GPU MoE expert cache (`moe_cache_mib` / `moe_cache_cpu_share`) when available.

Usage:
    python apply_moe_hao_upgrade.py                  # patches current directory
    python apply_moe_hao_upgrade.py --root "D:\\SerenityPC"
    python apply_moe_hao_upgrade.py --keep-configs   # skip Users/*/config.json update
"""

import argparse
import json
import os
import py_compile
import shutil
import sys
from pathlib import Path


def _detect_newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _normalize_nl(text: str, nl: str) -> str:
    return text.replace("\r\n", "\n").replace("\n", nl)


def _backup(path: Path) -> None:
    bak = path.with_suffix(path.suffix + ".bak")
    if not bak.exists():
        shutil.copy2(path, bak)


def _replace_once(content: str, old: str, new: str, label: str, already_marker: str) -> tuple[str, str]:
    nl = _detect_newline(content)
    old_n = _normalize_nl(old, nl)
    new_n = _normalize_nl(new, nl)
    if already_marker in content:
        return content, f"SKIP ({label}: already patched)"
    if old_n not in content:
        raise RuntimeError(f"Anchor not found for [{label}]. File may differ from SerenityPC v1.10.0.")
    return content.replace(old_n, new_n, 1), f"OK   ({label})"


def patch_main_py(repo_root: Path) -> list[str]:
    target = repo_root / "main.py"
    if not target.exists():
        raise FileNotFoundError(f"Missing {target}")
    raw = target.read_text(encoding="utf-8", errors="replace")
    notes: list[str] = []

    # 1. calculate_dynamic_gpu_layers(): account for exps=CPU spine footprint + compute moe_cache_mib
    old_calc = """        # 2. Get file footprint (GGUF file size directly maps to model weight RAM usage)
        file_size_bytes = os.path.getsize(model_path)
        model_base_vram_mb = file_size_bytes / (1024 * 1024)  # Convert to MiB
        
        # Calculate the precise weight cost per layer for this specific quant
        vram_per_layer = model_base_vram_mb / total_layers
        
        # 3. Dynamic KV Cache Footprint Estimation (Adjusted for Quantized KV / SWA / Flash Attention)
        # 8-bit/4-bit quantized KV cache and SWA reduce footprint dramatically vs legacy FP16 estimates (~900MB per 48k tokens on q8)
        raw_kv_est = (ctx_size / 49152) * 900.0
        kv_cache_vram_mb = max(250.0, raw_kv_est)

        # 4. Math: Allocate remaining VRAM budget to layers
        available_weight_vram = targeted_reserve_vram_mb - kv_cache_vram_mb
        
        if available_weight_vram <= 0:
            print(f"[WARN] Cache footprint ({kv_cache_vram_mb:.1f}MB) saturates VRAM. Offloading 0 layers.")
            return 0
            
        safe_layers = int(available_weight_vram // vram_per_layer)
        final_layers = max(0, min(total_layers, safe_layers))
        
        print("--- DYNAMIC VRAM REPORT ---")
        print(f"Model Detected:   {os.path.basename(model_path)}")
        if expert_count > 0:
            print(f"Model Type:       Mixture of Experts (MoE)")
            print(f"MoE Router Map:   {expert_used_count}/{expert_count} experts active per token")
        else:
            print(f"Model Type:       Dense")
        print(f"Total Layers:     {total_layers}")
        print(f"File/Weight Size: {model_base_vram_mb:.1f} MiB (~{vram_per_layer:.1f} MiB/layer)")
        print(f"Est. KV Cache:    {kv_cache_vram_mb:.1f} MiB")
        print(f"Action:           Offloading {final_layers}/{total_layers} layers to GPU")
        print("----------------------------")
        
        return final_layers"""

    new_calc = """        # 2. Get file footprint (GGUF file size directly maps to model weight RAM usage)
        file_size_bytes = os.path.getsize(model_path)
        model_base_vram_mb = file_size_bytes / (1024 * 1024)  # Convert to MiB

        hao_preset = str(self.config.get("hao_preset", "Auto") or "Auto")
        fname_l = os.path.basename(model_path).lower()
        is_moe = expert_count > 0 or any(k in fname_l for k in ("a4b", "a3b", "moe", "26b"))
        exps_to_cpu = is_moe and hao_preset in ("exps=CPU", "Auto")

        # When routed experts stay in System RAM, only the non-expert spine
        # (attention, norms, router ffn_gate_inp, embeddings, shared dense, LM head)
        # occupies VRAM (~15-20% of total GGUF size on 128-expert MoE models).
        effective_weight_vram_mb = (model_base_vram_mb * 0.20) if exps_to_cpu else model_base_vram_mb
        vram_per_layer = effective_weight_vram_mb / total_layers

        # 3. Dynamic KV Cache Footprint Estimation (Adjusted for Quantized KV / SWA / Flash Attention)
        # 8-bit/4-bit quantized KV cache and SWA reduce footprint dramatically vs legacy FP16 estimates (~900MB per 48k tokens on q8)
        raw_kv_est = (ctx_size / 49152) * 900.0
        kv_cache_vram_mb = max(250.0, raw_kv_est)

        # 4. Math: Allocate remaining VRAM budget to layers, then leftover to MoE expert cache
        available_weight_vram = targeted_reserve_vram_mb - kv_cache_vram_mb

        if available_weight_vram <= 0:
            self._last_moe_plan = {"is_moe": is_moe, "exps_to_cpu": exps_to_cpu, "moe_cache_mib": 0, "moe_cache_cpu_share": 0.0}
            print(f"[WARN] Cache footprint ({kv_cache_vram_mb:.1f}MB) saturates VRAM. Offloading 0 layers.")
            return 0

        safe_layers = int(available_weight_vram // vram_per_layer)
        final_layers = max(0, min(total_layers, safe_layers))

        leftover_vram_mb = max(0, int(available_weight_vram - (final_layers * vram_per_layer) - 350))
        moe_cache_mib = leftover_vram_mb if (exps_to_cpu and final_layers >= total_layers and leftover_vram_mb >= 256) else 0
        # High CPU miss-share on tight VRAM caches (<= 2 GiB, e.g. 6GB cards), low share on large caches
        moe_cache_cpu_share = 0.90 if moe_cache_mib <= 2048 else 0.15
        self._last_moe_plan = {
            "is_moe": is_moe,
            "exps_to_cpu": exps_to_cpu,
            "moe_cache_mib": moe_cache_mib,
            "moe_cache_cpu_share": moe_cache_cpu_share,
        }

        print("--- DYNAMIC VRAM REPORT ---")
        print(f"Model Detected:   {os.path.basename(model_path)}")
        if is_moe:
            print(f"Model Type:       Mixture of Experts (MoE) | HAO={hao_preset} | Experts->RAM={exps_to_cpu}")
            if expert_count > 0:
                print(f"MoE Router Map:   {expert_used_count}/{expert_count} experts active per token")
        else:
            print(f"Model Type:       Dense")
        print(f"Total Layers:     {total_layers}")
        print(f"File/Weight Size: {model_base_vram_mb:.1f} MiB (VRAM spine est: {effective_weight_vram_mb:.1f} MiB, ~{vram_per_layer:.1f} MiB/layer)")
        print(f"Est. KV Cache:    {kv_cache_vram_mb:.1f} MiB")
        if moe_cache_mib > 0:
            print(f"MoE GPU Cache:    {moe_cache_mib} MiB (cpu_share={moe_cache_cpu_share:.2f}, if supported by wheel)")
        print(f"Action:           Offloading {final_layers}/{total_layers} layers to GPU")
        print("----------------------------")

        return final_layers"""

    raw, msg = _replace_once(raw, old_calc, new_calc, "main.py:calculate_dynamic_gpu_layers", "self._last_moe_plan = {")
    notes.append(msg)

    # 2. VRAM SCOUT: respect exps=CPU / Auto so manual/non-auto offload doesn't cap MoE spine to 8 layers
    old_scout = """                    # [VRAM SCOUT] RATIONALE: Keep mmproj on high-speed VRAM to prevent 90s lag.
                    # Enforce a hard cap even for manual settings if they would cause OOM
                    layer_size_mb = 110 if ("12b" in self.model_path.lower() or "moe" in self.model_path.lower()) else 85"""

    new_scout = """                    # [VRAM SCOUT] RATIONALE: Keep mmproj on high-speed VRAM to prevent 90s lag.
                    # Enforce a hard cap even for manual settings if they would cause OOM
                    _scout_hao = str(self.config.get("hao_preset", "Auto") or "Auto")
                    _scout_path_l = self.model_path.lower()
                    _scout_is_moe = any(k in _scout_path_l for k in ("a4b", "a3b", "moe", "26b"))
                    if _scout_is_moe and _scout_hao in ("exps=CPU", "Auto"):
                        layer_size_mb = 70  # Non-expert spine only (experts pinned to System RAM)
                    else:
                        layer_size_mb = 110 if ("12b" in _scout_path_l or _scout_is_moe) else 85"""

    raw, msg = _replace_once(raw, old_scout, new_scout, "main.py:vram_scout", "_scout_is_moe = any(")
    notes.append(msg)

    # 3. _load_model_worker: Auto MoE override_tensors + safe inspection for llama.cpp v1.0.0 moe_cache_mib
    old_hao = """            hao_preset = self.config.get("hao_preset", "exps=CPU")
            override_tensors = [hao_preset] if hao_preset != "None" else []"""

    new_hao = """            hao_preset = str(self.config.get("hao_preset", "Auto") or "Auto")
            moe_plan = getattr(self, "_last_moe_plan", None) or {}
            is_moe_model = bool(moe_plan.get("is_moe")) or any(
                k in os.path.basename(self.model_path).lower() for k in ("a4b", "a3b", "moe", "26b")
            )
            if hao_preset == "exps=CPU" or (hao_preset == "Auto" and is_moe_model):
                override_tensors = ["exps=CPU"]
            else:
                override_tensors = []

            # Pass llama.cpp v1.0.0 GPU MoE expert cache flags only if supported by installed llama-cpp-python wheel
            if override_tensors and moe_plan.get("moe_cache_mib", 0) > 0:
                try:
                    import inspect as _inspect
                    _llama_params = _inspect.signature(Llama.__init__).parameters
                    if "moe_cache_mib" in _llama_params:
                        params["moe_cache_mib"] = int(moe_plan["moe_cache_mib"])
                    if "moe_cache_cpu_share" in _llama_params:
                        params["moe_cache_cpu_share"] = float(moe_plan.get("moe_cache_cpu_share", 0.90))
                except Exception as _moe_cache_err:
                    print(f"[ENGINE] MoE cache capability check note: {_moe_cache_err}")"""

    raw, msg = _replace_once(raw, old_hao, new_hao, "main.py:hao_override_tensors", "moe_plan = getattr(self, \"_last_moe_plan\"")
    notes.append(msg)

    # 4. Legacy fallback: preserve override_tensors so MoE fallback doesn't OOM VRAM
    old_legacy = """                                logits_all=False,
                                tensor_split=None,
                            )
                            model = Llama(**legacy_kwargs)"""

    new_legacy = """                                logits_all=False,
                                tensor_split=None,
                                override_tensors=override_tensors,
                            )
                            model = Llama(**legacy_kwargs)"""

    raw, msg = _replace_once(raw, old_legacy, new_legacy, "main.py:legacy_fallback_override_tensors", "override_tensors=override_tensors,\n                            )\n                            model = Llama(**legacy_kwargs)")
    notes.append(msg)

    _backup(target)
    target.write_text(raw, encoding="utf-8")
    py_compile.compile(str(target), doraise=True)
    return notes


def patch_settings_ui_py(repo_root: Path) -> list[str]:
    target = repo_root / "System" / "settings_ui.py"
    if not target.exists():
        raise FileNotFoundError(f"Missing {target}")
    raw = target.read_text(encoding="utf-8", errors="replace")
    notes: list[str] = []

    old_guard = """        # MOE / Large Model GUARD: Cap at 8 layers on 6GB VRAM to prevent WDDM Shared System Memory PCIe spill
        if vram_gb < 7 and any(x in path for x in ["26b", "27b", "30b", "31b", "moe"]):
            recommendations[tier] = 8
            continue"""

    new_guard = """        # MOE / Large Model GUARD: With HAO exps=CPU/Auto, offload full attention/router spine (99 layers)
        # while routed experts stay in RAM; only cap to 8 layers when HAO is disabled ("None").
        hao_mode = str(app.config.get("hao_preset", "Auto") or "Auto")
        if vram_gb < 7 and any(x in path for x in ["26b", "27b", "30b", "31b", "moe", "a4b", "a3b"]):
            recommendations[tier] = 99 if hao_mode in ("exps=CPU", "Auto") else 8
            continue"""

    raw, msg = _replace_once(raw, old_guard, new_guard, "settings_ui.py:moe_guard", 'hao_mode = str(app.config.get("hao_preset"')
    notes.append(msg)

    old_var = '''            "hao_var": tk.StringVar(value=app.config.get("hao_preset", "exps=CPU")),'''
    new_var = '''            "hao_var": tk.StringVar(value=app.config.get("hao_preset", "Auto")),'''
    raw, msg = _replace_once(raw, old_var, new_var, "settings_ui.py:hao_var_default", '"hao_var": tk.StringVar(value=app.config.get("hao_preset", "Auto"))')
    notes.append(msg)

    _backup(target)
    target.write_text(raw, encoding="utf-8")
    py_compile.compile(str(target), doraise=True)
    return notes


def patch_settings_tabs_py(repo_root: Path) -> list[str]:
    target = repo_root / "System" / "settings_tabs.py"
    if not target.exists():
        raise FileNotFoundError(f"Missing {target}")
    raw = target.read_text(encoding="utf-8", errors="replace")
    notes: list[str] = []

    old_radio = '''    # 1. HAO Preset
    _make_push_radios(col1, "HAO Preset:", "Hardware Allocation Optimizer MoE strategy.", vars_dict["hao_var"], ["None", "exps=CPU"], width=11)'''

    new_radio = '''    # 1. HAO Preset
    _make_push_radios(
        col1,
        "HAO Preset:",
        "Hardware Allocation Optimizer MoE strategy (Auto pins MoE experts to RAM and keeps attention/router in VRAM).",
        vars_dict["hao_var"],
        ["Auto", "exps=CPU", "None"],
        width=10,
    )'''

    raw, msg = _replace_once(raw, old_radio, new_radio, "settings_tabs.py:hao_radio", '["Auto", "exps=CPU", "None"]')
    notes.append(msg)

    _backup(target)
    target.write_text(raw, encoding="utf-8")
    py_compile.compile(str(target), doraise=True)
    return notes


def patch_user_configs(repo_root: Path) -> list[str]:
    notes: list[str] = []
    candidates = list((repo_root / "Users").glob("*/config.json"))
    sys_cfg = repo_root / "System" / "config.json"
    if sys_cfg.exists():
        candidates.append(sys_cfg)

    for cfg_path in candidates:
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception as exc:
            notes.append(f"WARN ({cfg_path.relative_to(repo_root)}: {exc})")
            continue
        if data.get("hao_preset") == "None":
            _backup(cfg_path)
            data["hao_preset"] = "Auto"
            cfg_path.write_text(json.dumps(data, indent=4), encoding="utf-8")
            notes.append(f"OK   ({cfg_path.relative_to(repo_root)}: hao_preset 'None' -> 'Auto')")
        else:
            notes.append(f"SKIP ({cfg_path.relative_to(repo_root)}: hao_preset={data.get('hao_preset')!r})")
    return notes


def main() -> int:
    parser = argparse.ArgumentParser(description="Upgrade SerenityPC v1.10.0 to MoE-Aware HAO.")
    parser.add_argument("--root", type=Path, default=Path("."), help="Path to SerenityPC v1.10.0 root folder")
    parser.add_argument("--keep-configs", action="store_true", help="Do not update Users/*/config.json hao_preset")
    args = parser.parse_args()

    root = args.root.resolve()
    print(f"Patching SerenityPC at: {root}")
    all_notes: list[str] = []
    all_notes.extend(patch_main_py(root))
    all_notes.extend(patch_settings_ui_py(root))
    all_notes.extend(patch_settings_tabs_py(root))
    if not args.keep_configs:
        all_notes.extend(patch_user_configs(root))

    print("\nSummary:")
    for line in all_notes:
        print(" ", line)
    print("\nAll modified Python files compiled cleanly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())