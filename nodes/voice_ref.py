"""Voice reference utility nodes.

The main Generate node accepts either:
* a ComfyUI ``AUDIO`` dict via ``voice_ref_audio`` (use ``LoadAudio`` in the UI), or
* a path-based ``DRAMABOX_VOICE_REF`` via ``voice_ref_path``.

This file provides the path-based variant. It's useful from the CLI / batch
where you have an absolute path to a wav and don't want to round-trip through
ComfyUI's audio decoding.
"""
from __future__ import annotations

import os.path as osp

from ._types import DRAMABOX_VOICE_REF_T


class DramaboxVoiceRefFromPath:
    """Wrap an on-disk wav path as a ``DRAMABOX_VOICE_REF``.

    Outputs a small dict ``{"path": <abs_path>}`` consumed by
    ``DramaboxGenerate.voice_ref_path``.
    """

    CATEGORY = "audio/Dramabox"
    RETURN_TYPES = (DRAMABOX_VOICE_REF_T,)
    RETURN_NAMES = ("voice_ref",)
    FUNCTION = "build"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "path": ("STRING", {"default": ""}),
            },
            "optional": {
                "require_exists": ("BOOLEAN", {"default": True}),
            },
        }

    def build(self, *, path: str, require_exists: bool = True):
        abs_path = osp.abspath(path) if path else ""
        if require_exists and abs_path and not osp.isfile(abs_path):
            raise FileNotFoundError(
                f"[dramabox/voice_ref] file not found: {abs_path}"
            )
        return ({"path": abs_path},)
