"""Dramabox generation node.

Reads a model handle from :class:`DramaboxLoader`, plus a prompt and an optional
voice reference (either a ComfyUI ``AUDIO`` dict or a path-based
``DRAMABOX_VOICE_REF``), and returns a ComfyUI ``AUDIO`` dict.

We do not import ``src.inference_server`` directly here — the handle was built
in the loader and is passed via the ``model`` input. This keeps the worker side
import-free in the cold path where weights are still downloading.
"""
from __future__ import annotations

import gc
import os
import os.path as osp
import time
from typing import Any, Optional

import torch

from ._types import DRAMABOX_MODEL_T, DRAMABOX_VOICE_REF_T


# ---------------------------------------------------------------------------
# Temp directory: must NOT use /tmp (v3 §1)
# ---------------------------------------------------------------------------
_TMP_ROOT = os.environ.get("TMPDIR", "/mnt/modelall/tmp")


def _new_tmp_dir(label: str) -> str:
    """Build a unique per-call tmp dir under the v3 ``/mnt/modelall/tmp`` root."""
    base = osp.join(_TMP_ROOT, f"comfyui_dramabox_{label}_{int(time.time() * 1000)}_{os.getpid()}")
    os.makedirs(base, exist_ok=True)
    return base


# ---------------------------------------------------------------------------
# AUDIO <-> wav file helpers
# ---------------------------------------------------------------------------
def _audio_to_wav(audio_dict: dict, out_path: str) -> None:
    """Write a ComfyUI ``AUDIO`` dict to a 16-bit PCM wav file."""
    waveform = audio_dict["waveform"]  # [B, C, T]
    sample_rate = int(audio_dict["sample_rate"])

    # Take the first batch item.
    if waveform.ndim == 3:
        waveform = waveform[0]
    # Now [C, T]; downmix to mono for voice reference (Dramabox expects mono).
    if waveform.shape[0] > 1:
        waveform = waveform.mean(dim=0, keepdim=True)
    waveform = waveform.detach().to(dtype=torch.float32, device="cpu").clamp(-1.0, 1.0)

    try:
        import torchaudio  # type: ignore
        torchaudio.save(out_path, waveform, sample_rate, encoding="PCM_S", bits_per_sample=16)
        return
    except Exception:
        pass

    # Fallback: soundfile.
    import numpy as np
    import soundfile as sf
    arr = (waveform.numpy().T)  # [T, C]
    sf.write(out_path, arr.astype(np.float32), sample_rate, subtype="PCM_16")


def _wav_to_audio(in_path: str) -> dict:
    """Load a wav file and wrap as ComfyUI ``AUDIO``."""
    try:
        import torchaudio  # type: ignore
        waveform, sr = torchaudio.load(in_path)  # [C, T], float32
    except Exception:
        import numpy as np
        import soundfile as sf
        data, sr = sf.read(in_path, always_2d=True)  # [T, C]
        waveform = torch.from_numpy(data.T.astype(np.float32))

    if waveform.ndim == 1:
        waveform = waveform.unsqueeze(0)
    return {"waveform": waveform.unsqueeze(0), "sample_rate": int(sr)}


def _release_cuda() -> None:
    gc.collect()
    if torch.cuda.is_available():
        try:
            torch.cuda.empty_cache()
            torch.cuda.synchronize()
        except Exception:  # pragma: no cover
            pass


