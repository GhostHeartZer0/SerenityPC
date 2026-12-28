import argparse
import glob
import inspect
import json
import os
import re
import shutil
import sys
import types
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_TARGET_MODULES = "q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj"
LFM_TARGET_MODULES = "q_proj,k_proj,v_proj,o_proj,in_proj,out_proj,w1,w2,w3"

_STATION_BASE = Path(__file__).resolve().parents[2]
if str(_STATION_BASE) not in sys.path:
    sys.path.insert(0, str(_STATION_BASE))

_FLUFF_FILLER_RE = re.compile(
    r"(?:certainly|sure thing|great question|good question|i(?:'d| would) be happy to help|"
    r"as an ai|hope this helps|let me know if (?:you need|there is) anything else|"
    r"feel free to ask|thanks for asking|thank you for asking|in summary|in conclusion)",
    re.IGNORECASE,
)
_THOUGHT_LEAK_RE = re.compile(
    r"</?(?:think|thought|\|content_thinking\|)>|<\|channel>thought",
    re.IGNORECASE,
)


def _is_420m_upscale(model_path: str, model_meta: Optional[Dict[str, Any]] = None) -> bool:
    low = str(model_path or "").lower()
    if "420m" in low:
        return True
    meta = model_meta if isinstance(model_meta, dict) else _read_model_meta(model_path)
    return (
        "gemma3" in str(meta.get("model_type", "")).lower()
        and int(meta.get("num_hidden_layers", 0) or 0) in (45, 48)
        and int(meta.get("hidden_size", 0) or 0) == 640
    )


def compute_fluff_trim_reward(
    source_text: str,
    completion_text: str,
    *,
    max_completion_len: int = 256,
    token_count: Optional[int] = None,
) -> Dict[str, float]:
    """GRPO reward combining critical retention, 2.5x-4.0x compression, and filler/thought penalties."""
    try:
        from System.fluff_trimmer import compute_retention_ratio
    except Exception:
        def compute_retention_ratio(src: str, cand: str) -> float:
            toks = set(re.findall(r"-?\d+(?:\.\d+)?%?|(?:[A-Za-z0-9_./:-]{3,})", src or ""))
            if not toks:
                return 1.0 if (cand or "").strip() else 0.0
            low_c = (cand or "").lower()
            hits = sum(1 for t in toks if t.lower() in low_c)
            return hits / float(len(toks))

    src = (source_text or "").strip()
    cand = (completion_text or "").strip()
    if not cand:
        return {
            "retention_score": -1.5,
            "compression_score": -1.0,
            "filler_penalty": 0.0,
            "thought_penalty": 0.0,
            "total": -2.5,
        }

    ret = float(compute_retention_ratio(src, cand))
    if ret >= 0.95:
        retention_score = 2.5 * ret
    elif ret >= 0.85:
        retention_score = 2.0 * ret - 0.8
    else:
        retention_score = -1.5 * (1.0 - ret) - 0.8

    ratio = len(src) / float(max(1, len(cand)))
    if ret < 0.85:
        compression_score = 0.0
    elif ratio < 1.05:
        compression_score = -1.0
    elif 2.5 <= ratio <= 4.0:
        compression_score = 1.5
    elif 1.5 <= ratio < 2.5:
        compression_score = 0.6 + 0.9 * (ratio - 1.5)
    elif 4.0 < ratio <= 5.5:
        compression_score = 1.5 - 0.6 * ((ratio - 4.0) / 1.5)
    else:
        compression_score = 0.3

    filler_hits = len(_FLUFF_FILLER_RE.findall(cand))
    filler_penalty = -min(1.5, 0.5 * filler_hits)
    thought_penalty = -2.0 if _THOUGHT_LEAK_RE.search(cand) else 0.0
    total = retention_score + compression_score + filler_penalty + thought_penalty
    if token_count is not None and token_count >= max_completion_len - 4:
        total *= 0.7

    return {
        "retention_score": round(retention_score, 4),
        "compression_score": round(compression_score, 4),
        "filler_penalty": round(filler_penalty, 4),
        "thought_penalty": round(thought_penalty, 4),
        "total": round(float(total), 4),
    }


def _read_model_meta(model_path: str) -> Dict[str, Any]:
    cfg_file = Path(model_path) / "config.json"
    if not cfg_file.is_file():
        return {}
    try:
        return json.loads(cfg_file.read_text(encoding="utf-8"))
    except Exception:
        return {}


