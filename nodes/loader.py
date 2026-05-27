"""Dramabox loader node — v0.1.1.

Wraps :class:`src.inference_server.TTSServer` with v3-playbook conventions plus
all the file-resolution lessons learned from the 0.1.0 → 0.1.1 debugging:

* **HF cache auto-resolve** — the upstream defaults reference internal Resemble
  filenames (``ltx-2.3-22b-dev-audio-only-v13-merged.safetensors`` and
  ``ltx-2.3-22b-dev.safetensors``), but the HF distribution renames them to
  ``dramabox-dit-v1.safetensors`` and ``dramabox-audio-components.safetensors``.
  We resolve the actual cached paths and pass them as kwargs.  Users no longer
  need to symlink anything or export ``LTX_FULL_CHECKPOINT``.

* **Cache key** includes the resolved paths so a weight swap (point a
  ``model_root`` at a different mirror) gets its own cache slot.

* **``compile_model`` / ``bnb_4bit``** surfaced as node inputs.  ``compile_model``
  defaults to ``False`` because torch.compile adds ~3-5 minutes to the FIRST
  generation, which surprises users; explicit opt-in matches the upstream
  default but with a clearer expectation.

* **Fallback** — if HF cache resolution fails (weights not yet downloaded),
  we fall back to letting upstream search its hardcoded path, so the symlink
  workflow from ``scripts/download_models.sh`` still works as a backup.
"""
from __future__ import annotations

import gc
import os
import os.path as osp
import sys
import time
import traceback
from typing import Any, Optional

import torch

from ._types import DRAMABOX_MODEL_T

# ---------------------------------------------------------------------------
# Module-level cache
# ---------------------------------------------------------------------------
_MODEL_CACHE: dict[str, Any] = {}


# ---------------------------------------------------------------------------
# HF cache resolution
# ---------------------------------------------------------------------------
DRAMABOX_REPO = "ResembleAI/Dramabox"
DIT_FILENAME = "dramabox-dit-v1.safetensors"
AUDIO_COMPONENTS_FILENAME = "dramabox-audio-components.safetensors"


def _hf_home() -> str:
    return os.environ.get("HF_HOME") or osp.expanduser("~/.cache/huggingface")


def _resolve_dramabox_files(model_root: str = "") -> tuple[Optional[str], Optional[str]]:
    """Resolve absolute paths to ``dramabox-dit-v1.safetensors`` and
    ``dramabox-audio-components.safetensors``.

    Priority:
      1. ``model_root`` if given and both files present
      2. HF snapshot under ``$HF_HOME/hub/models--ResembleAI--Dramabox``
      3. Fallback: scan any ``$HF_HOME`` subtree for the files
      4. ``None, None`` — let upstream handle it (symlink workflow may still work)
    """
    # 1) explicit model_root
    if model_root:
        dit = osp.join(model_root, DIT_FILENAME)
        comp = osp.join(model_root, AUDIO_COMPONENTS_FILENAME)
        if osp.isfile(dit) and osp.isfile(comp):
            return dit, comp
        print(
            f"[dramabox/loader] model_root={model_root!r} missing one or both "
            f"files; falling back to HF cache scan",
            flush=True,
        )

    # 2) Standard HF cache layout
    hub = osp.join(_hf_home(), "hub")
    snap_base = osp.join(hub, "models--ResembleAI--Dramabox", "snapshots")
    if osp.isdir(snap_base):
        # Sort snapshots newest-first by mtime so a re-download wins
        snaps = sorted(
            (osp.join(snap_base, n) for n in os.listdir(snap_base)),
            key=lambda p: os.path.getmtime(p),
            reverse=True,
        )
        for d in snaps:
            dit = osp.join(d, DIT_FILENAME)
            comp = osp.join(d, AUDIO_COMPONENTS_FILENAME)
            if osp.isfile(dit) and osp.isfile(comp):
                return dit, comp

    # 3) Last-resort: scan anywhere under HF_HOME
    for root, _dirs, files in os.walk(_hf_home()):
        if DIT_FILENAME in files and AUDIO_COMPONENTS_FILENAME in files:
            return osp.join(root, DIT_FILENAME), osp.join(root, AUDIO_COMPONENTS_FILENAME)

    # 4) give up — caller will let upstream try its hardcoded path
    return None, None


