import os
import sys
import json
import re
from pathlib import Path
from typing import List, Dict, Any, Optional


class ProposerAgent:
    """
    Dr. Zero Proposer Agent.
    Uses teacher_proposer GGUF (when configured and present) to formulate readable,
    self-contained test prompts & gold references from harvested seeds, with a clean
    readable prose fallback.
    """

    def __init__(self, teacher_model_path: Optional[str] = None):
        self.teacher_model_path = teacher_model_path

    @staticmethod
    def _sanitize_text(text: str) -> str:
        if not text:
            return ""
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(text))
        return re.sub(r"[ \t]+", " ", text).strip()

    @staticmethod
    def _is_readable(text: str, min_words: int = 8) -> bool:
        if not text or len(text) < 35:
            return False
        alnum_space = sum(1 for c in text if c.isalnum() or c in " .,;:'\"-?!()\n/")
        if (alnum_space / len(text)) < 0.78:
            return False
        return len(re.findall(r"[A-Za-z]{2,}", text)) >= min_words

    @staticmethod
    def _strip_thoughts_and_fences(raw: str) -> str:
        cleaned = re.sub(r"(?is)<think>.*?</think>", "", raw or "")
        cleaned = re.sub(r"(?is)<\|channel>thought.*?<channel\|>", "", cleaned)
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned.strip(), flags=re.IGNORECASE)
        return cleaned.strip()

    @staticmethod
    def _clean_standalone_prompt(prompt: str, domain: str = "general") -> str:
        """Strip context-dependent lead-ins and ensure the prompt is standalone."""
        p = re.sub(
            r"^(?:based on|according to|from|in)\s+(?:the\s+)?(?:provided|given|above|following)\s+"
            r"(?:text|passage|excerpt|records?|description|context|developer insights?|events?)\s*,?\s*",
            "",
            prompt.strip(),
            flags=re.IGNORECASE,
        )
        p = re.sub(r"\b(?:in|from)\s+the\s+provided\s+(?:text|passage|records?)\b", "", p, flags=re.IGNORECASE).strip()
        if p:
            p = p[0].upper() + p[1:]
        is_short_label = (
            bool(domain)
            and domain not in ("general", "custom_knowledge")
            and len(domain) <= 48
            and "\n" not in domain
            and not re.search(r"[.!?]", domain)
        )
        if is_short_label and domain.lower() not in p.lower():
            p = f"[{domain}] {p}"
        return p

    @staticmethod
    def build_proposer_prompt(seed_chunk: str, domain: str = "general") -> str:
        return (
            f"You are the Dr. Zero Proposer Agent for domain: '{domain}'.\n"
            f"Given the reference seed knowledge below, formulate 1 clear, self-contained, closed-book "
            f"question or task that tests rigorous reasoning or factual/technical precision "
            f"(do NOT copy raw HTML/artifacts; write natural English), along with a concise gold reference answer.\n"
            f"STRICT RULES:\n"
            f"- NEVER use phrases like 'Based on the provided text', 'According to the passage', 'In the provided records', or 'the speaker'.\n"
            f"- Explicitly name the exact character, quest, item, boss, mechanic, or location in the question so a reader without the seed passage can answer it.\n\n"
            f"Seed Reference:\n\"\"\"\n{seed_chunk[:1400]}\n\"\"\"\n\n"
            f"Output strictly valid JSON with no extraneous text:\n"
            f'{{"prompt": "...", "reference": "...", "complexity_depth": 3}}'
        )

    def generate_proposals_with_llm(
        self,
        seed_records: List[Dict[str, Any]],
        domain: str = "general",
        max_proposals: int = 10,
    ) -> List[Dict[str, Any]]:
        """Uses teacher_proposer GGUF via llama_cpp or local llama-server to synthesize readable prompts & references."""
        if not self.teacher_model_path or not os.path.exists(self.teacher_model_path):
            print(f"[!] teacher_proposer not found at '{self.teacher_model_path}'; using varied offline fallback.")
            return []

        proposals: List[Dict[str, Any]] = []
        llm = None
        srv_proc = None
        srv_url = ""
        srv_tok = ""
        try:
            try:
                from System.serenity_utils import HardwareProfile
                HardwareProfile.initialize_gpu_acceleration()
                from llama_cpp import Llama
                print(f"[*] ProposerAgent loading teacher model: {os.path.basename(self.teacher_model_path)}...")
                llm = Llama(model_path=self.teacher_model_path, n_ctx=2048, n_gpu_layers=8, verbose=False)
            except Exception:
                import secrets, socket, subprocess, time, urllib.request
                cfg_srv = None
                cfg_path = Path(__file__).resolve().parent.parent / "station_config.json"
                if cfg_path.exists():
                    try:
                        cfg_srv = json.loads(cfg_path.read_text(encoding="utf-8")).get("runtimes", {}).get("llama_server")
                    except Exception:
                        cfg_srv = None
                srv_exe = Path(cfg_srv) if cfg_srv else Path("C:/Users/ccrg6/.unsloth/llama.cpp/build/bin/Release/llama-server.exe")
                if not srv_exe.exists():
                    return []
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.bind(("127.0.0.1", 0))
                    port = s.getsockname()[1]
                srv_tok = secrets.token_urlsafe(24)
                srv_url = f"http://127.0.0.1:{port}"
                cmd = [str(srv_exe), "-m", self.teacher_model_path, "--host", "127.0.0.1", "--port", str(port), "--api-key", srv_tok, "--no-webui", "--no-chat-input-special", "-ngl", "8", "-c", "2048", "--reasoning-budget", "128"]
                if "26b" in self.teacher_model_path.lower():
                    cmd += ["-ot", "exps=CPU"]
                srv_proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                ready = False
                for _ in range(50):
                    if srv_proc.poll() is not None:
                        break
                    try:
                        req_h = urllib.request.Request(f"{srv_url}/health", headers={"Authorization": f"Bearer {srv_tok}"})
                        with urllib.request.urlopen(req_h, timeout=1) as rh:
                            if rh.status == 200:
                                ready = True
                                break
                    except Exception:
                        time.sleep(0.5)
                if not ready:
                    return []

            for i, rec in enumerate(seed_records):
                if len(proposals) >= max_proposals:
                    break
                content = self._sanitize_text(rec.get("content") or rec.get("insight") or rec.get("task_description") or "")
                if not self._is_readable(content, min_words=12):
                    continue
                try:
                    prompt_txt = self.build_proposer_prompt(content, domain=domain)
                    if llm is not None:
                        resp = llm.create_chat_completion(
                            messages=[{"role": "user", "content": prompt_txt}],
                            temperature=0.4,
                            max_tokens=512,
                        )
                        raw_out = resp["choices"][0]["message"]["content"]
                    else:
                        import urllib.request
                        payload = json.dumps({"messages": [{"role": "user", "content": prompt_txt}], "temperature": 0.4, "max_tokens": 512}).encode("utf-8")
                        req = urllib.request.Request(f"{srv_url}/v1/chat/completions", data=payload, headers={"Content-Type": "application/json", "Authorization": f"Bearer {srv_tok}"})
                        with urllib.request.urlopen(req, timeout=45) as r_http:
                            resp = json.loads(r_http.read().decode("utf-8"))
                        raw_out = str((resp.get("choices") or [{}])[0].get("message", {}).get("content") or "")
                    cleaned = self._strip_thoughts_and_fences(raw_out)
                    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
                    if not match:
                        continue
                    parsed = json.loads(match.group(0))
                    q = self._clean_standalone_prompt(self._sanitize_text(parsed.get("prompt", "")), domain=domain)
                    ref = self._sanitize_text(parsed.get("reference", ""))
                    if self._is_readable(q, min_words=6) and self._is_readable(ref, min_words=4):
                        proposals.append({
                            "id": f"prop_{domain}_{i+1:04d}",
                            "domain": domain,
                            "seed_source": rec.get("source") or rec.get("source_zim") or "internal",
                            "prompt": q,
                            "reference": ref,
                        })
                        print(f"    -> Proposed {len(proposals)}/{max_proposals} readable prompt(s)")
                except Exception:
                    continue
        except Exception as e:
            print(f"[!] ProposerAgent LLM error ({e}); falling back to offline.")
        finally:
            if llm is not None:
                try:
                    del llm
                except Exception:
                    pass
            if srv_proc is not None and srv_proc.poll() is None:
                try:
                    srv_proc.terminate()
                    srv_proc.wait(timeout=3)
                except Exception:
                    try:
                        srv_proc.kill()
                    except Exception:
                        pass
        return proposals

    _OFFLINE_TEMPLATES = (
        "Explain the core mechanism and practical implications of the following{focus}:\n{excerpt}",
        "Identify potential edge cases, failure modes, or constraints in this scenario{focus}:\n{excerpt}",
        "How would you apply or troubleshoot the behavior described below{focus}?\n{excerpt}",
        "Compare the trade-offs and design intent behind the following concept{focus}:\n{excerpt}",
        "Break down step by step how the following works and what assumptions it relies on{focus}:\n{excerpt}",
        "Summarize the key requirement below and give a concrete example of correct usage{focus}:\n{excerpt}",
    )

    def generate_proposals_offline(
        self,
        seed_records: List[Dict[str, Any]],
        domain: str = "general",
    ) -> List[Dict[str, Any]]:
        """
        Creates varied, readable candidate test tasks from sanitized seeds without an LLM.
        Filters out binary/corrupt chunks so gibberish never reaches a test bank.
        """
        focus = f" ({domain})" if domain and domain not in ("general", "custom_knowledge") else ""
        proposals: List[Dict[str, Any]] = []
        for i, rec in enumerate(seed_records):
            content = self._sanitize_text(rec.get("content") or rec.get("insight") or rec.get("task_description") or "")
            if not self._is_readable(content, min_words=12):
                continue
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", content) if len(s.strip()) >= 25]
            excerpt = " ".join(sentences[:2])[:420] if sentences else content[:420]
            tmpl = self._OFFLINE_TEMPLATES[len(proposals) % len(self._OFFLINE_TEMPLATES)]
            proposals.append({
                "id": f"prop_{domain}_{i+1:04d}",
                "domain": domain,
                "seed_source": rec.get("source") or rec.get("source_zim") or "internal",
                "raw_seed": content[:1200],
                "prompt": tmpl.format(focus=focus, excerpt=excerpt),
                "reference": content[:1500],
            })
        return proposals