def patch_lfm3_transformers_compat(model_path: str = "") -> None:
    """Apply runtime shims so LFM3/LFM3-Omni custom modules (transformers 5.12+) run on 5.5.x."""
    import torch
    import transformers.integrations as ti
    import transformers.integrations.accelerate as tia
    import transformers.masking_utils as tm
    import transformers.modeling_rope_utils as tmr
    import transformers.utils.generic as tug

    if not hasattr(ti, "use_kernel_func_from_hub_with_fallback"):
        ti.use_kernel_func_from_hub_with_fallback = lambda name, *a, **kw: ti.use_kernel_func_from_hub(name)
    if not hasattr(tia, "force_accelerate_hooks"):
        tia.force_accelerate_hooks = lambda *a, **kw: (lambda obj: obj)
    for mfn in ("create_causal_mask", "create_sliding_window_causal_mask"):
        orig = getattr(tm, mfn)
        if getattr(orig, "_lfm3_wrapped", False):
            continue
        ps = inspect.signature(orig).parameters
        if "layer_idx" not in ps:
            def _mk(fn=orig, params=ps):
                def _wrapped(*a, **kw):
                    if "input_embeds" in kw and "inputs_embeds" in params and "inputs_embeds" not in kw:
                        kw["inputs_embeds"] = kw.pop("input_embeds")
                    return fn(*a, **{k: v for k, v in kw.items() if k in params})
                _wrapped._lfm3_wrapped = True
                return _wrapped
            setattr(tm, mfn, _mk())
    if not hasattr(tm, "create_recurrent_attention_mask"):
        def _create_recurrent_attention_mask(input_embeds=None, inputs_embeds=None, attention_mask=None, **kw):
            em = input_embeds if input_embeds is not None else inputs_embeds
            if attention_mask is None:
                return None
            if attention_mask.ndim == 2 and em is not None:
                return attention_mask[:, -em.shape[1]:]
            return attention_mask
        tm.create_recurrent_attention_mask = _create_recurrent_attention_mask
    if not hasattr(tug, "accepts_precomputed_kwargs"):
        tug.accepts_precomputed_kwargs = lambda *a, **kw: (lambda obj: obj)
    if "transformers.vision_utils" not in sys.modules:
        vu = types.ModuleType("transformers.vision_utils")
        vu.get_max_seqlen = lambda cu, cfg, kwargs=None: int((kwargs or {}).get("max_seq_len", 0))
        vu.get_vision_attention_seqlens = lambda g, c, kwargs=None: (None, 0)
        vu.get_vision_position_ids = lambda g, m, kwargs=None: None
        sys.modules["transformers.vision_utils"] = vu
    if "axial" not in tmr.ROPE_INIT_FUNCTIONS:
        def _axial_rope(cfg, device=None, **kw):
            base = cfg.rope_parameters["rope_theta"]
            sd = cfg.hidden_size // cfg.num_attention_heads // 2
            return 1.0 / (base ** (torch.arange(0, sd, 2, dtype=torch.float, device=device) / sd)), 1.0
        tmr.ROPE_INIT_FUNCTIONS["axial"] = _axial_rope

    if model_path and os.path.isdir(model_path):
        py_files = glob.glob(os.path.join(model_path, "*.py"))
        if py_files:
            from transformers.dynamic_module_utils import HF_MODULES_CACHE
            mod_name = os.path.basename(os.path.abspath(model_path)).replace("-", "_hyphen_").replace(".", "_dot_")
            dst_mod_dir = os.path.join(HF_MODULES_CACHE, "transformers_modules", mod_name)
            os.makedirs(dst_mod_dir, exist_ok=True)
            for fpy in py_files:
                shutil.copy2(fpy, os.path.join(dst_mod_dir, os.path.basename(fpy)))


