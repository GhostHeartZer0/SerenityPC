import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


class GgufForge:
    """
    Manages model cloning to GGUForge, LoRA merging, GGUF conversion,
    quantization, and LiteRT-LM export inside the Unsloth / llama.cpp toolchain.
    """

    def __init__(self, config_path: Optional[str] = None):
        cfg_path = config_path or "Training Station/station_config.json"
        self.config: Dict[str, Any] = {}
        if os.path.exists(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    self.config = json.load(f)
            except Exception:
                pass
        self.runtimes = self.config.get("runtimes", {})
        self._subproc_kw: Dict[str, Any] = {
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
        }

    def clone_model_to_gguforge(self, src_path: str, run_name: str, gguforge_root: Optional[str] = None) -> str:
        """Copies a model file or HF directory into Training Station/GGUForge/<run_name>/."""
        src = Path(src_path)
        if not src.exists():
            raise FileNotFoundError(f"Source model not found: {src_path}")
        root = Path(gguforge_root) if gguforge_root else Path(__file__).resolve().parents[1] / "GGUForge"
        safe_run = "".join(c if c.isalnum() or c in "-_." else "_" for c in (run_name or "run")).strip("_") or "run"
        dest_dir = root / safe_run / "model_copy"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / src.name
        print(f"[*] Cloning model to GGUForge: {src} -> {dest}")
        if src.is_dir():
            shutil.copytree(src, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dest)
        print(f"[+] Model copy ready: {dest}")
        return str(dest)

    def forge_lora_gguf(self, adapter_dir: str, output_path: str, base_model: Optional[str] = None) -> bool:
        """Converts PyTorch/PEFT adapter weights into a standalone .lora.gguf file."""
        convert_script = self.runtimes.get("convert_lora_to_gguf")
        unsloth_py = self.runtimes.get("unsloth_python") or sys.executable

        if not convert_script or not os.path.exists(convert_script):
            print(f"[-] convert_lora_to_gguf.py not found at: {convert_script}")
            return False

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        cmd = [unsloth_py, convert_script, adapter_dir, "--outfile", output_path]
        if base_model and os.path.isdir(base_model):
            cmd.extend(["--base", base_model])
        print(f"[*] Running GGUF LoRA forge: {' '.join(cmd)}")
        try:
            res = subprocess.run(cmd, **self._subproc_kw)
            if res.returncode == 0 and os.path.exists(output_path):
                print(f"[+] Successfully forged LoRA cartridge: {output_path}")
                return True
            print(f"[-] Forge failed: {(res.stderr or res.stdout)[-800:]}")
            return False
        except Exception as e:
            print(f"[-] Forge execution error: {e}")
            return False

    def convert_hf_to_gguf(self, hf_dir: str, output_gguf: str, outtype: str = "f16", mmproj: bool = False) -> bool:
        """Converts a HuggingFace/safetensors directory to GGUF (or mmproj GGUF) via convert_hf_to_gguf.py."""
        convert_script = self.runtimes.get("convert_hf_to_gguf")
        unsloth_py = self.runtimes.get("unsloth_python") or sys.executable
        if not convert_script or not os.path.exists(convert_script):
            print(f"[-] convert_hf_to_gguf.py not found at: {convert_script}")
            return False
        os.makedirs(os.path.dirname(os.path.abspath(output_gguf)), exist_ok=True)
        cmd = [unsloth_py, convert_script, hf_dir, "--outfile", output_gguf, "--outtype", outtype.lower()]
        if mmproj:
            cmd.append("--mmproj")
        print(f"[*] Running HF -> GGUF: {' '.join(cmd)}")
        try:
            res = subprocess.run(cmd, **self._subproc_kw)
            if res.returncode == 0 and os.path.exists(output_gguf):
                print(f"[+] Converted GGUF: {output_gguf}")
                return True
            print(f"[-] HF -> GGUF failed: {(res.stderr or res.stdout)[-800:]}")
            return False
        except Exception as e:
            print(f"[-] HF -> GGUF error: {e}")
            return False

    def quantize_gguf(self, input_gguf: str, output_gguf: str, quant_type: str = "Q4_K_M") -> bool:
        """Quantizes a GGUF model via llama-quantize.exe."""
        quant_exe = self.runtimes.get("llama_quantize")
        if not quant_exe or not os.path.exists(quant_exe):
            print(f"[-] llama-quantize.exe not found at: {quant_exe}")
            return False
        os.makedirs(os.path.dirname(os.path.abspath(output_gguf)), exist_ok=True)
        cmd = [quant_exe, input_gguf, output_gguf, quant_type.upper()]
        print(f"[*] Running llama-quantize: {' '.join(cmd)}")
        try:
            res = subprocess.run(cmd, **self._subproc_kw)
            if res.returncode == 0 and os.path.exists(output_gguf):
                print(f"[+] Quantized GGUF ({quant_type}): {output_gguf}")
                return True
            print(f"[-] Quantize failed: {(res.stderr or res.stdout)[-800:]}")
            return False
        except Exception as e:
            print(f"[-] Quantize error: {e}")
            return False

    def _forge_hf_dir_to_gguf(self, hf_dir: Path, out_path: Path, quant_type: str, outtype: str) -> Optional[str]:
        need_quant = quant_type.upper() not in ("F16", "BF16", "F32")
        f16_gguf = out_path.parent / f"{out_path.stem}_f16.gguf"
        conv_target = str(f16_gguf if need_quant else out_path)
        if not self.convert_hf_to_gguf(str(hf_dir), conv_target, outtype=outtype):
            return "convert_failed"
        if need_quant:
            if not self.quantize_gguf(conv_target, str(out_path), quant_type=quant_type):
                return "quantize_failed"
            if os.path.exists(conv_target):
                os.remove(conv_target)
        return None

    @staticmethod
    def is_420m_upscale(base_hf_dir: str) -> bool:
        """Detects 45L/48L Gemma-3 420M depth-upscaled checkpoints that must NEVER be merge_and_unload()-ed."""
        low = str(base_hf_dir or "").lower()
        if "420m" in low:
            return True
        cfg_p = Path(base_hf_dir) / "config.json"
        if cfg_p.is_file():
            try:
                cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
                if "gemma3" in str(cfg.get("model_type", "")).lower() and int(cfg.get("num_hidden_layers", 0) or 0) in (45, 48) and int(cfg.get("hidden_size", 0) or 0) == 640:
                    return True
            except Exception:
                pass
        return False

    def merge_and_forge(
        self,
        base_hf_dir: str,
        adapter_dir: str,
        output_gguf: str,
        quant_type: str = "Q4_K_M",
        outtype: str = "f16",
        export_mmproj: bool = False,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Merges PEFT adapter into base HF model, converts to GGUF, and quantizes."""
        if self.is_420m_upscale(base_hf_dir):
            raise ValueError(
                "Hard Rule for 420M: Do NOT run merge_and_unload() on the 45L/48L Gemma-3 upscale. "
                "Export standalone .lora.gguf with forge_lora_gguf(..., save_layernorms=False) instead."
            )
        out_path = Path(output_gguf)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        merged_dir = out_path.parent / "merged_hf"

        manifest = {
            "base_hf_dir": base_hf_dir,
            "adapter_dir": adapter_dir,
            "merged_dir": str(merged_dir),
            "output_gguf": str(out_path),
            "quant_type": quant_type,
            "outtype": outtype,
            "dry_run": dry_run,
            "status": "dry_run" if dry_run else "running",
        }
        if dry_run:
            manifest_file = out_path.with_suffix(".forge_manifest.json")
            manifest_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            print(f"[+] Dry-run forge manifest saved: {manifest_file}")
            return manifest

        unsloth_py = self.runtimes.get("unsloth_python") or sys.executable
        station_root = str(Path(__file__).resolve().parent.parent)
        merge_code = """
import os, shutil, sys, torch
sys.path.insert(0, sys.argv[4])
try:
    import peft.import_utils as _piu, peft.tuners.lora.torchao as _ptao
    _piu._torchao_available = False
    _ptao.is_torchao_available = lambda: False
except Exception:
    pass
from transformers import AutoTokenizer
from peft import PeftModel
from trainers.dense_qlora_grpo import resolve_hf_model_class
base, adp, out = sys.argv[1], sys.argv[2], sys.argv[3]
cls = resolve_hf_model_class(base)
tok = AutoTokenizer.from_pretrained(base, trust_remote_code=True)
m = cls.from_pretrained(base, torch_dtype="auto", device_map="cpu", trust_remote_code=True)
m = PeftModel.from_pretrained(m, adp).merge_and_unload()
if hasattr(m, "tie_weights"):
    m.tie_weights()
if getattr(m, "generation_config", None) is not None and not getattr(m.generation_config, "do_sample", False):
    for _k in ("temperature", "top_p", "top_k", "min_p"):
        if hasattr(m.generation_config, _k):
            setattr(m.generation_config, _k, None)
m.save_pretrained(out)
tok.save_pretrained(out)
for fn in os.listdir(base):
    sp, dp = os.path.join(base, fn), os.path.join(out, fn)
    if os.path.isfile(sp) and fn.endswith((".py", ".jinja", ".json", ".txt", ".model")) and not os.path.exists(dp):
        shutil.copy2(sp, dp)
    elif os.path.isdir(sp) and fn == "audio_tokenizer" and not os.path.exists(dp):
        shutil.copytree(sp, dp)
""".strip()
        print(f"[*] Merging adapter {adapter_dir} into {base_hf_dir}...")
        res = subprocess.run([unsloth_py, "-c", merge_code, base_hf_dir, adapter_dir, str(merged_dir), station_root], **self._subproc_kw)
        if res.returncode != 0:
            manifest["status"] = f"merge_failed: {(res.stderr or res.stdout)[-800:]}"
            print(f"[-] {manifest['status']}")
            return manifest

        err = self._forge_hf_dir_to_gguf(merged_dir, out_path, quant_type=quant_type, outtype=outtype)
        if err:
            manifest["status"] = err
            return manifest

        if export_mmproj:
            mmproj_path = out_path.parent / f"mmproj-{out_path.stem}.gguf"
            if self.convert_hf_to_gguf(str(merged_dir), str(mmproj_path), outtype="f16", mmproj=True):
                manifest["mmproj_gguf"] = str(mmproj_path)

        if merged_dir.exists():
            shutil.rmtree(merged_dir, ignore_errors=True)

        manifest["status"] = "completed"
        return manifest

    def merge_adapters_and_forge(
        self,
        base_hf_dir: str,
        adapter_dirs: List[str],
        output_gguf: str,
        *,
        method: str = "dare_ties",
        weights: Optional[List[float]] = None,
        density: float = 0.7,
        t: float = 0.5,
        lambda_scale: float = 1.0,
        key_prefix_filter: str = "",
        quant_type: str = "Q4_K_M",
        outtype: str = "f16",
        seed: int = 42,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Merge 2+ PEFT LoRA adapters via SLERP or DARE-TIES directly in FP32 safetensors, then forge GGUF."""
        if self.is_420m_upscale(base_hf_dir):
            raise ValueError(
                "Hard Rule for 420M: Do NOT run merge_and_unload() on the 45L/48L Gemma-3 upscale. "
                "Use forge_lora_gguf() instead."
            )
        method_low = str(method or "dare_ties").strip().lower()
        if not adapter_dirs:
            raise ValueError("adapter_dirs cannot be empty.")
        if method_low == "slerp" and len(adapter_dirs) != 2:
            raise ValueError(f"SLERP requires exactly 2 adapters, got {len(adapter_dirs)}.")
        if method_low not in ("slerp", "dare_ties"):
            raise ValueError(f"Unsupported merge method: {method}")

        out_path = Path(output_gguf)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        merged_dir = out_path.parent / f"merged_hf_{out_path.stem}"
        manifest: Dict[str, Any] = {
            "base_hf_dir": base_hf_dir,
            "adapter_dirs": list(adapter_dirs),
            "method": method_low,
            "weights": list(weights) if weights is not None else None,
            "density": density,
            "t": t,
            "lambda_scale": lambda_scale,
            "key_prefix_filter": key_prefix_filter,
            "merged_dir": str(merged_dir),
            "output_gguf": str(out_path),
            "quant_type": quant_type,
            "outtype": outtype,
            "seed": seed,
            "dry_run": dry_run,
            "merged_count": 0,
            "status": "dry_run" if dry_run else "running",
        }
        if dry_run:
            manifest_file = out_path.with_suffix(".forge_manifest.json")
            manifest_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            return manifest

        unsloth_py = self.runtimes.get("unsloth_python") or sys.executable
        payload = json.dumps({
            "base": base_hf_dir,
            "adapters": list(adapter_dirs),
            "out": str(merged_dir),
            "method": method_low,
            "weights": list(weights) if weights is not None else [1.0 / len(adapter_dirs)] * len(adapter_dirs),
            "density": float(density),
            "t": float(t),
            "lambda_scale": float(lambda_scale),
            "key_prefix_filter": str(key_prefix_filter or ""),
            "seed": int(seed),
        })
        merge_code = """
import json, math, os, shutil, sys, torch
from safetensors import safe_open
from safetensors.torch import load_file, save_file

cfg = json.loads(sys.argv[1])
base, adapters, out = cfg["base"], cfg["adapters"], cfg["out"]
method, density, t = cfg["method"], cfg["density"], cfg["t"]
lam, prefix, seed = cfg["lambda_scale"], cfg["key_prefix_filter"], cfg["seed"]
w_raw = [float(x) for x in cfg["weights"]]
w_sum = sum(w_raw) or 1.0
ws = [x / w_sum for x in w_raw]

# Keep only compact low-rank (A, B) tensors in RAM; materialize full-rank deltas one key at a time.
adp_pairs = []
all_wkeys = set()
for adp in adapters:
    acfg_p = os.path.join(adp, "adapter_config.json")
    acfg = json.load(open(acfg_p, "r", encoding="utf-8")) if os.path.isfile(acfg_p) else {}
    r = float(acfg.get("r", 16) or 16)
    alpha = float(acfg.get("lora_alpha", 32) or 32)
    scale = (alpha / math.sqrt(r)) if acfg.get("use_rslora") else (alpha / r)
    sd = load_file(os.path.join(adp, "adapter_model.safetensors"), device="cpu")
    pairs = {}
    for k, a_ten in sd.items():
        if not k.endswith(".lora_A.weight"):
            continue
        wk = k[len("base_model.model."):] if k.startswith("base_model.model.") else k
        wk = wk[:-len(".lora_A.weight")] + ".weight"
        if prefix and not wk.startswith(prefix):
            continue
        bk = k[:-len(".lora_A.weight")] + ".lora_B.weight"
        pairs[wk] = (a_ten, sd[bk], scale)
        all_wkeys.add(wk)
    adp_pairs.append(pairs)

gen = torch.Generator(device="cpu").manual_seed(seed)

def _merge_key(wk):
    d_list = []
    ref = None
    for pairs in adp_pairs:
        if wk in pairs:
            a_t, b_t, sc = pairs[wk]
            d = (b_t.float() @ a_t.float()) * sc
            if ref is None:
                ref = d
            d_list.append(d)
        else:
            d_list.append(None)
    if ref is None:
        return None
    d_list = [d if d is not None else torch.zeros_like(ref) for d in d_list]
    if max(d.abs().max().item() for d in d_list) < 1e-12:
        return None
    if method == "slerp":
        d0, d1 = d_list[0], d_list[1]
        v0, v1 = d0.reshape(-1), d1.reshape(-1)
        n0, n1 = v0.norm(), v1.norm()
        if n0 < 1e-8 or n1 < 1e-8:
            return (1.0 - t) * d0 + t * d1
        u0, u1 = v0 / n0, v1 / n1
        dot = torch.clamp(torch.dot(u0, u1), -1.0, 1.0)
        if abs(dot.item()) > 0.9995:
            dv = (1.0 - t) * u0 + t * u1
            dv = dv / (dv.norm() + 1e-12)
        else:
            omega = torch.acos(dot)
            sin_o = torch.sin(omega)
            dv = (torch.sin((1.0 - t) * omega) / sin_o) * u0 + (torch.sin(t * omega) / sin_o) * u1
        return (dv * ((1.0 - t) * n0 + t * n1)).reshape_as(d0)
    t_list = []
    for d_i, w_i in zip(d_list, ws):
        if density < 1.0:
            mask = (torch.rand(d_i.shape, generator=gen) < density).float()
            d_i = (d_i * mask) / max(density, 1e-6)
        t_list.append(w_i * d_i)
    T = torch.stack(t_list, dim=0)
    sign = torch.where(T.sum(dim=0) >= 0, 1.0, -1.0)
    agree = ((T * sign) > 0).float()
    return (T * agree).sum(dim=0) / agree.sum(dim=0).clamp(min=1.0)

os.makedirs(out, exist_ok=True)
idx_path = os.path.join(base, "model.safetensors.index.json")
if os.path.isfile(idx_path):
    wmap = json.load(open(idx_path, "r", encoding="utf-8")).get("weight_map", {})
    shards = sorted(set(wmap.values()))
else:
    shards = ["model.safetensors"]

applied = 0
for sh in shards:
    sp = os.path.join(base, sh)
    with safe_open(sp, framework="pt") as sf:
        meta = sf.metadata() or {}
    st = load_file(sp, device="cpu")
    for k in list(st.keys()):
        if k in all_wkeys:
            merged = _merge_key(k)
            if merged is not None:
                wb = st[k]
                st[k] = (wb.float() + lam * merged).to(wb.dtype)
                applied += 1
    save_file(st, os.path.join(out, sh), metadata=meta)

for fn in os.listdir(base):
    sp, dp = os.path.join(base, fn), os.path.join(out, fn)
    if os.path.isfile(sp) and fn.endswith((".py", ".jinja", ".json", ".txt", ".model")) and not os.path.exists(dp):
        shutil.copy2(sp, dp)
    elif os.path.isdir(sp) and fn == "audio_tokenizer" and not os.path.exists(dp):
        shutil.copytree(sp, dp)
print(f"MERGED_COUNT={applied}")
""".strip()

        print(f"[*] Merging {len(adapter_dirs)} adapters ({method_low}) -> {out_path.name}...")
        try:
            res = subprocess.run([unsloth_py, "-c", merge_code, payload], **self._subproc_kw)
            if res.returncode != 0:
                tail = (res.stderr or res.stdout or "").strip()[-800:]
                manifest["status"] = f"merge_failed (rc={res.returncode}): {tail}"
                print(f"[-] {manifest['status']}")
                return manifest
            for line in (res.stdout or "").splitlines():
                if line.startswith("MERGED_COUNT="):
                    manifest["merged_count"] = int(line.split("=", 1)[1].strip())
            err = self._forge_hf_dir_to_gguf(merged_dir, out_path, quant_type=quant_type, outtype=outtype)
            if err:
                manifest["status"] = err
                return manifest
            manifest["status"] = "completed"
            return manifest
        finally:
            if merged_dir.exists():
                shutil.rmtree(merged_dir, ignore_errors=True)

    def export_android_litertlm(self, input_dir: str, output_path: str, quant: str = "int8") -> bool:
        """Invokes SafetensorsConverter to produce mobile .litertlm files for phone deployment."""
        converter_py = self.runtimes.get("litert_converter")
        if not converter_py or not os.path.exists(converter_py):
            print(f"[-] LiteRT converter not found at: {converter_py}")
            return False

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        cmd = [sys.executable, converter_py, f"--input={input_dir}", f"--output={output_path}", f"--quant={quant}"]
        print(f"[*] Running LiteRT export: {' '.join(cmd)}")
        try:
            res = subprocess.run(cmd, capture_output=True, text=True)
            return res.returncode == 0
        except Exception as e:
            print(f"[-] Android export notice: {e}")
            return False
