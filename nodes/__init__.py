"""ComfyUI-Dramabox node package.

Responsibilities:
1. Inject the vendored ``dramabox_source/`` directory into ``sys.path`` so that
   ``from src.inference_server import TTSServer`` resolves to the upstream code.
2. Set ``HF_HOME`` / ``TMPDIR`` defaults if the host env didn't set them already
   (matches the v3 ComfyUI playbook §1).
3. Re-export :data:`NODE_CLASS_MAPPINGS` and :data:`NODE_DISPLAY_NAME_MAPPINGS`.
"""
from __future__ import annotations

import os
import os.path as osp
import sys

__version__ = "0.1.2"
_RUNTIME_BANNER = (
    f"[ComfyUI-Dramabox/runtime] v{__version__} module loaded from {osp.abspath(__file__)}"
)
print(_RUNTIME_BANNER, flush=True)
print(_RUNTIME_BANNER, file=sys.stderr, flush=True)

# ----------------------------------------------------------------------------
# 1. Vendored upstream resolution
# ----------------------------------------------------------------------------
_PKG_ROOT = osp.dirname(osp.dirname(osp.abspath(__file__)))  # ComfyUI-Dramabox/
_VENDOR_DIR = osp.join(_PKG_ROOT, "dramabox_source")

if osp.isdir(_VENDOR_DIR) and _VENDOR_DIR not in sys.path:
    sys.path.insert(0, _VENDOR_DIR)
    print(f"[ComfyUI-Dramabox] sys.path += {_VENDOR_DIR}", flush=True)

# ----------------------------------------------------------------------------
# 2. Env defaults (do NOT clobber if user set them already)
# ----------------------------------------------------------------------------
os.environ.setdefault("HF_HOME", "/mnt/modelall/hf_cache")
os.environ.setdefault("TMPDIR", "/mnt/modelall/tmp")
# HF_HUB_ENABLE_HF_TRANSFER is deprecated in huggingface_hub >=1.x (v3 §2.5)
if os.environ.get("HF_HUB_ENABLE_HF_TRANSFER") == "1":
    print(
        "[ComfyUI-Dramabox] WARNING: HF_HUB_ENABLE_HF_TRANSFER=1 is deprecated. "
        "Unset it; opt in to Xet via HF_XET_HIGH_PERFORMANCE=1 instead.",
        file=sys.stderr,
        flush=True,
    )
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

# Make sure the tmp dir exists.
try:
    os.makedirs(os.environ["TMPDIR"], exist_ok=True)
except OSError as exc:  # pragma: no cover - filesystem permission edge case
    print(f"[ComfyUI-Dramabox] could not create TMPDIR={os.environ['TMPDIR']}: {exc}",
          file=sys.stderr, flush=True)

# ----------------------------------------------------------------------------
# 3. Node registry
# ----------------------------------------------------------------------------
from .loader import DramaboxLoader  # noqa: E402
from .generator import DramaboxGenerate  # noqa: E402
from .voice_ref import DramaboxVoiceRefFromPath  # noqa: E402

NODE_CLASS_MAPPINGS = {
    "DramaboxLoader": DramaboxLoader,
    "DramaboxGenerate": DramaboxGenerate,
    "DramaboxVoiceRefFromPath": DramaboxVoiceRefFromPath,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "DramaboxLoader": "Dramabox Loader",
    "DramaboxGenerate": "Dramabox Generate (TTS)",
    "DramaboxVoiceRefFromPath": "Dramabox Voice Ref (from path)",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
