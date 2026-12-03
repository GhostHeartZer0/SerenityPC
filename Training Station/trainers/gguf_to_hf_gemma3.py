"""Reconstructs a BF16 HuggingFace Gemma3ForCausalLM directory from a GGUF checkpoint.

Applies the inverse of llama.cpp's Gemma-3 `+1.0` RMSNorm shift (-1.0 in float32)
and emits native HF safetensors + config.json + tokenizer files without loading GGUF
as the runtime training format.
"""
from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path
from typing import Dict, Optional

import gguf
import numpy as np
import torch
from transformers import AutoTokenizer, Gemma3ForCausalLM, Gemma3TextConfig, GenerationConfig

_NORM_SUFFIXES = (
    "output_norm.weight",
    "attn_norm.weight",
    "post_attention_norm.weight",
    "ffn_norm.weight",
    "post_ffw_norm.weight",
    "attn_q_norm.weight",
    "attn_k_norm.weight",
)

_BLK_MAP = {
    "attn_norm.weight": "input_layernorm.weight",
    "attn_q.weight": "self_attn.q_proj.weight",
    "attn_k.weight": "self_attn.k_proj.weight",
    "attn_v.weight": "self_attn.v_proj.weight",
    "attn_output.weight": "self_attn.o_proj.weight",
    "attn_q_norm.weight": "self_attn.q_norm.weight",
    "attn_k_norm.weight": "self_attn.k_norm.weight",
    "post_attention_norm.weight": "post_attention_layernorm.weight",
    "ffn_norm.weight": "pre_feedforward_layernorm.weight",
    "ffn_gate.weight": "mlp.gate_proj.weight",
    "ffn_up.weight": "mlp.up_proj.weight",
    "ffn_down.weight": "mlp.down_proj.weight",
    "post_ffw_norm.weight": "post_feedforward_layernorm.weight",
}


def _map_tensor_name(gguf_name: str) -> Optional[str]:
    if gguf_name == "token_embd.weight":
        return "model.embed_tokens.weight"
    if gguf_name == "output_norm.weight":
        return "model.norm.weight"
    if gguf_name == "output.weight":
        return "lm_head.weight"
    if gguf_name.startswith("blk."):
        parts = gguf_name.split(".", 2)
        if len(parts) == 3 and parts[2] in _BLK_MAP:
            return f"model.layers.{parts[1]}.{_BLK_MAP[parts[2]]}"
    return None


def _get_kv(reader: gguf.GGUFReader, key: str, default):
    field = reader.fields.get(key)
    if field is None:
        return default
    try:
        return field.contents()
    except Exception:
        return default


