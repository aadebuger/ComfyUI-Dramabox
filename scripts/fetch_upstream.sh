#!/usr/bin/env bash
# Vendor the upstream resemble-ai/DramaBox source into ./dramabox_source/
# so that nodes/__init__.py can sys.path-inject it.
set -euo pipefail

PKG_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENDOR_DIR="$PKG_ROOT/dramabox_source"
UPSTREAM_URL="${DRAMABOX_UPSTREAM_URL:-https://github.com/resemble-ai/DramaBox.git}"
UPSTREAM_REF="${DRAMABOX_UPSTREAM_REF:-master}"

if [[ -d "$VENDOR_DIR/.git" ]]; then
    echo "[fetch_upstream] $VENDOR_DIR already exists — pulling latest"
    git -C "$VENDOR_DIR" fetch --depth 1 origin "$UPSTREAM_REF"
    git -C "$VENDOR_DIR" checkout "$UPSTREAM_REF"
    git -C "$VENDOR_DIR" reset --hard "origin/$UPSTREAM_REF"
else
    echo "[fetch_upstream] cloning $UPSTREAM_URL ($UPSTREAM_REF) → $VENDOR_DIR"
    rm -rf "$VENDOR_DIR"
    git clone --depth 1 --branch "$UPSTREAM_REF" "$UPSTREAM_URL" "$VENDOR_DIR"
fi

# Some upstream revisions ship ``src/`` without an ``__init__.py``; Python 3.13
# treats it as an implicit namespace package, but we add one anyway for safety.
if [[ ! -f "$VENDOR_DIR/src/__init__.py" ]]; then
    echo "[fetch_upstream] adding src/__init__.py shim"
    touch "$VENDOR_DIR/src/__init__.py"
fi

echo "[fetch_upstream] HEAD: $(git -C "$VENDOR_DIR" rev-parse --short HEAD)"
echo "[fetch_upstream] done"
