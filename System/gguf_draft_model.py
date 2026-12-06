import numpy as np

class GgufDraftModel:
    """Wraps a secondary Llama model to act as a speculator draft model for llama-cpp-python."""
    def __init__(self, draft_model_path, n_gpu_layers=0, n_ctx=2048):
        from llama_cpp import Llama
        try:
            from System.serenity_utils import HardwareProfile
            draft_threads = HardwareProfile.get_optimal_threads(is_draft=True)
        except Exception:
            draft_threads = 2

        # Load the assistant draft model with lightweight settings
        self.draft_llm = Llama(
            model_path=draft_model_path,
            n_gpu_layers=n_gpu_layers,
            n_ctx=n_ctx,
            n_threads=draft_threads, # Dynamic lightweight thread allocation
            n_batch=512,
            verbose=False
        )
        self.num_pred_tokens = 5  # Standard speculative sequence length
        self._cached_tokens = []

    def __call__(self, input_ids, **kwargs):
        # input_ids is a numpy array of tokens generated so far
        tokens_list = input_ids.tolist() if hasattr(input_ids, "tolist") else list(input_ids)
        if not tokens_list:
            return np.array([], dtype=np.intc)

        max_ctx = max(1, self.draft_llm.n_ctx() - self.num_pred_tokens)
        if len(tokens_list) > max_ctx:
            tokens_list = tokens_list[-max_ctx:]

        # Incremental prefix cache: reuse shared KV prefix instead of full reset + eval
        lcp = 0
        limit = min(len(self._cached_tokens), len(tokens_list))
        while lcp < limit and self._cached_tokens[lcp] == tokens_list[lcp]:
            lcp += 1

        if lcp == 0:
            self.draft_llm.reset()
            self.draft_llm.eval(tokens_list)
        else:
            if lcp < len(self._cached_tokens):
                ctx = getattr(self.draft_llm, "_ctx", None)
                if ctx is not None and hasattr(ctx, "kv_cache_seq_rm"):
                    ctx.kv_cache_seq_rm(-1, lcp, -1)
                    if hasattr(self.draft_llm, "n_tokens"):
                        self.draft_llm.n_tokens = lcp
                else:
                    self.draft_llm.reset()
                    lcp = 0

            suffix = tokens_list[lcp:]
            if not suffix:
                # Re-eval final token so sample() has fresh logits
                pos = len(tokens_list) - 1
                ctx = getattr(self.draft_llm, "_ctx", None)
                if ctx is not None and hasattr(ctx, "kv_cache_seq_rm"):
                    ctx.kv_cache_seq_rm(-1, pos, -1)
                    if hasattr(self.draft_llm, "n_tokens"):
                        self.draft_llm.n_tokens = pos
                    suffix = [tokens_list[-1]]
                else:
                    self.draft_llm.reset()
                    suffix = tokens_list
            if suffix:
                self.draft_llm.eval(suffix)

        # Sample next tokens greedily from draft model
        drafted_tokens = []
        for _ in range(self.num_pred_tokens):
            tok = self.draft_llm.sample(temp=0.0) # Greedy sampling
            drafted_tokens.append(tok)
            self.draft_llm.eval([tok])

        self._cached_tokens = list(tokens_list) + drafted_tokens
        return np.array(drafted_tokens, dtype=np.intc)
