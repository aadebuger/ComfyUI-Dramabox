#!/usr/bin/env bash
# Diagnose Hugging Face auth state and gated-repo access for Dramabox.
#
# Dramabox is public, but its text encoder (unsloth/gemma-3-12b-it-bnb-4bit) is
# a 4-bit version of google/gemma-3 — the unsloth mirror is NOT gated, so
# usually no Agree click is required. We still check, because future
# upstream may swap mirrors.
set -uo pipefail

export HF_HOME="${HF_HOME:-/mnt/modelall/hf_cache}"

if command -v hf >/dev/null 2>&1; then
    HF="hf"
else
    HF="huggingface-cli"
fi

echo "[hf_login_check] using $HF"
echo "[hf_login_check] HF_HOME=$HF_HOME"

if ! $HF auth whoami >/dev/null 2>&1; then
    echo "[hf_login_check] not logged in. Run: $HF auth login"
    exit 1
fi

user="$($HF auth whoami 2>&1 | head -1)"
echo "[hf_login_check] logged in as: $user"

REPOS=(
    "ResembleAI/Dramabox"
    "unsloth/gemma-3-12b-it-bnb-4bit"
)

ok=1
for r in "${REPOS[@]}"; do
    printf "  - %-50s " "$r"
    if curl -sf -H "Authorization: Bearer $(cat ~/.cache/huggingface/token 2>/dev/null)" \
            -o /dev/null -w "%{http_code}" \
            "https://huggingface.co/api/models/$r" | grep -q "^200$"; then
        echo "OK"
    else
        echo "NEEDS ACCESS (open https://huggingface.co/$r in browser, click Agree)"
        ok=0
    fi
done

if [[ "$ok" -eq 1 ]]; then
    echo "[hf_login_check] all repos accessible"
else
    echo "[hf_login_check] one or more repos need a manual Agree click"
    exit 2
fi
