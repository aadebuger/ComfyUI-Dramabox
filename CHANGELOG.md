# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.2] - 2026-05-27

### Changed
- **Split requirements**: the CLI is now strictly **websocket-client-only**.
  - `requirements.txt` (top-level) → only `soundfile>=0.12` for the node
    generator (AUDIO ↔ wav round-trip).
  - `cli/requirements.txt` (new) → only `websocket-client>=1.7`.
- `scripts/install_deps.sh` installs both, so the server venv still works as a
  CLI driver for smoke/dev. On a separate client machine you only need
  `pip install websocket-client` — no soundfile, no torch, no ComfyUI install.
- `cli/dramabox_cli.py` docstring documents the standalone-portable workflow:
  copy two files, install one dep, run. Removed unused `import io`.

### Why
Lets you drive a remote Dramabox-equipped ComfyUI server from a laptop /
scheduler / CI runner without dragging the full GPU stack along.

## [0.1.1] - 2026-05-27

### Fixed
- **DramaboxLoader auto-resolves weight paths from HF cache.** Upstream
  `TTSServer.__init__` defaults to `ltx-2.3-22b-dev-audio-only-v13-merged.safetensors`
  and `ltx-2.3-22b-dev.safetensors`, which don't exist — those are internal
  Resemble names. The HF distribution renames them to `dramabox-dit-v1.safetensors`
  and `dramabox-audio-components.safetensors`. The loader now resolves both from
  `$HF_HOME/hub/models--ResembleAI--Dramabox/snapshots/<hash>/` and passes them as
  `checkpoint=` / `full_checkpoint=` kwargs. No more symlinks or
  `LTX_FULL_CHECKPOINT` env vars required.
- **`scripts/install_deps.sh` pins current torch version** in the override file
  before installing upstream `requirements.txt`, preventing upstream torch
  pins from silently downgrading and breaking torchvision/torchaudio/xformers
  ABI (v3 playbook §3 mode G).
- **`scripts/install_deps.sh` runs a torch-family import verification** after
  install and prints a directed fix command if any of `torch`, `torchvision`,
  `torchaudio`, `xformers`, or `bitsandbytes` fail to import.
- **`scripts/download_models.sh` creates defensive symlinks** under
  `dramabox_source/models/` for the upstream's hardcoded filenames. The
  Loader no longer needs them, but they make `src/inference.py` direct
  invocation work too.

### Added
- `DramaboxLoader` exposes `compile_model` (default `False`) and `bnb_4bit`
  (default `True`) as node inputs.  `compile_model=False` is the new default
  because torch.compile adds 3-5 minutes to the FIRST generation, which
  surprised users; for batch / long-running servers set it back to `True` to
  cut steady-state from ~270 s to ~25 s on Ampere.
- `INSTALL_NOTES.md` Dramabox-specific gotcha list:
  - **G1**: torch family ABI drift (v3 §3 mode G) — full Stage-1 traceback + fix
  - **G2**: file-name mismatch between upstream defaults and HF distribution
  - **G3**: torch.compile cold-start cost on first generation
  - **G4**: bitsandbytes is required (Gemma 4-bit), not optional
- `dtype` is now passed through to `TTSServer(dtype=...)` instead of being
  ignored.

### Notes
- v0.1.0 → 0.1.1 upgrade: drop in over the existing install. If you ran the
  manual symlink workaround, the new symlinks created by `download_models.sh`
  are idempotent and won't conflict.

## [0.1.0] - 2026-05-27

### Added
- Initial release. Three nodes: `DramaboxLoader`, `DramaboxGenerate`,
  `DramaboxVoiceRefFromPath`. CLI single-shot + batch drivers. uv-based
  install + hf download scripts.
