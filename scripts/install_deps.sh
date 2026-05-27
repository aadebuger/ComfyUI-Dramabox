#!/usr/bin/env bash
# Install Dramabox deps into the ComfyUI venv. v0.1.1 changes:
#
#   * Pin current torch version into the override file BEFORE running upstream
#     requirements.txt, so upstream pins can't silently downgrade torch and
#     break torchvision/torchaudio/xformers ABI. (v3 §3 mode G prevention)
#   * Verify the torch family imports cleanly after install; if not, print
#     a directed fix command.
#   * Auto-uninstall kernels==0.14.x (v3 §3 mode F).
set -euo pipefail

VENV_PY="${VENV_PY:-/mnt/modelall/ComfyUI/.venv/bin/python}"
TMP_OVERRIDES="${TMPDIR:-/mnt/modelall/tmp}/dramabox_overrides.txt"
PKG_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

mkdir -p "$(dirname "$TMP_OVERRIDES")"

# Freeze first so we can roll back if needed.
ts="$(date +%Y%m%d_%H%M%S)"
freeze_file="${TMPDIR:-/mnt/modelall/tmp}/freeze_before_dramabox_${ts}.txt"
uv pip freeze --python "$VENV_PY" > "$freeze_file"
echo "[install_deps] froze state to $freeze_file"

# --- v0.1.1: pin current torch version (prevents downgrade by upstream pins)
CUR_TORCH="$(uv pip show --python "$VENV_PY" torch 2>/dev/null | awk '/^Version:/ {print $2}' || true)"
if [[ -n "$CUR_TORCH" ]]; then
    echo "[install_deps] pinning current torch==$CUR_TORCH to prevent ABI drift"
fi

cat > "$TMP_OVERRIDES" <<EOF
pyyaml>=6.0.2
sentencepiece>=0.2.0
transformers>=4.55.0
huggingface_hub>=0.26
EOF

if [[ -n "$CUR_TORCH" ]]; then
    echo "torch==$CUR_TORCH" >> "$TMP_OVERRIDES"
fi

ours="$PKG_ROOT/requirements.txt"
cli_reqs="$PKG_ROOT/cli/requirements.txt"
upstream="$PKG_ROOT/dramabox_source/requirements.txt"

uv pip install --python "$VENV_PY" -r "$ours" \
    --override "$TMP_OVERRIDES" --no-cache-dir

# CLI deps go into the server venv too, so you can run dramabox_cli.py
# directly from the server (the docs use this in the smoke / CLI examples).
# On a separate client machine just `pip install websocket-client` is enough
# without running this whole script.
if [[ -f "$cli_reqs" ]]; then
    echo "[install_deps] installing CLI deps from $cli_reqs"
    uv pip install --python "$VENV_PY" -r "$cli_reqs" \
        --override "$TMP_OVERRIDES" --no-cache-dir
fi

if [[ -f "$upstream" ]]; then
    echo "[install_deps] installing upstream deps from $upstream"
    uv pip install --python "$VENV_PY" -r "$upstream" \
        --override "$TMP_OVERRIDES" --no-cache-dir
else
    echo "[install_deps] upstream requirements.txt not found ($upstream)"
    echo "[install_deps] run scripts/fetch_upstream.sh first"
fi

# v3 §3 mode F: kernels==0.14.x has user_agent header bug on Ampere
if uv pip show --python "$VENV_PY" kernels >/dev/null 2>&1; then
    ver="$(uv pip show --python "$VENV_PY" kernels | awk '/^Version:/ {print $2}')"
    echo "[install_deps] kernels==$ver detected — uninstalling (v3 mode F)"
    uv pip uninstall --python "$VENV_PY" kernels
fi

# Soft-warn about deprecated env vars (v3 §2.5)
if [[ "${HF_HUB_ENABLE_HF_TRANSFER:-}" == "1" ]]; then
    echo "[install_deps] WARN: HF_HUB_ENABLE_HF_TRANSFER=1 is deprecated."
    echo "             Unset it; use HF_XET_HIGH_PERFORMANCE=1 for opt-in Xet."
fi

# --- v0.1.1: post-install torch family sanity check (catch ABI drift)
echo "[install_deps] verifying torch family imports cleanly..."
if "$VENV_PY" -c "import torch, torchvision, torchaudio" 2>/dev/null; then
    echo "[install_deps] torch family OK"
else
    echo "[install_deps] WARN: torch family has ABI mismatch (v3 §3 mode G)"
    echo "[install_deps] Diagnose:"
    "$VENV_PY" -c "
import importlib
for m in ['torch','torchvision','torchaudio','xformers','bitsandbytes']:
    try:
        x = importlib.import_module(m)
        print(f'  OK  {m}: {getattr(x, \"__version__\", \"?\")}')
    except Exception as e:
        print(f'  FAIL {m}: {type(e).__name__}: {str(e)[:100]}')
" || true
    echo
    echo "[install_deps] Fix (replace cu128 with your torch's CUDA build):"
    echo "  uv pip uninstall --python $VENV_PY torchvision torchaudio xformers"
    echo "  uv pip install --python $VENV_PY torchvision torchaudio xformers \\"
    echo "      --index-url https://download.pytorch.org/whl/cu128 --no-cache-dir"
    echo
fi

echo "[install_deps] done. Roll back: uv pip install -r $freeze_file --force-reinstall"
