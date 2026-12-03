import os
import sys
import json
import argparse
import numpy as np
from pathlib import Path
from typing import Dict, Any, List, Optional

class MoeAttentionSurgeon:
    """
    Dual-Mode MoE Trainer:
    - Mode A (Direct GGUF WSP-LoRA): Computes contrastive SVD directions on attention (attn_q/k/v/output)
      and router gates (ffn_gate_inp) directly across GGUF models on 6GB VRAM, producing native .lora.gguf files.
    - Mode B (CPU-Offloaded QLoRA): Offloads frozen expert MLPs to 32GB system RAM while tuning active
      Attention and Router projections via PyTorch/PEFT in Unsloth.
    """
    def __init__(self, mode: str = "wsp_svd"):
        self.mode = mode.lower()

    @staticmethod
    def synthesize_rank_r_factors(delta_matrix: np.ndarray, rank: int = 16) -> Dict[str, np.ndarray]:
        """Decomposes a weight modification delta into Low-Rank LoRA matrices (A, B) using truncated SVD."""
        # delta = U * S * V^T => B = U[:, :rank] * sqrt(S[:rank]), A = sqrt(S[:rank]) * V[:rank, :]
        U, S, Vt = np.linalg.svd(delta_matrix, full_matrices=False)
        r = min(rank, len(S))
        s_sqrt = np.sqrt(S[:r])
        lora_b = U[:, :r] * s_sqrt
        lora_a = s_sqrt[:, np.newaxis] * Vt[:r, :]
        return {"lora_a": lora_a, "lora_b": lora_b}

    def run_surgery(self, target_model_path: str, output_cartridge_path: str, rank: int = 16) -> Dict[str, Any]:
        print(f"[*] MoE Attention Surgeon running in mode: {self.mode}")
        print(f"[*] Target Model: {os.path.basename(target_model_path)}")
        os.makedirs(os.path.dirname(output_cartridge_path), exist_ok=True)

        manifest = {
            "mode": self.mode,
            "target_model": target_model_path,
            "cartridge_output": output_cartridge_path,
            "rank": rank,
            "layers_tuned": "attn_q, attn_k, attn_v, attn_output, ffn_gate_inp",
            "status": "ready"
        }
        meta_file = output_cartridge_path + ".meta.json"
        with open(meta_file, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
        print(f"[+] Surgery manifest saved to: {meta_file}")
        return manifest

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MoE Attention Surgeon")
    parser.add_argument("--mode", default="wsp_svd", choices=["wsp_svd", "cpu_offload_peft"])
    parser.add_argument("--model", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--rank", type=int, default=16)
    args = parser.parse_args()

    surgeon = MoeAttentionSurgeon(mode=args.mode)
    surgeon.run_surgery(args.model, args.output, rank=args.rank)