# ---------------------------------------------------------------------------
# Cache key + VRAM helpers
# ---------------------------------------------------------------------------
def _cache_key(*, device: str, dtype: str, dit_path: str, comp_path: str,
               lora_path: str, compile_model: bool, bnb_4bit: bool) -> str:
    return "|".join([
        f"device={device}",
        f"dtype={dtype}",
        f"dit={osp.abspath(dit_path) if dit_path else ''}",
        f"comp={osp.abspath(comp_path) if comp_path else ''}",
        f"lora={osp.abspath(lora_path) if lora_path else ''}",
        f"compile={compile_model}",
        f"bnb4={bnb_4bit}",
    ])


def _release_cuda(label: str = "") -> None:
    gc.collect()
    if torch.cuda.is_available():
        try:
            torch.cuda.empty_cache()
            torch.cuda.synchronize()
            torch.cuda.reset_peak_memory_stats()
        except Exception:
            pass
        free, total = torch.cuda.mem_get_info()
        ma = torch.cuda.memory_allocated() / (1024 ** 3)
        print(
            f"[dramabox/loader] {label} cuda_alloc={ma:.2f} GB "
            f"free={free / (1024 ** 3):.2f} GB total={total / (1024 ** 3):.2f} GB",
            flush=True,
        )


def _free_other_entries(keep_key: str) -> None:
    stale = [k for k in _MODEL_CACHE if k != keep_key]
    for k in stale:
        print(f"[dramabox/loader] evicting cache entry: {k}", flush=True)
        _MODEL_CACHE.pop(k, None)
    if stale:
        _release_cuda("post-evict")


# ---------------------------------------------------------------------------
# Lazy import of upstream TTSServer
# ---------------------------------------------------------------------------
_TTS_SERVER_CLS = None


def _get_tts_server_cls():
    global _TTS_SERVER_CLS
    if _TTS_SERVER_CLS is not None:
        return _TTS_SERVER_CLS
    try:
        from src.inference_server import TTSServer  # type: ignore
    except Exception as exc:
        traceback.print_exc()
        raise RuntimeError(
            "[ComfyUI-Dramabox] Failed to import 'src.inference_server.TTSServer'. "
            "Check that:\n"
            "  1. Upstream vendored at <ComfyUI-Dramabox>/dramabox_source/ "
            "(run scripts/fetch_upstream.sh)\n"
            "  2. torch family is consistent (run scripts/install_deps.sh; "
            "if it fails on torchvision::nms or libtorchaudio.so undefined symbol, "
            "see INSTALL_NOTES §G1 / v3 playbook §3 mode G)\n"
            "  3. kernels==0.14.x is NOT installed (uv pip uninstall kernels)"
        ) from exc
    _TTS_SERVER_CLS = TTSServer
    return TTSServer