def reconstruct_hf_from_gguf(
    gguf_path: str,
    out_dir: str,
    tokenizer_dir: Optional[str] = None,
    verify_prompt: bool = True,
) -> Dict[str, object]:
    src = Path(gguf_path)
    if not src.is_file():
        raise FileNotFoundError(f"GGUF file not found: {src}")

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    reader = gguf.GGUFReader(str(src))
    arch = str(_get_kv(reader, "general.architecture", "gemma3"))
    if arch != "gemma3":
        raise ValueError(f"Expected gemma3 architecture, got: {arch}")

    block_count = int(_get_kv(reader, "gemma3.block_count", 45))
    hidden_size = int(_get_kv(reader, "gemma3.embedding_length", 640))
    intermediate_size = int(_get_kv(reader, "gemma3.feed_forward_length", 2048))
    num_heads = int(_get_kv(reader, "gemma3.attention.head_count", 4))
    num_kv_heads = int(_get_kv(reader, "gemma3.attention.head_count_kv", 1))
    head_dim = int(_get_kv(reader, "gemma3.attention.key_length", 256))
    max_pos = int(_get_kv(reader, "gemma3.context_length", 32768))
    sliding_window = int(_get_kv(reader, "gemma3.attention.sliding_window", 512))
    rms_eps = float(_get_kv(reader, "gemma3.attention.layer_norm_rms_epsilon", 1e-6))
    rope_theta = float(_get_kv(reader, "gemma3.rope.freq_base", 1000000.0))
    rope_local = float(_get_kv(reader, "gemma3.rope.freq_base_swa", 10000.0))
    bos_id = int(_get_kv(reader, "tokenizer.ggml.bos_token_id", 2))
    eos_id = int(_get_kv(reader, "tokenizer.ggml.eos_token_id", 106))
    pad_id = int(_get_kv(reader, "tokenizer.ggml.padding_token_id", 0))

    emb_t = next((t for t in reader.tensors if t.name == "token_embd.weight"), None)
    vocab_size = int(emb_t.shape[1]) if emb_t is not None and len(emb_t.shape) == 2 else 262144

    # Gemma-3 standard 5:1 sliding/full pattern (every 6th layer is full_attention)
    layer_types = [
        "full_attention" if (i + 1) % 6 == 0 else "sliding_attention"
        for i in range(block_count)
    ]

    cfg = Gemma3TextConfig(
        vocab_size=vocab_size,
        hidden_size=hidden_size,
        intermediate_size=intermediate_size,
        num_hidden_layers=block_count,
        num_attention_heads=num_heads,
        num_key_value_heads=num_kv_heads,
        head_dim=head_dim,
        max_position_embeddings=max_pos,
        sliding_window=sliding_window,
        layer_types=layer_types,
        rms_norm_eps=rms_eps,
        rope_theta=rope_theta,
        rope_local_base_freq=rope_local,
        bos_token_id=bos_id,
        eos_token_id=eos_id,
        pad_token_id=pad_id,
        tie_word_embeddings=True,
        torch_dtype="bfloat16",
    )

    with torch.device("meta"):
        meta_model = Gemma3ForCausalLM(cfg)
    expected_shapes = {k: tuple(v.shape) for k, v in meta_model.state_dict().items()}

    state_dict: Dict[str, torch.Tensor] = {}
    for t in reader.tensors:
        hf_name = _map_tensor_name(t.name)
        if hf_name is None:
            continue
        arr = gguf.quants.dequantize(t.data, t.tensor_type).astype(np.float32, copy=True)
        # Verify row-major vs GGUF shape alignment cleanly
        if hf_name in expected_shapes and tuple(arr.shape) != expected_shapes[hf_name]:
            rev_shape = tuple(reversed(tuple(int(x) for x in t.shape)))
            if arr.size == np.prod(expected_shapes[hf_name]):
                if rev_shape == expected_shapes[hf_name]:
                    arr = arr.reshape(rev_shape)
                else:
                    raise ValueError(
                        f"Shape mismatch for {t.name} -> {hf_name}: got {arr.shape}, expected {expected_shapes[hf_name]}"
                    )
            else:
                raise ValueError(f"Element count mismatch on {t.name}: {arr.size} vs {expected_shapes[hf_name]}")

        # Undo llama.cpp's Gemma-3 +1.0 RMSNorm shift in float32 before BF16 cast
        if t.name.endswith(_NORM_SUFFIXES):
            arr = arr - 1.0

        state_dict[hf_name] = torch.from_numpy(np.ascontiguousarray(arr)).to(torch.bfloat16)

    if "lm_head.weight" not in state_dict and "model.embed_tokens.weight" in state_dict:
        state_dict["lm_head.weight"] = state_dict["model.embed_tokens.weight"]

    missing = set(expected_shapes.keys()) - set(state_dict.keys())
    if missing:
        raise RuntimeError(f"Missing reconstructed tensors: {sorted(missing)}")

    model = Gemma3ForCausalLM(cfg)
    model.load_state_dict(state_dict, strict=True, assign=True)
    model.tie_weights()
    model.generation_config = GenerationConfig(
        bos_token_id=bos_id,
        eos_token_id=[1, eos_id] if eos_id != 1 else eos_id,
        pad_token_id=pad_id,
        do_sample=False,
    )
    model.save_pretrained(str(out_path), safe_serialization=True)

    # Copy tokenizer & chat template assets if supplied
    tok_src = Path(tokenizer_dir) if tokenizer_dir else None
    if tok_src and tok_src.is_dir():
        for fn in ("tokenizer.json", "tokenizer.model", "tokenizer_config.json", "chat_template.jinja", "special_tokens_map.json"):
            sp = tok_src / fn
            if sp.is_file():
                shutil.copy2(sp, out_path / fn)

    sanity_reply = ""
    if verify_prompt and (out_path / "tokenizer_config.json").is_file():
        tok = AutoTokenizer.from_pretrained(str(out_path), trust_remote_code=True)
        model.eval()
        prompt_txt = "<start_of_turn>user\nWhat is 12 * 3 + 19? Give just the number.<end_of_turn>\n<start_of_turn>model\n"
        inputs = tok(prompt_txt, return_tensors="pt")
        with torch.no_grad():
            out_ids = model.generate(**inputs, max_new_tokens=16, do_sample=False)
        gen_only = out_ids[0, inputs["input_ids"].shape[1]:]
        sanity_reply = tok.decode(gen_only, skip_special_tokens=True).strip()

    return {
        "status": "completed",
        "gguf_path": str(src),
        "hf_dir": str(out_path),
        "layers": block_count,
        "hidden_size": hidden_size,
        "vocab_size": vocab_size,
        "tensors_written": len(state_dict),
        "sanity_reply": sanity_reply,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Reconstruct Gemma-3 BF16 HF safetensors from GGUF.")
    p.add_argument("--gguf", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--tokenizer-dir", default="")
    p.add_argument("--no-verify", action="store_true")
    args = p.parse_args()
    res = reconstruct_hf_from_gguf(
        args.gguf,
        args.out,
        tokenizer_dir=args.tokenizer_dir or None,
        verify_prompt=not args.no_verify,
    )
    import json
    print(json.dumps(res, indent=2))
