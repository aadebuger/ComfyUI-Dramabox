"""Shared ComfyUI type constants for inter-node connections.

Follows v3 playbook §7: use a single source of truth for custom IO type names so
that loader / generator / cli all see the same string.
"""
from __future__ import annotations

# Loaded model handle passed between Loader -> Generate
DRAMABOX_MODEL_T = "DRAMABOX_MODEL"

# Voice reference: a small dict {"path": str, "sample_rate": int|None}.
# Mostly an internal optimisation so we don't roundtrip large audio
# tensors through ComfyUI's AUDIO type if the user is already pointing at
# a file on disk (CLI path workflow).
DRAMABOX_VOICE_REF_T = "DRAMABOX_VOICE_REF"