def resolve_hf_model_class(model_path: str):
    """Resolve exact transformers or auto_map model class (CausalLM or Multimodal/Omni)."""
    import transformers
    from transformers import AutoConfig, AutoModelForCausalLM

    patch_lfm3_transformers_compat(model_path)
    cfg = AutoConfig.from_pretrained(model_path, trust_remote_code=True)
    auto_map = getattr(cfg, "auto_map", None) or {}
    for am_key in ("AutoModelForCausalLM", "AutoModelForImageTextToText", "AutoModelForMultimodalLM", "AutoModelForSeq2SeqLM"):
        if am_key in auto_map:
            from transformers.dynamic_module_utils import get_class_from_dynamic_module
            return get_class_from_dynamic_module(auto_map[am_key], model_path)
    for arch in (getattr(cfg, "architectures", None) or []):
        cls = getattr(transformers, arch, None)
        if cls is not None:
            return cls
    return AutoModelForCausalLM


def _load_jsonl(path: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    p = Path(path)
    if not p.exists():
        return rows
    with p.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def _format_record_text(row: Dict[str, Any], tokenizer: Any = None) -> str:
    """Format a dataset row using tokenizer chat_template when available, else Instruction/Response."""
    if isinstance(row.get("text"), str) and row["text"].strip():
        return row["text"].strip()
    prompt = str(row.get("prompt") or row.get("question") or row.get("instruction") or "").strip()
    response = str(row.get("response") or row.get("answer") or row.get("output") or "").strip()
    has_tpl = bool(tokenizer is not None and getattr(tokenizer, "chat_template", None))
    if "messages" in row and isinstance(row["messages"], list):
        if has_tpl:
            try:
                has_reasoning = any(
                    isinstance(m, dict)
                    and m.get("role") == "assistant"
                    and bool(str(m.get("reasoning_content") or m.get("reasoning") or "").strip())
                    for m in row["messages"]
                )
                tpl_kw: Dict[str, Any] = {
                    "tokenize": False,
                    "add_generation_prompt": False,
                    "enable_thinking": has_reasoning,
                }
                if isinstance(row.get("tools"), list) and row["tools"]:
                    tpl_kw["tools"] = row["tools"]
                try:
                    return tokenizer.apply_chat_template(row["messages"], **tpl_kw)
                except TypeError:
                    tpl_kw.pop("enable_thinking", None)
                    return tokenizer.apply_chat_template(row["messages"], **tpl_kw)
            except Exception as exc:
                print(f"[!] WARNING: apply_chat_template failed on messages row ({exc}); falling back to plain format.")
        parts = []
        for m in row["messages"]:
            if isinstance(m, dict):
                role = str(m.get("role", "user")).capitalize()
                content = str(m.get("content", "")).strip()
                if content:
                    parts.append(f"### {role}:\n{content}")
        return "\n\n".join(parts)
    if prompt and response:
        if has_tpl:
            try:
                return tokenizer.apply_chat_template(
                    [{"role": "user", "content": prompt}, {"role": "assistant", "content": response}],
                    tokenize=False,
                    add_generation_prompt=False,
                )
            except Exception as exc:
                print(f"[!] WARNING: apply_chat_template failed on QA row ({exc}); falling back to plain format.")
        return f"### Instruction:\n{prompt}\n\n### Response:\n{response}"
    return json.dumps(row, ensure_ascii=False)


def _find_subseq(seq: List[int], needle: List[int], start: int = 0) -> int:
    n_len = len(needle)
    if n_len == 0 or start < 0:
        return -1
    limit = len(seq) - n_len + 1
    for i in range(start, limit):
        if seq[i : i + n_len] == needle:
            return i
    return -1


def build_assistant_only_labels(input_ids: List[int], tokenizer: Any) -> List[int]:
    """Build loss labels keeping ONLY assistant turns (including tool calls & turn-close tokens)
    unmasked, while masking system, user, padding, and ALL tool-response spans to -100.

    Handles Gemma 4 (`<|turn>model\\n` .. `<turn|>` with embedded `<|tool_response>...<tool_response|>`),
    Gemma 2/3 (`<start_of_turn>model\\n` .. `<end_of_turn>`), and ChatML/Qwen/LFM3
    (`<|im_start|>assistant\\n` .. `<|im_end|>` with `<tool_response>...</tool_response>`).
    """
    ids = list(input_ids)
    labels = [-100] * len(ids)
    if not ids:
        return labels

    def _enc(text: str) -> List[int]:
        return list(tokenizer.encode(text, add_special_tokens=False))

    # Candidate turn-envelope definitions: (open_marker, close_marker)
    turn_specs = [
        ("<|turn>model\n", "<turn|>"),
        ("<start_of_turn>model\n", "<end_of_turn>"),
        ("<|im_start|>assistant\n", "<|im_end|>"),
    ]
    matched_any_turn = False
    for open_str, close_str in turn_specs:
        open_ids = _enc(open_str)
        close_ids = _enc(close_str)
        if not open_ids:
            continue
        pos = _find_subseq(ids, open_ids, 0)
        if pos == -1:
            continue
        matched_any_turn = True
        while pos != -1:
            body_start = pos + len(open_ids)
            close_pos = _find_subseq(ids, close_ids, body_start) if close_ids else -1
            body_end = (close_pos + len(close_ids)) if close_pos != -1 else len(ids)
            labels[body_start:body_end] = ids[body_start:body_end]
            pos = _find_subseq(ids, open_ids, body_end)
        break

    if not matched_any_turn:
        # Unknown template: fall back to unmasking non-pad tokens so training isn't silently zero-loss,
        # but still strip any tool-response spans below.
        pad_id = getattr(tokenizer, "pad_token_id", None)
        labels = [(-100 if (pad_id is not None and tid == pad_id) else tid) for tid in ids]

    # Mask ALL tool-response blocks (critical for Gemma 4 where <|tool_response> lives inside <|turn>model)
    tool_resp_specs = [
        ("<|tool_response>", "<tool_response|>"),
        ("<tool_response>", "</tool_response>"),
    ]
    for tr_open, tr_close in tool_resp_specs:
        o_ids = _enc(tr_open)
        c_ids = _enc(tr_close)
        if not o_ids or not c_ids:
            continue
        pos = _find_subseq(ids, o_ids, 0)
        while pos != -1:
            c_pos = _find_subseq(ids, c_ids, pos + len(o_ids))
            end_pos = (c_pos + len(c_ids)) if c_pos != -1 else len(ids)
            for idx in range(pos, end_pos):
                labels[idx] = -100
            pos = _find_subseq(ids, o_ids, end_pos)

    pad_id = getattr(tokenizer, "pad_token_id", None)
    if pad_id is not None:
        for idx, tid in enumerate(ids):
            if tid == pad_id:
                labels[idx] = -100
    return labels


def dump_label_mask_preview(input_ids: List[int], labels: List[int], tokenizer: Any, max_tokens: int = 160) -> str:
    """Format a compact diagnostic dump showing MASKED vs TRAINED spans for pre-flight verification."""
    n = min(len(input_ids), len(labels))
    trained = sum(1 for i in range(n) if labels[i] != -100)
    masked = n - trained
    spans: List[str] = []
    i = 0
    shown = 0
    while i < n and shown < max_tokens:
        is_train = labels[i] != -100
        j = i
        while j < n and (labels[j] != -100) == is_train and (j - i) < 40:
            j += 1
        chunk = tokenizer.decode(input_ids[i:j], skip_special_tokens=False).replace("\n", "\\n")
        tag = "TRAIN" if is_train else "MASK "
        spans.append(f"  [{tag}] ({i:4d}..{j:4d}): {chunk[:120]}")
        shown += (j - i)
        i = j
    return f"Mask summary: total={n} trained={trained} masked={masked}\n" + "\n".join(spans)


def run_dense_training(
    config_path: str,
    dataset_path: str,
    output_adapter_dir: str,
    *,
    base_model: Optional[str] = None,
    mode: str = "sft",
    lora_rank: int = 16,
    lora_alpha: int = 32,
    lora_dropout: float = 0.0,
    target_modules: str = DEFAULT_TARGET_MODULES,
    learning_rate: float = 2e-4,
    epochs: float = 1.0,
    max_steps: int = -1,
    batch_size: int = 2,
    grad_accum: int = 4,
    max_seq_len: int = 2048,
    max_completion_len: int = 512,
    kl_beta: float = 0.02,
    load_in_4bit: bool = True,
    packing: bool = False,
    grad_ckpt: bool = True,
    save_layernorms: bool = False,
    reward_profile: str = "default",
    resume_adapter: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Run Unsloth QLoRA SFT/GRPO training or emit a dry-run manifest."""
    cfg_file = Path(config_path)
    cfg = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    students = (cfg.get("models") or {}).get("students") or []
    first_student = next(iter(students.values()), "") if isinstance(students, dict) else (students[0] if students else "")
    resolved_model = base_model or str(first_student or "")
    out_dir = Path(output_adapter_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    model_meta = _read_model_meta(resolved_model)
    model_type = str(model_meta.get("model_type") or "").lower()
    archs = [str(a) for a in (model_meta.get("architectures") or [])]
    is_lfm = model_type.startswith("lfm") or any("lfm" in a.lower() for a in archs)
    is_420m = _is_420m_upscale(resolved_model, model_meta)
    if is_420m and save_layernorms:
        print("[!] Hard Rule for 420M: forcing save_layernorms=False to protect 45L norm layout.")
        save_layernorms = False
    effective_modules = LFM_TARGET_MODULES if (is_lfm and target_modules.strip() == DEFAULT_TARGET_MODULES) else target_modules
    modules_list = [m.strip() for m in effective_modules.split(",") if m.strip()]

    manifest: Dict[str, Any] = {
        "status": "dry_run_manifest" if dry_run else "running",
        "mode": mode,
        "base_model": resolved_model,
        "dataset": dataset_path,
        "output_adapter_dir": str(out_dir),
        "hyperparams": {
            "lora_rank": lora_rank,
            "lora_alpha": lora_alpha,
            "lora_dropout": lora_dropout,
            "target_modules": modules_list,
            "learning_rate": learning_rate,
            "epochs": epochs,
            "max_steps": max_steps,
            "batch_size": batch_size,
            "grad_accum": grad_accum,
            "max_seq_len": max_seq_len,
            "load_in_4bit": load_in_4bit,
            "packing": packing,
            "grad_ckpt": grad_ckpt,
            "save_layernorms": save_layernorms,
            "reward_profile": reward_profile,
            "is_420m_upscale": is_420m,
        },
    }

    if dry_run:
        rows = _load_jsonl(dataset_path)
        manifest["dataset_rows"] = len(rows)
        (out_dir / "train_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Prepared Dense QLoRA/GRPO dry-run manifest at {out_dir / 'train_manifest.json'} ({len(rows)} rows)")
        return manifest

    if not resolved_model:
        raise ValueError("base_model is required for real Unsloth training.")
    if resolved_model.lower().endswith(".gguf"):
        raise ValueError(f"QLoRA requires an HF safetensors model directory, not a GGUF file: {resolved_model}")

    # Import unsloth BEFORE transformers/trl/peft for full kernel optimizations.
    from unsloth import FastLanguageModel
    import torch
    from datasets import Dataset
    from trl import SFTConfig, SFTTrainer

    rows = _load_jsonl(dataset_path)
    if not rows:
        raise ValueError(f"Dataset is empty or missing: {dataset_path}")

    def _attach_save_mods(target_model: Any, cfg_kw: Dict[str, Any]) -> Dict[str, Any]:
        if save_layernorms and any("post_attention_layernorm" in n for n, _ in target_model.named_modules()):
            cfg_kw["modules_to_save"] = ["post_attention_layernorm", "post_feedforward_layernorm"]
        return cfg_kw

    def _load_transformers_qlora():
        try:
            import peft.import_utils as _piu, peft.tuners.lora.torchao as _ptao
            _piu._torchao_available = False
            _ptao.is_torchao_available = lambda: False
        except Exception:
            pass
        from transformers import AutoTokenizer, BitsAndBytesConfig
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training

        cls = resolve_hf_model_class(resolved_model)
        tok = AutoTokenizer.from_pretrained(resolved_model, trust_remote_code=True)
        if tok.pad_token is None and tok.eos_token is not None:
            tok.pad_token = tok.eos_token
        comp_dtype = torch.bfloat16 if (torch.cuda.is_available() and torch.cuda.is_bf16_supported()) else torch.float16
        load_kw: Dict[str, Any] = {"trust_remote_code": True, "device_map": "auto"}
        if load_in_4bit:
            load_kw["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_use_double_quant=True,
                bnb_4bit_compute_dtype=comp_dtype,
            )
        else:
            load_kw["torch_dtype"] = comp_dtype
        m = cls.from_pretrained(resolved_model, **load_kw)
        m = prepare_model_for_kbit_training(m, use_gradient_checkpointing=grad_ckpt) if load_in_4bit else m
        if grad_ckpt and hasattr(m, "gradient_checkpointing_enable"):
            m.gradient_checkpointing_enable()
        if resume_adapter and os.path.isdir(resume_adapter):
            from peft import PeftModel
            m = PeftModel.from_pretrained(m, resume_adapter, is_trainable=True)
        else:
            lora_kw = _attach_save_mods(m, {
                "r": lora_rank,
                "lora_alpha": lora_alpha,
                "lora_dropout": lora_dropout,
                "target_modules": modules_list,
                "bias": "none",
                "task_type": "CAUSAL_LM",
            })
            m = get_peft_model(m, LoraConfig(**lora_kw))
        return m, tok

    # Unsloth 2026.10.11 lacks native LFM3 / LFM3-Omni kernels; use transformers+PEFT fallback cleanly.
    if model_type.startswith("lfm3"):
        model, tokenizer = _load_transformers_qlora()
    else:
        try:
            model, tokenizer = FastLanguageModel.from_pretrained(
                model_name=resolved_model,
                max_seq_length=max_seq_len,
                dtype=None,
                load_in_4bit=load_in_4bit,
                trust_remote_code=True,
            )
            if resume_adapter and os.path.isdir(resume_adapter):
                from peft import PeftModel
                model = PeftModel.from_pretrained(model, resume_adapter, is_trainable=True)
                if hasattr(model, "enable_input_require_grads"):
                    model.enable_input_require_grads()
                try:
                    FastLanguageModel.for_training(model)
                except Exception:
                    pass
            else:
                peft_kw = _attach_save_mods(model, {
                    "r": lora_rank,
                    "target_modules": modules_list,
                    "lora_alpha": lora_alpha,
                    "lora_dropout": lora_dropout,
                    "bias": "none",
                    "use_gradient_checkpointing": "unsloth" if grad_ckpt else False,
                    "random_state": 3407,
                })
                model = FastLanguageModel.get_peft_model(model, **peft_kw)
        except Exception as exc:
            print(f"[!] FastLanguageModel unavailable for {resolved_model} ({exc}); falling back to Transformers+PEFT QLoRA.")
            model, tokenizer = _load_transformers_qlora()

    if mode.lower() == "grpo":
        from trl import GRPOConfig, GRPOTrainer

        has_tpl = bool(getattr(tokenizer, "chat_template", None))
        prompts = []
        for r in rows:
            raw_orig_p = str(r.get("prompt") or r.get("question") or "")
            raw_p = str(r.get("prompt") or r.get("question") or _format_record_text(r, tokenizer))
            if has_tpl:
                try:
                    raw_p = tokenizer.apply_chat_template(
                        [{"role": "user", "content": raw_p}],
                        tokenize=False,
                        add_generation_prompt=True,
                    )
                except Exception:
                    pass
            default_tt = "fluff_trim" if "trim conversational pleasantries" in raw_orig_p.lower() else "general_replay"
            prompts.append({
                "prompt": raw_p,
                "answer": str(r.get("response") or r.get("answer") or ""),
                "source_text": str(r.get("source_text") or r.get("target_text") or r.get("response") or r.get("prompt") or ""),
                "task_type": str(r.get("task_type") or default_tt),
            })
        ds = Dataset.from_list(prompts)

        def _reward_fn(completions, answer=None, source_text=None, task_type=None, **kwargs):
            scores = []
            refs = answer or [""] * len(completions)
            srcs = source_text or refs
            types = task_type or ["fluff_trim"] * len(completions)
            use_fluff = (str(reward_profile or "default").strip().lower() == "fluff_trim")
            for comp, ref, src, t_type in zip(completions, refs, srcs, types):
                text = comp[0]["content"] if isinstance(comp, list) and comp else str(comp)
                tok_len = len(tokenizer.encode(text, add_special_tokens=False))
                if use_fluff and str(t_type).strip().lower() == "fluff_trim":
                    rw = compute_fluff_trim_reward(
                        src or ref,
                        text,
                        max_completion_len=max_completion_len,
                        token_count=tok_len,
                    )
                    scores.append(float(rw["total"]))
                    continue
                ref_s = str(ref or "")
                ref_words = set(re.findall(r"[a-z0-9]{3,}", ref_s.lower()))
                out_words = set(re.findall(r"[a-z0-9]{3,}", text.lower()))
                if ref_words:
                    hits = len(ref_words & out_words)
                    rec = hits / len(ref_words)
                    prec = hits / max(len(out_words), 1)
                    f1 = (2.0 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
                else:
                    f1 = 0.5
                if use_fluff:
                    # General-replay preservation: reward substantive adherence, penalize empty/collapsed outputs
                    stripped = text.strip()
                    score = 2.0 * f1
                    if len(stripped) < 25:
                        score -= 2.0
                    elif len(stripped) >= max(40, int(0.6 * len(ref_s))):
                        score += 1.0
                    if _THOUGHT_LEAK_RE.search(text):
                        score -= 2.0
                else:
                    score = f1
                if tok_len >= max_completion_len - 4:
                    score *= 0.7
                scores.append(float(score))
            return scores

        grpo_cfg_params = inspect.signature(GRPOConfig.__init__).parameters
        grpo_kw: Dict[str, Any] = {
            "output_dir": str(out_dir),
            "learning_rate": learning_rate,
            "per_device_train_batch_size": batch_size,
            "gradient_accumulation_steps": grad_accum,
            "num_train_epochs": epochs,
            "max_steps": max_steps if max_steps > 0 else -1,
            "logging_steps": 1,
            "save_strategy": "no",
            "report_to": "none",
        }
        if "max_completion_length" in grpo_cfg_params:
            grpo_kw["max_completion_length"] = max_completion_len
        if "beta" in grpo_cfg_params:
            grpo_kw["beta"] = kl_beta
        if "max_grad_norm" in grpo_cfg_params:
            grpo_kw["max_grad_norm"] = 1.0
        if "bf16" in grpo_cfg_params:
            grpo_kw["bf16"] = bool(torch.cuda.is_available() and torch.cuda.is_bf16_supported())
        if "fp16" in grpo_cfg_params:
            grpo_kw["fp16"] = bool(torch.cuda.is_available() and not torch.cuda.is_bf16_supported())
        grpo_args = GRPOConfig(**grpo_kw)
        trainer = GRPOTrainer(
            model=model,
            processing_class=tokenizer,
            reward_funcs=[_reward_fn],
            args=grpo_args,
            train_dataset=ds,
        )
    else:
        raw_texts = [_format_record_text(r, tokenizer) for r in rows]
        sft_cfg_params = inspect.signature(SFTConfig.__init__).parameters
        bos = getattr(tokenizer, "bos_token", None) or ""
        if "add_special_tokens" not in sft_cfg_params and bos:
            # SFTTrainer's default tokenizer call prepends bos_token; strip template's leading bos to prevent <bos><bos>.
            raw_texts = [t[len(bos):] if t.startswith(bos) else t for t in raw_texts]
        texts = [{"text": t} for t in raw_texts]
        ds = Dataset.from_list(texts)
        sft_kw: Dict[str, Any] = {
            "output_dir": str(out_dir),
            "dataset_text_field": "text",
            "packing": packing,
            "per_device_train_batch_size": batch_size,
            "gradient_accumulation_steps": grad_accum,
            "learning_rate": learning_rate,
            "num_train_epochs": epochs,
            "max_steps": max_steps if max_steps > 0 else -1,
            "logging_steps": 1,
            "save_strategy": "no",
            "report_to": "none",
            "bf16": bool(torch.cuda.is_available() and torch.cuda.is_bf16_supported()),
            "fp16": bool(torch.cuda.is_available() and not torch.cuda.is_bf16_supported()),
        }
        if "add_special_tokens" in sft_cfg_params:
            sft_kw["add_special_tokens"] = False
        if "max_seq_length" in sft_cfg_params:
            sft_kw["max_seq_length"] = max_seq_len
        elif "max_length" in sft_cfg_params:
            sft_kw["max_length"] = max_seq_len
        sft_args = SFTConfig(**sft_kw)
        sft_tr_params = inspect.signature(SFTTrainer.__init__).parameters
        tok_key = "processing_class" if "processing_class" in sft_tr_params else "tokenizer"
        trainer = SFTTrainer(
            model=model,
            train_dataset=ds,
            args=sft_args,
            **{tok_key: tokenizer},
        )
        # Apply strict span-based loss masking (Gemma 4 <|turn> + <|tool_response>, Gemma 2/3, ChatML)
        sample = raw_texts[0] if raw_texts else ""
        has_known_tpl = any(
            m in sample for m in ("<|turn>model", "<start_of_turn>model", "<|im_start|>assistant")
        )
        if has_known_tpl and getattr(trainer, "train_dataset", None) is not None:
            def _mask_batch(batch: Dict[str, Any]) -> Dict[str, Any]:
                batch_ids = batch.get("input_ids") or []
                batch["labels"] = [build_assistant_only_labels(ids, tokenizer) for ids in batch_ids]
                return batch
            try:
                trainer.train_dataset = trainer.train_dataset.map(_mask_batch, batched=True)
                if len(trainer.train_dataset) > 0:
                    ex0 = trainer.train_dataset[0]
                    if "input_ids" in ex0 and "labels" in ex0:
                        print("[MASK VERIFY]\n" + dump_label_mask_preview(ex0["input_ids"], ex0["labels"], tokenizer, max_tokens=120))
            except Exception as exc:
                print(f"[!] WARNING: Span loss-masking map failed ({exc}); trying unsloth train_on_responses_only fallback.")
                try:
                    from unsloth.chat_templates import train_on_responses_only
                    if "<|turn>model" in sample:
                        trainer = train_on_responses_only(trainer, instruction_part="<|turn>user\n", response_part="<|turn>model\n")
                    elif "<start_of_turn>model" in sample:
                        trainer = train_on_responses_only(trainer, instruction_part="<start_of_turn>user\n", response_part="<start_of_turn>model\n")
                    elif "<|im_start|>assistant" in sample:
                        trainer = train_on_responses_only(trainer, instruction_part="<|im_start|>user\n", response_part="<|im_start|>assistant\n")
                except Exception as exc2:
                    print(f"[!] WARNING: train_on_responses_only fallback failed ({exc2}).")

    train_result = trainer.train()
    model.save_pretrained(str(out_dir))
    tokenizer.save_pretrained(str(out_dir))

    manifest["status"] = "completed"
    manifest["dataset_rows"] = len(rows)
    manifest["metrics"] = dict(getattr(train_result, "metrics", {}) or {})
    (out_dir / "train_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Completed Dense QLoRA ({mode}) training -> {out_dir}")
    return manifest


def _parse_bool(val: str) -> bool:
    return str(val).strip().lower() in {"1", "true", "yes", "on"}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Unsloth QLoRA / GRPO trainer")
    p.add_argument("--config", required=True)
    p.add_argument("--dataset", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--base-model", default=None)
    p.add_argument("--mode", default="sft", choices=["sft", "grpo"])
    p.add_argument("--lora-rank", type=int, default=16)
    p.add_argument("--lora-alpha", type=int, default=32)
    p.add_argument("--lora-dropout", type=float, default=0.0)
    p.add_argument("--target-modules", default=DEFAULT_TARGET_MODULES)
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--epochs", type=float, default=1.0)
    p.add_argument("--max-steps", type=int, default=-1)
    p.add_argument("--batch-size", type=int, default=2)
    p.add_argument("--grad-accum", type=int, default=4)
    p.add_argument("--max-seq-len", type=int, default=2048)
    p.add_argument("--max-completion-len", type=int, default=512)
    p.add_argument("--kl-beta", type=float, default=0.02)
    p.add_argument("--load-in-4bit", default="true")
    p.add_argument("--packing", default="false")
    p.add_argument("--grad-ckpt", default="true")
    p.add_argument("--save-layernorms", default="false")
    p.add_argument("--reward-profile", default="default", choices=["default", "fluff_trim"])
    p.add_argument("--resume-adapter", default="")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    run_dense_training(
        args.config,
        args.dataset,
        args.output,
        base_model=args.base_model,
        mode=args.mode,
        lora_rank=args.lora_rank,
        lora_alpha=args.lora_alpha,
        lora_dropout=args.lora_dropout,
        target_modules=args.target_modules,
        learning_rate=args.lr,
        epochs=args.epochs,
        max_steps=args.max_steps,
        batch_size=args.batch_size,
        grad_accum=args.grad_accum,
        max_seq_len=args.max_seq_len,
        max_completion_len=args.max_completion_len,
        kl_beta=args.kl_beta,
        load_in_4bit=_parse_bool(args.load_in_4bit),
        packing=_parse_bool(args.packing),
        grad_ckpt=_parse_bool(args.grad_ckpt),
        save_layernorms=_parse_bool(args.save_layernorms),
        reward_profile=args.reward_profile,
        resume_adapter=args.resume_adapter or None,
        dry_run=args.dry_run,
    )
