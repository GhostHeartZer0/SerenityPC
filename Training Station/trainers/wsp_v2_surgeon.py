import argparse
import json
import os
import struct
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import gguf
import llama_cpp
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "Models" / "Data"
DOCTORED_DIR = PROJECT_ROOT / "Models" / "Doctored"

DEFAULT_FLEET = {
    "Cecilia": str(DOCTORED_DIR / "gemma-4-26B-A4B-it-qat-heretic-UD-Q4_K_XL_Doctored.gguf"),
    "26B": str(DOCTORED_DIR / "gemma-4-26B_q4_0-it_Doctored.gguf"),
    "E4B": str(DOCTORED_DIR / "gemma-4-E4B-it-heretic-QAT-UD-Q4_K_XL_Doctored.gguf"),
    "E2B": str(DOCTORED_DIR / "gemma-4-E2B_q4_0-it_Doctored.gguf"),
    "12B": str(DOCTORED_DIR / "gemma-4-12B-it-qat-UD-Q4_K_XL_Doctored.gguf"),
}

HESITATION_STRINGS = ["Wait", " Wait", "Actually", " Actually", "Alternatively", " Alternatively", "Hmm", " Hmm", "However", " However", "Perhaps", " Perhaps"]
COMMIT_STRINGS = ["<channel|>", "<turn|>", "{", "def", "return", "Therefore", "Final"]

def parse_gguf_header(path: str) -> Tuple[int, Dict[str, Any], List[Dict[str, Any]], Dict[str, Any]]:
    with open(path, "rb") as f:
        assert f.read(4) == b"GGUF", f"Invalid GGUF: {path}"
        _, n_tensors, n_kv = struct.unpack("<IQQ", f.read(20))

        def rstr() -> str:
            return f.read(struct.unpack("<Q", f.read(8))[0]).decode("utf-8", errors="replace")

        def skip(vt: int) -> None:
            if vt in (0, 1, 7):
                f.read(1)
            elif vt in (2, 3):
                f.read(2)
            elif vt in (4, 5, 6):
                f.read(4)
            elif vt in (10, 11, 12):
                f.read(8)
            elif vt == 8:
                rstr()
            elif vt == 9:
                at, al = struct.unpack("<IQ", f.read(12))
                for _ in range(al):
                    skip(at)

        kvs: Dict[str, Any] = {}
        for _ in range(n_kv):
            k = rstr()
            vt = struct.unpack("<I", f.read(4))[0]
            if vt in (4, 5, 6, 8, 10, 11, 12) and any(
                x in k for x in ("block_count", "embedding_length", "head_count", "expert", "architecture", "feed_forward")
            ):
                fmt = {4: "<I", 5: "<i", 6: "<f", 10: "<Q", 11: "<q", 12: "<d"}.get(vt)
                kvs[k] = rstr() if vt == 8 else struct.unpack(fmt, f.read(struct.calcsize(fmt)))[0]
            else:
                skip(vt)

        tensors: Dict[str, Any] = {}
        tlist: List[Dict[str, Any]] = []
        for idx in range(n_tensors):
            tname = rstr()
            nd = struct.unpack("<I", f.read(4))[0]
            dims = [struct.unpack("<Q", f.read(8))[0] for _ in range(nd)]
            hdr_loc = f.tell()
            ttype, offset = struct.unpack("<IQ", f.read(12))
            info = {"idx": idx, "name": tname, "dims": dims, "ttype": ttype, "offset": offset, "hdr_loc": hdr_loc}
            tensors[tname] = info
            tlist.append(info)
        data_start = (f.tell() + 31) // 32 * 32
    return data_start, tensors, tlist, kvs