# ---------------------------------------------------------------------------
# Node
# ---------------------------------------------------------------------------
class DramaboxGenerate:
    """Run Dramabox TTS inference."""

    CATEGORY = "audio/Dramabox"
    RETURN_TYPES = ("AUDIO",)
    RETURN_NAMES = ("audio",)
    FUNCTION = "generate"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model": (DRAMABOX_MODEL_T,),
                "prompt": ("STRING", {
                    "default": (
                        'A woman speaks warmly, "Hello, how are you today?" '
                        'She laughs, "Hahaha, it is so good to see you!"'
                    ),
                    "multiline": True,
                }),
                "cfg_scale": ("FLOAT", {"default": 2.5, "min": 0.0, "max": 10.0, "step": 0.1}),
                "stg_scale": ("FLOAT", {"default": 1.5, "min": 0.0, "max": 10.0, "step": 0.1}),
                "seed": ("INT", {"default": 42, "min": 0, "max": 2**31 - 1}),
                "watermark": ("BOOLEAN", {"default": True}),
            },
            "optional": {
                "voice_ref_audio": ("AUDIO",),
                "voice_ref_path": (DRAMABOX_VOICE_REF_T,),
                "duration_multiplier": ("FLOAT", {"default": 1.1, "min": 0.5, "max": 5.0, "step": 0.05}),
                "gen_duration": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 120.0, "step": 0.5,
                                            "tooltip": "0 = auto-estimate from prompt"}),
                "ref_duration": ("FLOAT", {"default": 10.0, "min": 3.0, "max": 30.0, "step": 0.5}),
                "rescale_scale": ("STRING", {
                    "default": "auto",
                    "tooltip": "'auto' for cfg-aware schedule, or a float in [0, 1] to override",
                }),
            },
        }

    # ------------------------------------------------------------------
    # Driver
    # ------------------------------------------------------------------
    def generate(
        self,
        *,
        model: dict,
        prompt: str,
        cfg_scale: float,
        stg_scale: float,
        seed: int,
        watermark: bool = True,
        voice_ref_audio: Optional[dict] = None,
        voice_ref_path: Optional[dict] = None,
        duration_multiplier: float = 1.1,
        gen_duration: float = 0.0,
        ref_duration: float = 10.0,
        rescale_scale: str = "auto",
    ):
        if not isinstance(model, dict) or "server" not in model:
            raise RuntimeError(
                "[dramabox/generate] 'model' input is not a Dramabox handle. "
                "Connect a DramaboxLoader output."
            )
        server = model["server"]

        # --------------------------------------------------------------
        # Voice ref resolution
        # --------------------------------------------------------------
        # Priority: explicit path > AUDIO dict > none (let model pick a voice)
        resolved_voice_ref: Optional[str] = None
        tmp_dir = _new_tmp_dir("gen")
        cleanup_paths: list[str] = []

        try:
            if voice_ref_path is not None:
                if isinstance(voice_ref_path, dict) and voice_ref_path.get("path"):
                    resolved_voice_ref = osp.abspath(voice_ref_path["path"])
                elif isinstance(voice_ref_path, str) and voice_ref_path:
                    resolved_voice_ref = osp.abspath(voice_ref_path)
                if resolved_voice_ref and not osp.isfile(resolved_voice_ref):
                    raise FileNotFoundError(
                        f"voice_ref_path does not exist: {resolved_voice_ref}"
                    )

            if resolved_voice_ref is None and voice_ref_audio is not None:
                ref_wav = osp.join(tmp_dir, "voice_ref.wav")
                _audio_to_wav(voice_ref_audio, ref_wav)
                resolved_voice_ref = ref_wav
                cleanup_paths.append(ref_wav)
                print(f"[dramabox/generate] wrote voice ref → {ref_wav}", flush=True)

            # ----------------------------------------------------------
            # rescale_scale: "auto" or float
            # ----------------------------------------------------------
            rs: Any = rescale_scale
            if isinstance(rescale_scale, str):
                s = rescale_scale.strip().lower()
                if s in ("auto", ""):
                    rs = "auto"
                else:
                    try:
                        rs = float(s)
                    except ValueError:
                        print(
                            f"[dramabox/generate] could not parse rescale_scale={rescale_scale!r}, "
                            "falling back to 'auto'",
                            flush=True,
                        )
                        rs = "auto"

            # ----------------------------------------------------------
            # Generate
            # ----------------------------------------------------------
            out_wav = osp.join(tmp_dir, "out.wav")
            cleanup_paths.append(out_wav)

            kwargs: dict[str, Any] = {
                "prompt": prompt,
                "output": out_wav,
                "cfg_scale": float(cfg_scale),
                "stg_scale": float(stg_scale),
                "seed": int(seed),
                "duration_multiplier": float(duration_multiplier),
                "ref_duration": float(ref_duration),
                "rescale_scale": rs,
                "watermark": bool(watermark),
            }
            if resolved_voice_ref:
                kwargs["voice_ref"] = resolved_voice_ref
            if gen_duration and gen_duration > 0:
                kwargs["gen_duration"] = float(gen_duration)

            print(
                f"[dramabox/generate] start  cfg={cfg_scale} stg={stg_scale} seed={seed} "
                f"voice_ref={'<set>' if resolved_voice_ref else '<none>'} "
                f"gen_dur={gen_duration or 'auto'} ref_dur={ref_duration} "
                f"watermark={watermark}",
                flush=True,
            )
            t0 = time.time()

            # Upstream API surface drifts between revisions; degrade gracefully
            # if it doesn't recognise one of the newer kwargs.
            try:
                server.generate_to_file(**kwargs)
            except TypeError as exc:
                # Strip optional kwargs in priority order and retry once.
                stripped = []
                for opt in ("rescale_scale", "ref_duration", "watermark",
                            "duration_multiplier", "gen_duration"):
                    if opt in kwargs:
                        stripped.append(opt)
                        kwargs.pop(opt)
                print(
                    f"[dramabox/generate] retry without {stripped}: {exc}",
                    flush=True,
                )
                server.generate_to_file(**kwargs)

            elapsed = time.time() - t0
            print(f"[dramabox/generate] done in {elapsed:.2f}s → {out_wav}", flush=True)

            audio_dict = _wav_to_audio(out_wav)

        finally:
            # Best-effort cleanup
            for p in cleanup_paths:
                try:
                    os.remove(p)
                except OSError:
                    pass
            try:
                os.rmdir(tmp_dir)
            except OSError:
                pass
            _release_cuda()

        model["last_used_ts"] = time.time()
        return (audio_dict,)