# ---------------------------------------------------------------------------
# Node
# ---------------------------------------------------------------------------
class DramaboxLoader:
    """Loads (and warm-caches) a Dramabox TTSServer."""

    CATEGORY = "audio/Dramabox"
    RETURN_TYPES = (DRAMABOX_MODEL_T,)
    RETURN_NAMES = ("model",)
    FUNCTION = "load"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "device": (["cuda:0", "cuda:1", "cpu"], {"default": "cuda:0"}),
                "dtype": (["bf16", "fp16"], {"default": "bf16"}),
                "model_root": ("STRING", {"default": ""}),
                "compile_model": ("BOOLEAN", {"default": False}),
                "bnb_4bit": ("BOOLEAN", {"default": True}),
            },
            "optional": {
                "lora_path": ("STRING", {"default": ""}),
                "force_reload": ("BOOLEAN", {"default": False}),
                "evict_others": ("BOOLEAN", {"default": True}),
            },
        }

    def load(
        self,
        *,
        device: str,
        dtype: str,
        model_root: str = "",
        compile_model: bool = False,
        bnb_4bit: bool = True,
        lora_path: str = "",
        force_reload: bool = False,
        evict_others: bool = True,
    ):
        dit_path, comp_path = _resolve_dramabox_files(model_root)
        if dit_path and comp_path:
            print(
                f"[dramabox/loader] resolved weights:\n"
                f"  checkpoint     = {dit_path}\n"
                f"  full_checkpoint= {comp_path}",
                flush=True,
            )
        else:
            print(
                "[dramabox/loader] could not auto-resolve dramabox weights from "
                f"HF_HOME={_hf_home()!r}; falling back to upstream defaults "
                "(needs symlinks at dramabox_source/models/ — see INSTALL_NOTES §G2)",
                flush=True,
            )

        key = _cache_key(
            device=device, dtype=dtype,
            dit_path=dit_path or "", comp_path=comp_path or "",
            lora_path=lora_path,
            compile_model=compile_model, bnb_4bit=bnb_4bit,
        )

        if evict_others:
            _free_other_entries(keep_key=key)

        if force_reload:
            print(f"[dramabox/loader] force_reload=True, dropping {key}", flush=True)
            _MODEL_CACHE.pop(key, None)
            _release_cuda("post-force-reload")

        if key in _MODEL_CACHE:
            print(f"[dramabox/loader] cache hit", flush=True)
            handle = _MODEL_CACHE[key]
            handle["last_used_ts"] = time.time()
            return (handle,)

        # ------------------------------------------------------------------
        # Cold load
        # ------------------------------------------------------------------
        TTSServer = _get_tts_server_cls()

        torch_dtype = {"bf16": torch.bfloat16, "fp16": torch.float16}[dtype]

        t0 = time.time()
        print(
            f"[dramabox/loader] cold-loading TTSServer device={device} "
            f"dtype={dtype} compile={compile_model} bnb_4bit={bnb_4bit}",
            flush=True,
        )
        _release_cuda("pre-load")

        # Upstream signature (inference_server.py:120):
        #   TTSServer(checkpoint=None, full_checkpoint=None, gemma_root=None,
        #             device="cuda", dtype="bf16",
        #             compile_model=True, bnb_4bit=True)
        kwargs: dict[str, Any] = {
            "device": device,
            "dtype": dtype,
            "compile_model": compile_model,
            "bnb_4bit": bnb_4bit,
        }
        if dit_path:
            kwargs["checkpoint"] = dit_path
        if comp_path:
            kwargs["full_checkpoint"] = comp_path

        try:
            server = TTSServer(**kwargs)
        except TypeError as exc:
            stripped = []
            for opt in ("compile_model", "bnb_4bit", "dtype", "checkpoint", "full_checkpoint"):
                if opt in kwargs:
                    stripped.append(opt)
                    kwargs.pop(opt)
            print(
                f"[dramabox/loader] TTSServer rejected kwargs {stripped}: {exc}; "
                "retrying minimal signature",
                flush=True,
            )
            # Last-ditch fallback: env var for full_checkpoint
            if comp_path:
                os.environ["LTX_FULL_CHECKPOINT"] = comp_path
            server = TTSServer(**kwargs)

        # ------------------------------------------------------------------
        # Optional LoRA attach
        # ------------------------------------------------------------------
        if lora_path:
            attached = False
            for method_name in ("load_lora", "attach_lora", "apply_lora", "set_lora"):
                fn = getattr(server, method_name, None)
                if callable(fn):
                    print(f"[dramabox/loader] server.{method_name}({lora_path!r})",
                          flush=True)
                    fn(lora_path)
                    attached = True
                    break
            if not attached:
                print(
                    f"[dramabox/loader] WARNING: lora_path={lora_path!r} given but "
                    "no load_lora/attach_lora/apply_lora/set_lora method found.",
                    file=sys.stderr, flush=True,
                )

        handle = {
            "server": server,
            "device": device,
            "dtype": dtype,
            "torch_dtype": torch_dtype,
            "compile_model": compile_model,
            "bnb_4bit": bnb_4bit,
            "dit_path": dit_path,
            "comp_path": comp_path,
            "lora_path": lora_path,
            "loaded_ts": time.time(),
            "last_used_ts": time.time(),
        }
        _MODEL_CACHE[key] = handle

        elapsed = time.time() - t0
        print(f"[dramabox/loader] cold-load done in {elapsed:.1f}s", flush=True)
        _release_cuda("post-load")
        return (handle,)