def tensor_byte_len(info: Dict[str, Any]) -> int:
    n_elems = int(np.prod(info["dims"]))
    tt = info["ttype"]
    if tt == 0:
        return n_elems * 4
    qtype = gguf.GGMLQuantizationType(tt)
    blk_elems, blk_bytes = gguf.GGML_QUANT_SIZES[qtype]
    return (n_elems // blk_elems) * blk_bytes


def dequant_q4_0(raw_bytes: bytes, dims: List[int]) -> Tuple[np.ndarray, np.ndarray]:
    n_elems = int(np.prod(dims))
    n_blocks = n_elems // 32
    dt = np.dtype([("d", "<f2"), ("qs", "u1", (16,))])
    blocks = np.frombuffer(raw_bytes[: n_blocks * 18], dtype=dt)
    d = blocks["d"].astype(np.float32)[:, None]
    qs = blocks["qs"]
    lo = (qs & 0x0F).astype(np.int8) - 8
    hi = (qs >> 4).astype(np.int8) - 8
    w = np.empty((n_blocks, 32), dtype=np.float32)
    w[:, :16] = lo * d
    w[:, 16:] = hi * d
    return w.reshape(dims[::-1]), blocks.copy()


def quant_q4_0_preserve(w_new: np.ndarray, orig_blocks: np.ndarray, dims: List[int]) -> bytes:
    n_elems = int(np.prod(dims))
    n_blocks = n_elems // 32
    w_flat = w_new.reshape(n_blocks, 32)
    out_blocks = orig_blocks.copy()

    d_orig = orig_blocks["d"].astype(np.float32)[:, None]
    inv_d1 = np.where(np.abs(d_orig) > 1e-12, 1.0 / d_orig, 0.0)
    q1 = np.clip(np.rint(w_flat * inv_d1) + 8.0, 0, 15).astype(np.uint8)
    err1 = np.sum((w_flat - (q1.astype(np.float32) - 8.0) * d_orig) ** 2, axis=1)

    max_abs = np.max(np.abs(w_flat), axis=1, keepdims=True)
    d_new = (max_abs / 7.5).astype(np.float16).astype(np.float32)
    inv_d2 = np.where(d_new > 1e-12, 1.0 / d_new, 0.0)
    q2 = np.clip(np.rint(w_flat * inv_d2) + 8.0, 0, 15).astype(np.uint8)
    err2 = np.sum((w_flat - (q2.astype(np.float32) - 8.0) * d_new) ** 2, axis=1)

    use_new = err2 < (err1 - 1e-7)
    q_best = np.where(use_new[:, None], q2, q1)
    d_best = np.where(use_new, d_new[:, 0].astype(np.float16), orig_blocks["d"])
    out_blocks["d"] = d_best
    out_blocks["qs"] = (q_best[:, :16] & 0x0F) | ((q_best[:, 16:] & 0x0F) << 4)
    return out_blocks.tobytes()


def read_tensor(f, data_start: int, info: Dict[str, Any]) -> Tuple[np.ndarray, Optional[np.ndarray]]:
    dims, tt, offset = info["dims"], info["ttype"], info["offset"]
    f.seek(data_start + offset)
    n_elems = int(np.prod(dims))
    if tt == 0:
        raw = f.read(n_elems * 4)
        return np.frombuffer(raw, dtype=np.float32).reshape(dims[::-1]).copy(), None
    if tt == 2:
        raw = f.read((n_elems // 32) * 18)
        return dequant_q4_0(raw, dims)
    raise ValueError(f"Unsupported writable tensor ttype={tt} for {info['name']}")


def write_tensor_inplace(f, data_start: int, info: Dict[str, Any], w_new: np.ndarray, orig_blocks: Optional[np.ndarray]) -> None:
    if not np.all(np.isfinite(w_new)):
        raise ValueError(f"Non-finite weights detected in {info['name']}")
    f.seek(data_start + info["offset"])
    if info["ttype"] == 0:
        f.write(w_new.astype(np.float32).tobytes())
    elif info["ttype"] == 2:
        f.write(quant_q4_0_preserve(w_new, orig_blocks, info["dims"]))
    else:
        raise ValueError(f"Unsupported writable ttype={info['ttype']}")


def save_safetensors(path: Path, tensor_dict: Dict[str, np.ndarray], metadata: Optional[Dict[str, Any]] = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header: Dict[str, Any] = {}
    if metadata:
        header["__metadata__"] = {str(k): str(v) for k, v in metadata.items()}
    offset = 0
    chunks = []
    for name in sorted(tensor_dict.keys()):
        arr = np.ascontiguousarray(tensor_dict[name], dtype=np.float32)
        b = arr.tobytes()
        header[name] = {"dtype": "F32", "shape": list(arr.shape), "data_offsets": [offset, offset + len(b)]}
        offset += len(b)
        chunks.append(b)
    hdr_json = json.dumps(header, separators=(",", ":")).encode("utf-8")
    hdr_json += b" " * ((8 - (len(hdr_json) % 8)) % 8)
    with open(path, "wb") as f:
        f.write(struct.pack("<Q", len(hdr_json)))
        f.write(hdr_json)
        for c in chunks:
            f.write(c)


def top2_svd(w: np.ndarray, iters: int = 12) -> Tuple[np.ndarray, float, np.ndarray, float]:
    """Fast power-iteration top-1 singular triplet + s1 estimate without full O(mn^2) SVD."""
    rng = np.random.default_rng(42)
    v = rng.standard_normal(w.shape[1], dtype=np.float32)
    v /= np.linalg.norm(v) + 1e-9
    for _ in range(iters):
        u = w @ v
        s0 = float(np.linalg.norm(u))
        u /= s0 + 1e-9
        v = w.T @ u
        v /= np.linalg.norm(v) + 1e-9
    w_res = w - s0 * np.outer(u, v)
    v2 = rng.standard_normal(w.shape[1], dtype=np.float32)
    v2 /= np.linalg.norm(v2) + 1e-9
    for _ in range(8):
        u2 = w_res @ v2
        s1 = float(np.linalg.norm(u2))
        u2 /= s1 + 1e-9
        v2 = w_res.T @ u2
        v2 /= np.linalg.norm(v2) + 1e-9
    return u, s0, v, s1


def extract_contrastive_dirs(model_path: str, f, data_start: int, tensors: Dict[str, Any]) -> Tuple[np.ndarray, np.ndarray]:
    """Extract orthogonalized hesitation (d_hes) and commit (d_com) unit vectors from model's own token_embd."""
    llm = llama_cpp.Llama(model_path=model_path, vocab_only=True, verbose=False)
    try:
        def tok_ids(strs: List[str], label: str) -> List[int]:
            ids, resolved = [], []
            for s in strs:
                t = llm.tokenize(s.encode("utf-8"), add_bos=False, special=True)
                if len(t) == 1:
                    tid = int(t[0])
                    if tid not in ids:
                        ids.append(tid)
                        resolved.append((s, tid))
                else:
                    print(f"  [TOK SKIP {label}] {s!r} -> multi-token {t}")
            print(f"  [TOK {label}] {resolved}")
            return ids

        hes_ids = tok_ids(HESITATION_STRINGS, "HES")
        com_ids = tok_ids(COMMIT_STRINGS, "COM")
    finally:
        llm.close()

    emb_info = tensors.get("token_embd.weight")
    if emb_info is None:
        raise RuntimeError("Missing token_embd.weight")
    d_model = int(emb_info["dims"][0])
    tt = emb_info["ttype"]
    if tt == 0:
        row_bytes = d_model * 4
    else:
        blk_elems, blk_bytes = gguf.GGML_QUANT_SIZES[gguf.GGMLQuantizationType(tt)]
        row_bytes = (d_model // blk_elems) * blk_bytes

    def read_rows(ids: List[int]) -> np.ndarray:
        vecs = []
        for tid in ids:
            f.seek(data_start + emb_info["offset"] + tid * row_bytes)
            raw = np.frombuffer(f.read(row_bytes), dtype=np.uint8)
            if tt == 0:
                v = np.frombuffer(raw.tobytes(), dtype=np.float32).copy()
            else:
                v = gguf.dequantize(raw, gguf.GGMLQuantizationType(tt)).astype(np.float32)
            vecs.append(v[:d_model])
        return np.mean(np.stack(vecs, axis=0), axis=0)

    v_hes = read_rows(hes_ids)
    v_com = read_rows(com_ids)
    d_com = v_com / (np.linalg.norm(v_com) + 1e-9)
    d_hes_orth = v_hes - float(np.dot(v_hes, d_com)) * d_com
    d_hes = d_hes_orth / (np.linalg.norm(d_hes_orth) + 1e-9)
    return d_hes.astype(np.float32), d_com.astype(np.float32)


def diagnose_model(tag: str, model_path: str) -> Dict[str, Any]:
    print(f"\n[DIAGNOSE] {tag}: {os.path.basename(model_path)}")
    ds, tensors, _, kvs = parse_gguf_header(model_path)
    n_layers = int(kvs.get("gemma4.block_count", 30))
    n_heads = int(kvs.get("gemma4.attention.head_count", 16))
    is_moe = int(kvs.get("gemma4.expert_count", 0)) > 0

    wo_scores = []
    wv_scores = []
    router_stats = []
    down_stats = []

    with open(model_path, "rb") as f:
        d_hes, d_com = extract_contrastive_dirs(model_path, f, ds, tensors)
        mid_start = n_layers // 3
        for b in range(mid_start, n_layers):
            wo_name = f"blk.{b}.attn_output.weight"
            if wo_name in tensors:
                w, _ = read_tensor(f, ds, tensors[wo_name])
                hdim = w.shape[1] // n_heads
                for h in range(n_heads):
                    wh = w[:, h * hdim : (h + 1) * hdim]
                    u, s, _ = np.linalg.svd(wh, full_matrices=False)
                    s0, s1 = float(s[0]), float(s[1]) if len(s) > 1 else 1e-6
                    gap = s0 / (s1 + 1e-6)
                    r1 = float((s0 ** 2) / (np.sum(s ** 2) + 1e-9))
                    hes_align = abs(float(np.dot(u[:, 0], d_hes)))
                    score = round(s0 * gap * (0.5 + 2.5 * hes_align), 3)
                    wo_scores.append({"layer": b, "head": h, "s0": round(s0, 3), "gap": round(gap, 3), "r1": round(r1, 3), "hes_align": round(hes_align, 4), "score": score})

            wv_name = f"blk.{b}.attn_v.weight"
            if wv_name in tensors and b >= (n_layers // 2):
                wv, _ = read_tensor(f, ds, tensors[wv_name])
                _, s0, _, s1 = top2_svd(wv)
                wv_scores.append({"layer": b, "s0": round(s0, 3), "gap": round(s0 / (s1 + 1e-6), 3)})

            if is_moe:
                rg_name = f"blk.{b}.ffn_gate_inp.weight"
                if rg_name in tensors:
                    wg, _ = read_tensor(f, ds, tensors[rg_name])
                    z = wg.flatten()
                    kurt = float(np.mean(((z - np.mean(z)) / (np.std(z) + 1e-9)) ** 4) - 3.0)
                    _, sg, _ = np.linalg.svd(wg, full_matrices=False)
                    cond = float(sg[0] / (sg[-1] + 1e-9))
                    router_stats.append({"layer": b, "kurtosis": round(kurt, 3), "cond": round(cond, 2)})

            if b >= int(n_layers * 0.72):
                fd_name = f"blk.{b}.ffn_down.weight"
                if fd_name in tensors:
                    wd, _ = read_tensor(f, ds, tensors[fd_name])
                    hes_e = float(np.linalg.norm(d_hes @ wd) / (np.linalg.norm(wd) + 1e-9))
                    down_stats.append({"layer": b, "hes_ratio": round(hes_e, 5)})

    wo_scores.sort(key=lambda x: x["score"], reverse=True)
    wv_scores.sort(key=lambda x: x["gap"], reverse=True)
    router_stats.sort(key=lambda x: x["kurtosis"], reverse=True)
    print(f"  Top W_O: {[(x['layer'], x['head'], x['score'], x['hes_align']) for x in wo_scores[:6]]}")
    if wv_scores:
        print(f"  Top W_V: {[(x['layer'], x['gap'], x['s0']) for x in wv_scores[:4]]}")
    if router_stats:
        print(f"  Top Router: {[(x['layer'], x['kurtosis'], x['cond']) for x in router_stats[:5]]}")

    return {
        "tag": tag,
        "model_path": model_path,
        "n_layers": n_layers,
        "n_heads": n_heads,
        "is_moe": is_moe,
        "top_wo": wo_scores[:14],
        "top_wv": wv_scores[:8],
        "router_stats": router_stats,
        "down_stats": down_stats,
    }


def build_trajectories(diags: Dict[str, Any], baseline_path: Optional[Path]) -> Dict[str, Any]:
    base_by_model: Dict[str, Any] = {}
    if baseline_path and baseline_path.exists():
        bdata = json.loads(baseline_path.read_text(encoding="utf-8"))
        for r in bdata.get("results", []):
            base_by_model[r["summary"]["model"]] = r["summary"]

    trajs: Dict[str, Any] = {}
    for tag, d in diags.items():
        mname = os.path.basename(d["model_path"])
        bs = base_by_model.get(mname, {})
        loops = bs.get("induction_loops", 0)
        hes = bs.get("total_hesitations", 0)
        osc = bs.get("total_oscillations", 0)

        wo_cand = [x for x in d["top_wo"] if x["hes_align"] >= 0.014] or d["top_wo"]
        down_sorted = sorted(d["down_stats"], key=lambda x: x["hes_ratio"], reverse=True)
        final_layer = d["n_layers"] - 1

        if tag == "Cecilia":
            wo_t = [{"layer": x["layer"], "head": x["head"], "s0_alpha": 0.68, "hes_beta": 0.35} for x in wo_cand[:6]]
            wv_t = [{"layer": x["layer"], "s0_alpha": 0.86} for x in d["top_wv"][:3]]
            rt_t = [{"layer": x["layer"], "temp_scale": 0.985, "s0_trim": 0.03} for x in d["router_stats"][:6] if x["kurtosis"] > 0.5]
            dn_t = [{"layer": x["layer"], "gamma_sup": 0.25, "gamma_com": 0.10} for x in down_sorted[:4]]
            kl_cap = 0.08
        elif tag == "26B":
            wo_t = [{"layer": x["layer"], "head": x["head"], "s0_alpha": 0.75, "hes_beta": 0.20} for x in wo_cand[:3]]
            wv_t = []
            rt_t = [{"layer": x["layer"], "temp_scale": 0.97, "s0_trim": 0.04} for x in d["router_stats"][:4] if x["kurtosis"] > 1.2]
            dn_t = [{"layer": x["layer"], "gamma_sup": 0.16, "gamma_com": 0.07} for x in down_sorted[:3]]
            kl_cap = 0.04
        elif tag == "E4B":
            wo_t = [
                {
                    "layer": x["layer"],
                    "head": x["head"],
                    "s0_alpha": 0.72 if x["layer"] == final_layer else 0.62,
                    "hes_beta": 0.30 if x["layer"] == final_layer else 0.28,
                }
                for x in wo_cand[:6]
            ]
            wv_t = [{"layer": x["layer"], "s0_alpha": 0.88} for x in d["top_wv"][:3]]
            rt_t = []
            dn_t = [{"layer": x["layer"], "gamma_sup": 0.18, "gamma_com": 0.08} for x in down_sorted[:4]]
            kl_cap = 0.04
        elif tag == "E2B":
            wo_t = [{"layer": x["layer"], "head": x["head"], "s0_alpha": 0.70, "hes_beta": 0.22} for x in wo_cand[:3]]
            dn_t = [{"layer": x["layer"], "gamma_sup": 0.15, "gamma_com": 0.06} for x in down_sorted[:3]]
            wv_t, rt_t, kl_cap = [], [], 0.03
        else:  # 12B Dense
            wo_t = [{"layer": x["layer"], "head": x["head"], "s0_alpha": 0.65, "hes_beta": 0.25} for x in wo_cand[:6]]
            wv_t = [{"layer": x["layer"], "s0_alpha": 0.88} for x in d["top_wv"][:3]]
            rt_t = []
            dn_t = [{"layer": x["layer"], "gamma_sup": 0.16, "gamma_com": 0.07} for x in down_sorted[:4]]
            kl_cap = 0.04

        trajs[tag] = {
            "model_path": d["model_path"],
            "n_heads": d["n_heads"],
            "kl_cap": kl_cap,
            "wo_targets": wo_t,
            "wv_targets": wv_t,
            "router_targets": rt_t,
            "down_targets": dn_t,
        }
    return trajs


def save_rollback(tag: str, model_path: str, ds: int, tensors: Dict[str, Any], touched: List[str]) -> None:
    rb_dir = DATA_DIR / tag
    rb_dir.mkdir(parents=True, exist_ok=True)
    rb_json = rb_dir / "rollback_v1.json"
    rb_bin = rb_dir / "rollback_v1.bin"

    if rb_json.exists() and rb_bin.exists():
        meta = json.loads(rb_json.read_text(encoding="utf-8"))
        existing = {e["name"] for e in meta["entries"]}
        missing = [t for t in sorted(set(touched)) if t not in existing]
        if not missing:
            print(f"  [ROLLBACK] All {len(touched)} tensors already snapshotted in {rb_json}")
            return
        with open(model_path, "rb") as fm, open(rb_bin, "ab") as fb:
            bin_off = fb.tell()
            for tname in missing:
                info = tensors[tname]
                blen = tensor_byte_len(info)
                fm.seek(ds + info["offset"])
                fb.write(fm.read(blen))
                meta["entries"].append({
                    "name": tname, "file_offset": ds + info["offset"],
                    "bin_offset": bin_off, "length": blen,
                })
                bin_off += blen
        rb_json.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        print(f"  [ROLLBACK] Appended {len(missing)} new baseline tensors -> {rb_dir}")
        return
    else:
        # No prior snapshot: create the initial baseline for every touched tensor so
        # rollback_model() always has a restore point. Previously this function was a
        # silent no-op when no snapshot existed, leaving apply()/auto-optimize without
        # a rollback snapshot on a fresh tag (TODO: save_rollback did not create one).
        meta = {"model_path": model_path, "entries": []}
        with open(model_path, "rb") as fm, open(rb_bin, "wb") as fb:
            bin_off = 0
            for tname in sorted(set(touched)):
                info = tensors[tname]
                blen = tensor_byte_len(info)
                fm.seek(ds + info["offset"])
                fb.write(fm.read(blen))
                meta["entries"].append({
                    "name": tname, "file_offset": ds + info["offset"],
                    "bin_offset": bin_off, "length": blen,
                })
                bin_off += blen
        rb_json.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        print(f"  [ROLLBACK] Created initial baseline for {len(meta['entries'])} tensors -> {rb_dir}")

def rollback_model(tag: str) -> None:
    rb_dir = DATA_DIR / tag
    rb_json = rb_dir / "rollback_v1.json"
    rb_bin = rb_dir / "rollback_v1.bin"
    if not rb_json.exists() or not rb_bin.exists():
        raise FileNotFoundError(f"Missing rollback snapshot for {tag} in {rb_dir}")
    meta = json.loads(rb_json.read_text(encoding="utf-8"))
    with open(meta["model_path"], "r+b") as fm, open(rb_bin, "rb") as fb:
        for e in meta["entries"]:
            fb.seek(e["bin_offset"])
            raw = fb.read(e["length"])
            fm.seek(e["file_offset"])
            fm.write(raw)
    print(f"[ROLLBACK] Restored {len(meta['entries'])} tensors in {os.path.basename(meta['model_path'])}")


def apply_model(tag: str, traj: Dict[str, Any]) -> None:
    mpath = traj["model_path"]
    print(f"\n[APPLY] {tag}: {os.path.basename(mpath)}")
    ds, tensors, _, _ = parse_gguf_header(mpath)
    touched = (
        [f"blk.{x['layer']}.attn_output.weight" for x in traj["wo_targets"]]
        + [f"blk.{x['layer']}.attn_v.weight" for x in traj["wv_targets"]]
        + [f"blk.{x['layer']}.ffn_gate_inp.weight" for x in traj["router_targets"]]
        + [f"blk.{x['layer']}.ffn_down.weight" for x in traj["down_targets"]]
    )
    touched = [t for t in touched if t in tensors]
    save_rollback(tag, mpath, ds, tensors, touched)

    patches: Dict[str, np.ndarray] = {}
    kl_total = 0.0
    n_heads = int(traj["n_heads"])

    with open(mpath, "r+b") as f:
        d_hes, d_com = extract_contrastive_dirs(mpath, f, ds, tensors)

        # Group W_O targets by layer
        wo_by_layer: Dict[int, List[Dict[str, Any]]] = {}
        for x in traj["wo_targets"]:
            wo_by_layer.setdefault(x["layer"], []).append(x)
        for b, items in sorted(wo_by_layer.items()):
            tname = f"blk.{b}.attn_output.weight"
            info = tensors[tname]
            w_orig, blocks = read_tensor(f, ds, info)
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
            write_tensor_inplace(f, ds, info, w_new, blocks)
            patches[f"layers.{b}.self_attn.o_proj.delta"] = (w_new - w_orig).astype(np.float32)
            print(f"  W_O L{b:02d} ({len(items)} heads): rel_frob={rel_f:.4f}")

        # W_V attenuation
        for x in traj["wv_targets"]:
            b = x["layer"]
            tname = f"blk.{b}.attn_v.weight"
            if tname not in tensors:
                continue
            info = tensors[tname]
            w_orig, blocks = read_tensor(f, ds, info)
            u0, s0, v0, _ = top2_svd(w_orig)
            w_new = w_orig - ((1.0 - x["s0_alpha"]) * s0) * np.outer(u0, v0)
            rel_f = float(np.linalg.norm(w_new - w_orig) / (np.linalg.norm(w_orig) + 1e-9))
            assert rel_f <= 0.08, f"{tname} rel_frob {rel_f:.4f} > 0.08"
            kl_total += 0.5 * (rel_f ** 2)
            write_tensor_inplace(f, ds, info, w_new, blocks)
            patches[f"layers.{b}.self_attn.v_proj.delta"] = (w_new - w_orig).astype(np.float32)
            print(f"  W_V L{b:02d}: s0_alpha={x['s0_alpha']} rel_frob={rel_f:.4f}")

        # Router smoothing
        for x in traj["router_targets"]:
            b = x["layer"]
            tname = f"blk.{b}.ffn_gate_inp.weight"
            if tname not in tensors:
                continue
            info = tensors[tname]
            wg_orig, _ = read_tensor(f, ds, info)
            std_g = float(np.std(wg_orig))
            thresh = 3.0 * std_g
            wg_s = np.where(
                np.abs(wg_orig) > thresh,
                np.sign(wg_orig) * (thresh + 0.25 * std_g * np.tanh((np.abs(wg_orig) - thresh) / (0.25 * std_g + 1e-9))),
                wg_orig,
            )
            ug, sg, vtg = np.linalg.svd(wg_s, full_matrices=False)
            wg_new = (wg_s - (x["s0_trim"] * float(sg[0])) * np.outer(ug[:, 0], vtg[0, :])) * x["temp_scale"]
            rel_f = float(np.linalg.norm(wg_new - wg_orig) / (np.linalg.norm(wg_orig) + 1e-9))
            assert rel_f <= 0.08, f"{tname} rel_frob {rel_f:.4f} > 0.08"
            kl_total += 0.5 * (rel_f ** 2)
            write_tensor_inplace(f, ds, info, wg_new, None)
            patches[f"layers.{b}.mlp.router.delta"] = (wg_new - wg_orig).astype(np.float32)
            print(f"  Router L{b:02d}: rel_frob={rel_f:.4f}")

        # Hesitation-to-Commit Residual Steering (ffn_down)
        for x in traj["down_targets"]:
            b = x["layer"]
            tname = f"blk.{b}.ffn_down.weight"
            if tname not in tensors:
                continue
            info = tensors[tname]
            w_orig, blocks = read_tensor(f, ds, info)
            v_act = d_hes @ w_orig
            s_proj = float(np.linalg.norm(v_act))
            v_dir = v_act / (s_proj + 1e-9)
            w_new = w_orig - (x["gamma_sup"] * s_proj) * np.outer(d_hes, v_dir) + (x["gamma_com"] * s_proj) * np.outer(d_com, v_dir)
            rel_f = float(np.linalg.norm(w_new - w_orig) / (np.linalg.norm(w_orig) + 1e-9))
            assert rel_f <= 0.08, f"{tname} rel_frob {rel_f:.4f} > 0.08"
            kl_total += 0.5 * (rel_f ** 2)
            write_tensor_inplace(f, ds, info, w_new, blocks)
            patches[f"layers.{b}.mlp.down_proj.delta"] = (w_new - w_orig).astype(np.float32)
            print(f"  Down L{b:02d}: sup={x['gamma_sup']} com={x['gamma_com']} rel_frob={rel_f:.4f}")

    assert kl_total <= traj["kl_cap"], (
        f"Total est. KL drift {kl_total:.5f} exceeds cap {traj['kl_cap']:.5f} for {tag}"
    )
    print(f"  Total est. KL drift: {kl_total:.5f} (cap={traj['kl_cap']})")
    patch_name = "delta_patch.safetensors" if tag == "12B" else "delta_patch_v2.safetensors"
    save_safetensors(DATA_DIR / tag / patch_name, patches, {"model": os.path.basename(mpath), "kl_drift": f"{kl_total:.6f}"})


def main() -> None:
    ap = argparse.ArgumentParser(description="WSP v2 Spectral Surgeon")
    ap.add_argument("--mode", required=True, choices=["diagnose", "replan", "apply", "rollback"])
    ap.add_argument("--tags", nargs="+", default=list(DEFAULT_FLEET.keys()))
    ap.add_argument("--baseline", default=str(DATA_DIR / "wsp_loop_baseline.json"))
    ap.add_argument("--trajectories", default=str(DATA_DIR / "wsp_v2_trajectories.json"))
    args = ap.parse_args()

    if args.mode == "diagnose":
        diags = {}
        for tag in args.tags:
            mp = DEFAULT_FLEET[tag]
            if tag == "12B" and not os.path.exists(mp):
                mp = r"S:\LLM\gemma\gemma-4 QAT\12B\gemma-4-12B-it-qat-UD-Q4_K_XL.gguf"
            diags[tag] = diagnose_model(tag, mp)
        (DATA_DIR / "wsp_v2_diagnostics.json").write_text(json.dumps(diags, indent=2), encoding="utf-8")
        trajs = build_trajectories(diags, Path(args.baseline))
        Path(args.trajectories).write_text(json.dumps(trajs, indent=2), encoding="utf-8")
        print(f"\n[+] Wrote diagnostics & trajectories -> {args.trajectories}")
    elif args.mode == "replan":
        diags = json.loads((DATA_DIR / "wsp_v2_diagnostics.json").read_text(encoding="utf-8"))
        trajs = build_trajectories(diags, Path(args.baseline))
        Path(args.trajectories).write_text(json.dumps(trajs, indent=2), encoding="utf-8")
        print(f"[+] Replanned trajectories -> {args.trajectories}")
    elif args.mode == "apply":
        trajs = json.loads(Path(args.trajectories).read_text(encoding="utf-8"))
        for tag in args.tags:
            apply_model(tag, trajs[tag])
    elif args.mode == "rollback":
        for tag in args.tags:
            rollback_model(tag)


if __name__ == "__main__":
    main()
