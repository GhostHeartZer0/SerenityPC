# SerenityPC — Environment M Edition

Local-first desktop AI companion: llama.cpp inference, P2P encrypted mail, subagent
orchestration, autonomous research, and a training station — all running on your own hardware.

## Quick start (fresh clone)

```bat
git clone -b Environment-M https://github.com/GhostHeartZer0/SerenityPC.git
cd SerenityPC
run.bat
```

`run.bat` bootstraps everything on first launch:

1. Creates a local `.venv` (requires Python **3.10+**, 64-bit, on PATH).
2. Installs `requirements.txt`.
3. Installs the inference engine (`llama-cpp-python`) in priority order:
   local wheel (`dist/`, `wheels/`) → pinned release wheel (`System/engine_release.json`)
   → prebuilt community wheelhouses (`JamePeng` CUDA / `abetlen` Vulkan / `abetlen` CPU)
   → local patched source (`llama-cpp-python-src/`) → PyPI CPU fallback.
4. Seeds folders (`.env` stub, `System/subagents.json`, `Models/`, `Logs/`, ...).

Or run the setup manually with flags:

```bat
python setup.py --yes              :: non-interactive, auto engine choice
python setup.py --yes --cpu        :: force CPU engine
python setup.py --yes --cuda       :: build CUDA engine (needs MSVC + CMake + CUDA Toolkit)
python setup.py --yes --with-training   :: also install the heavy ML/training stack
python setup.py --help
```

## Models

Drop `.gguf` models into the `Models/` folder, then pick one in the app's model loader.
Nothing else is required — the app starts cleanly with an empty `Models/` directory.

## Optional paths

- **Extended research archive:** set `SERENITY_EXTENDED_ARCHIVE_DIR` in your environment
  (or `extended_archive_dir` in `System/config.json`). If unset and no `S:\LLM\M Data`
  drive exists, research databases fall back to `System/research/` inside the workspace.
- **PQC / encrypted storage:** uncomment `PQC_SEED` / `SERENITY_ENCRYPTED_STORAGE_KEY`
  in `.env` only if you use those features.
- **SerenityDev workspace:** `python setup.py --yes --with-serenitydev` clones and sets up
  the companion coding workspace.

## Engine distribution note

The git repo intentionally does **not** carry prebuilt wheels or the patched
`llama-cpp-python` source (both are gitignored). By default, `setup.py` uses **Path B**
(prebuilt community wheelhouses: `JamePeng/llama-cpp-python` CUDA releases when a CUDA
toolkit is detected, `abetlen/llama-cpp-python` Vulkan releases for GPU without CUDA,
and `abetlen` CPU wheels) paired with runtime Python shims in `main.py` and
`System/serenity_utils.py` (`patch_llama_chat_template_kwargs` and `inkling2_loop`
Issue `#32755` looped-core pinning / `-ub 32` guard). `System/engine_release.json`
(copy from `System/engine_release.example.json`) remains available as an optional
pinned-wheel override.

## Layout

| Path | Purpose |
|---|---|
| `main.py` | App entrypoint (GUI) |
| `run.bat` | Bootstrap + launch wrapper |
| `setup.py` | One-shot fresh-clone setup |
| `System/` | Managers (inference, STT, watchdog, PQC crypto, orchestration...) |
| `Training Station/` | Trainers, harvesters, GameRenity cartridges |
| `Models/` | Your `.gguf` models (not tracked) |
| `History/`, `Users/` | Local chat history & user state (not tracked) |
| `Tools/` | `build_engine.ps1` (manual engine rebuild), diagnostics |

## Troubleshooting

- **"Python is not installed"** — install 64-bit Python 3.10+ and tick *Add to PATH*.
- **Engine build fails on CUDA** — needs Visual Studio 2019/2022 C++ tools, CMake, and a
  CUDA Toolkit; otherwise re-run with `--cpu`.
- **`Fatal Python error: Aborted` during generation** — update to the commit that adds
  process-wide inference serialization (`4aeeee6` or later).