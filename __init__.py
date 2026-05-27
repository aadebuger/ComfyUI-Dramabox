"""ComfyUI-Dramabox — Resemble AI Dramabox (LTX-2.3 expressive TTS) ComfyUI nodes."""
import os as _os
import sys as _sys

__version__ = "0.1.2"
_banner = f"[ComfyUI-Dramabox] v{__version__} loaded from {_os.path.abspath(__file__)}"
print(_banner, flush=True)
print(_banner, file=_sys.stderr, flush=True)

from .nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS  # noqa: E402,F401

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
