import argparse
import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List


def build_layer_plan(num_layers: int, target_layers: int) -> List[int]:
    """Build source layer index list by duplicating middle transformer blocks."""
    if target_layers <= num_layers:
        return list(range(num_layers))
    extra = target_layers - num_layers
    if num_layers >= 18 and num_layers % 6 == 0:
        mid_start, mid_end = 6, num_layers - 6
    else:
        mid_start = max(1, num_layers // 4)
        mid_end = min(num_layers - 1, num_layers - max(1, num_layers // 4))
    mid = list(range(mid_start, mid_end)) or [num_layers // 2]
    dup = [mid[i % len(mid)] for i in range(extra)]
    return list(range(mid_end)) + dup + list(range(mid_end, num_layers))


def upscale_safetensors_depth(
    src_dir: str,
    out_dir: str,
    target_layers: int = 28,
    dup_residual_scale: float = 0.01,
) -> Dict[str, Any]:
    """
    Depth-upscale a HuggingFace safetensors model (e.g., Gemma 3 270M 18L -> 28L ~420M)
    by duplicating middle layers and updating config.json (num_hidden_layers + layer_types).
    """
    from safetensors import safe_open
    from safetensors.torch import save_file

    src = Path(src_dir)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    cfg_path = src / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    orig_layers = int(cfg["num_hidden_layers"])
    plan = build_layer_plan(orig_layers, target_layers)

    sf_files = sorted(src.glob("*.safetensors"))
    if not sf_files:
        raise FileNotFoundError(f"No .safetensors files found in {src}")

    raw_tensors: Dict[str, Any] = {}
    for sf in sf_files:
        with safe_open(str(sf), framework="pt", device="cpu") as f:
            for k in f.keys():
                raw_tensors[k] = f.get_tensor(k)

    layer_re = re.compile(r"^(.+\.layers\.)(\d+)(\..+)$")
    by_layer: Dict[int, List[tuple]] = {}
    new_tensors: Dict[str, Any] = {}
    for k, v in raw_tensors.items():
        m = layer_re.match(k)
        if m:
            idx = int(m.group(2))
            by_layer.setdefault(idx, []).append((m.group(1), m.group(3), v))
        else:
            new_tensors[k] = v

    has_post_norm = any("post_attention_layernorm" in k for k in raw_tensors)
    seen_src = set()
    for new_idx, src_idx in enumerate(plan):
        is_dup = src_idx in seen_src
        seen_src.add(src_idx)
        for prefix, suffix, tensor in by_layer.get(src_idx, []):
            t = tensor.clone()
            if is_dup and has_post_norm:
                if suffix.endswith(("post_attention_layernorm.weight", "post_feedforward_layernorm.weight")):
                    t = ((1.0 + t.float()) * dup_residual_scale - 1.0).to(t.dtype)
            elif is_dup and suffix.endswith(("o_proj.weight", "down_proj.weight", "out_proj.weight", "w2.weight")):
                t = (t.float() * dup_residual_scale).to(t.dtype)
            new_tensors[f"{prefix}{new_idx}{suffix}"] = t

    save_file(new_tensors, str(out / "model.safetensors"), metadata={"format": "pt"})

    new_cfg = dict(cfg)
    new_cfg["num_hidden_layers"] = len(plan)
    if isinstance(cfg.get("layer_types"), list) and len(cfg["layer_types"]) == orig_layers:
        new_cfg["layer_types"] = [cfg["layer_types"][i] for i in plan]
    (out / "config.json").write_text(json.dumps(new_cfg, indent=2), encoding="utf-8")

    for item in src.iterdir():
        if item.is_file() and item.name not in ("config.json", "model.safetensors.index.json") and item.suffix != ".safetensors":
            shutil.copy2(item, out / item.name)

    total_params = sum(t.numel() for t in new_tensors.values())
    return {
        "source": str(src),
        "output": str(out),
        "orig_layers": orig_layers,
        "target_layers": len(plan),
        "approx_params_m": round(total_params / 1e6, 1),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Depth-upscale HF safetensors model")
    p.add_argument("--src", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--layers", type=int, default=28)
    p.add_argument("--dup-scale", type=float, default=0.01)
    args = p.parse_args()
    res = upscale_safetensors_depth(args.src, args.out, target_layers=args.layers, dup_residual_scale=args.dup_scale)
    print(json.dumps(res, indent=2))
