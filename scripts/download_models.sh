#!/usr/bin/env bash
# Download Dramabox weights + Gemma text encoder into HF cache.
#
# v0.1.1 changes:
#   * After download, create symlinks in dramabox_source/models/ for the
#     upstream's hardcoded filenames. This is a defensive fallback for the
#     case where the Loader's HF cache auto-resolve doesn't run (e.g.
#     someone calls upstream inference.py directly).
#   * Print LTX_FULL_CHECKPOINT export hint.
#
# Run in foreground (or inside `tmux new -s dl`) — do NOT nohup, per v3 §14.
# `hf download` resumes on Ctrl-C re-run.
#
# Disk: ~17 GB total
#   * ResembleAI/Dramabox            ~8.5 GB (dit + audio components)
#   * unsloth/gemma-3-12b-it-bnb-4bit ~8 GB
#
# We do NOT download Lightricks/LTX-2.3 (~44 GB) — Dramabox's audio-only TTS
# does NOT need it, despite the upstream code's misleading default filenames.
set -euo pipefail

export HF_HOME="${HF_HOME:-/mnt/modelall/hf_cache}"
unset HF_HUB_ENABLE_HF_TRANSFER  # deprecated, v3 §2.5

mkdir -p "$HF_HOME"
PKG_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
echo "[download_models] HF_HOME=$HF_HOME"
echo "[download_models] PKG_ROOT=$PKG_ROOT"

# Decide which hf binary (v3 §2.5)
if command -v hf >/dev/null 2>&1; then
    HF="hf"
else
    HF="huggingface-cli"
    echo "[download_models] WARN: 'hf' not on PATH, falling back to deprecated 'huggingface-cli'"
fi

echo "[download_models] downloading ResembleAI/Dramabox (~8.5 GB)"
$HF download ResembleAI/Dramabox --max-workers 8

echo "[download_models] downloading unsloth/gemma-3-12b-it-bnb-4bit (~8 GB)"
$HF download unsloth/gemma-3-12b-it-bnb-4bit --max-workers 8

# --- v0.1.1: defensive symlinks for upstream's hardcoded filenames -----
echo "[download_models] creating defensive symlinks under dramabox_source/models/"

DIT=$(find "$HF_HOME" -path "*ResembleAI*Dramabox*" \
    -name "dramabox-dit-v1.safetensors" 2>/dev/null | head -1)
COMP=$(find "$HF_HOME" -path "*ResembleAI*Dramabox*" \
    -name "dramabox-audio-components.safetensors" 2>/dev/null | head -1)

if [[ -z "$DIT" || -z "$COMP" ]]; then
    echo "[download_models] WARN: dramabox files not located in cache"
    echo "  DIT  = ${DIT:-<not found>}"
    echo "  COMP = ${COMP:-<not found>}"
else
    echo "[download_models] DIT  = $DIT"
    echo "[download_models] COMP = $COMP"
    MODELS_DIR="$PKG_ROOT/dramabox_source/models"
    mkdir -p "$MODELS_DIR"
    cd "$MODELS_DIR"
    # DiT — single canonical filename from inference_server.py:123
    ln -sf "$DIT" ltx-2.3-22b-dev-audio-only-v13-merged.safetensors
    # Audio components — multiple candidate names seen across upstream files
    ln -sf "$COMP" ltx-2.3-22b-dev.safetensors
    ln -sf "$COMP" ltx-2.3-22b-distilled.safetensors
    ln -sf "$COMP" dramabox-audio-components.safetensors
    echo "[download_models] symlinks:"
    ls -la "$MODELS_DIR"
fi

cat <<'TAIL'

[download_models] DONE.

For ComfyUI-Dramabox nodes — nothing else needed; the Loader auto-resolves
from HF cache.

For direct upstream CLI use (src/inference.py), also export:
    export LTX_FULL_CHECKPOINT="${HF_HOME}/.../dramabox-audio-components.safetensors"

Cache layout:
TAIL
find "$HF_HOME" -maxdepth 3 -type d -name "models--*" | head -20
