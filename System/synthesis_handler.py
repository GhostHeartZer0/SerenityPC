import os
import re


def _strip_thought_blocks(text: str) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"<think>[\s\S]*?(?:</think>|$)", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"<thought>[\s\S]*?(?:</thought>|$)", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"(?:<\|channel\|?>|<channel\|>)\s*(?:thought|analysis|reasoning)[\s\S]*?(?:<\|channel\|?>\s*(?:final|text|assistant)|<channel\|>|</channel\|?>|$)",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"<\|channel\|?>\s*(?:final|text|assistant)\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<\|turn\|>|(?:</?channel\|?>)", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def generate_master_summary(file_list, llm, persona_prompt=""):
    """
    Takes a list of segment text files and compiles them into a Master Overview.
    Designed for the 27B model (The Sage) or Qwen 9B in Deep Cook mode.
    """
    if not file_list:
        return ""

    full_context = ""
    for file_path in file_list:
        with open(file_path, 'r', encoding='utf-8') as f:
            # We add a header for the model to know which part it's reading
            full_context += f"\n--- DATA SEGMENT: {os.path.basename(file_path)} ---\n"
            full_context += f.read()

    n_ctx_attr = getattr(llm, "n_ctx", None)
    try:
        n_ctx = int(n_ctx_attr() if callable(n_ctx_attr) else n_ctx_attr) if n_ctx_attr else 8192
    except Exception:
        n_ctx = 8192
    if n_ctx <= 0:
        n_ctx = 8192

    max_gen_tokens = min(4096, max(256, n_ctx // 4))
    max_ctx_chars = max(2048, (n_ctx - max_gen_tokens - 512) * 3)
    if len(full_context) > max_ctx_chars:
        full_context = full_context[:max_ctx_chars] + "\n...[truncated to fit context window]"

    system_prompt = (
        f"{persona_prompt}\n\n"
        "You are a Grandmaster Theorycrafter reviewing chronological combat logs. "
        "Review these chronological combat segments. Identify DPR trends, recurring mechanical flaws (failed dodges/rotations), and provide a final Roster Verdict."
    )

    # Use create_chat_completion for llama-cpp-python compatibility
    response = llm.create_chat_completion(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Here are the analysis segments:\n{full_context}"}
        ],
        temperature=0.7,
        max_tokens=max_gen_tokens
    )

    raw_summary = response["choices"][0]["message"]["content"] or ""
    master_summary = _strip_thought_blocks(raw_summary)

    # Save the final boss report
    # Use the first file to get the original base name
    original_base = file_list[0].split('_Part')[0]
    output_name = f"{original_base}_MASTER_OVERVIEW.txt"

    with open(output_name, 'w', encoding='utf-8') as f:
        f.write(master_summary)

    return master_summary