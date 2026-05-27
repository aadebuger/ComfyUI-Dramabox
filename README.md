# ComfyUI-Dramabox

ComfyUI custom nodes that wrap **[Resemble AI Dramabox](https://huggingface.co/ResembleAI/Dramabox)**
— a 3.3B expressive TTS model with voice cloning, built on top of
**LTX-2.3** by Lightricks. Dramabox is a prompt-driven model where the prompt
itself controls speaker identity, emotion, delivery, laughs, sighs, breaths,
and transitions; an optional 10-second voice reference clones the target
timbre.

|   |   |
|---|---|
| 🤗 Upstream model | [`ResembleAI/Dramabox`](https://huggingface.co/ResembleAI/Dramabox) |
| 💻 Upstream code | [`resemble-ai/DramaBox`](https://github.com/resemble-ai/DramaBox) |
| 🏗️ Base | [`Lightricks/LTX-2.3`](https://huggingface.co/Lightricks/LTX-2.3) |
| 📜 Model license | LTX-2 Community License |
| 📜 Wrapper license | Apache-2.0 |

---

## What's new in v0.1.2

- Loader **auto-resolves weight paths from the HF cache** — no symlinks or
  `LTX_FULL_CHECKPOINT` env var needed.
- New Loader inputs: `compile_model` (default **False** — see G3 in
  `INSTALL_NOTES.md`) and `bnb_4bit` (default `True`).
- `install_deps.sh` pins torch version + verifies torch family imports
  after install (catches the v3 §3 mode G ABI drift early).
- `download_models.sh` creates defensive symlinks for direct upstream CLI use.
- CLI is now **`websocket-client`-only** — copy `cli/dramabox_cli.py` and
  `cli/dramabox_batch.py` to a laptop, `pip install websocket-client`, run.
  No torch / soundfile / ComfyUI install needed on the client.

---

## Features

- **Expressive prompt-driven TTS** — laughs, sighs, pauses, transitions all
  driven by the scene description.
- **Voice cloning** — optional 10-second `AUDIO` input.
- **ComfyUI-native** — output plugs directly into `Preview Audio`, `Save Audio`,
  or any downstream audio node.
- **Warm cache** — `TTSServer` is loaded once per `(device, dtype, model_root,
  lora)` and reused. Subsequent generations are ~2–3 s on H100, ~6–10 s on
  RTX 3090.
- **Optional LoRA** — point `lora_path` at any LoRA `.safetensors` trained on
  top of Dramabox (see upstream README for training).
- **CLI**: single-shot driver + JSON batch driver for pipelines.

---

## Requirements

|   |   |
|---|---|
| **GPU** | NVIDIA, ≥ 24 GB VRAM (Dramabox peaks at ~24 GB) |
| **CUDA** | 12.x recommended |
| **Disk** | ~17 GB for model weights |
| **Python** | 3.10+ (tested on 3.13 in the v3 ComfyUI playbook) |

The wrapper assumes the ComfyUI venv already has `torch`, `transformers`,
`accelerate`, `diffusers`, `safetensors`, `huggingface_hub>=0.26`, `librosa`,
`soundfile`, and `torchaudio`. `scripts/install_deps.sh` reconciles versions
against `dramabox_source/requirements.txt`.

---

## Installation

### 1. Clone into `custom_nodes/`

```bash
cd /mnt/modelall/ComfyUI/custom_nodes
git clone https://github.com/aadebuger/ComfyUI-Dramabox.git
cd ComfyUI-Dramabox
```

### 2. Fetch the upstream source

```bash
bash scripts/fetch_upstream.sh
# → clones resemble-ai/DramaBox into ./dramabox_source/ (gitignored)
```

### 3. Install Python deps

```bash
bash scripts/install_deps.sh
# uses uv pip + --override for Python 3.13 build issues,
# uninstalls kernels==0.14.0 if present (v3 §3 mode F)
```

### 4. Download weights

```bash
# one-time: confirm gated repo access
bash scripts/hf_login_check.sh

# ~17 GB total — run in foreground or `tmux new -s dl`
bash scripts/download_models.sh
```

### 5. Restart ComfyUI

```bash
pkill -9 -f main.py; sleep 5
cd /mnt/modelall/ComfyUI && source .venv/bin/activate
export HF_HOME=/mnt/modelall/hf_cache
export TMPDIR=/mnt/modelall/tmp
unset HF_HUB_ENABLE_HF_TRANSFER
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
nohup stdbuf -oL -eL python main.py --listen 0.0.0.0 --port 8188 \
    > /mnt/modelall/tmp/comfy.log 2>&1 &
sleep 30
grep -iE "ComfyUI-Dramabox|IMPORT FAILED|Traceback" /mnt/modelall/tmp/comfy.log | head -20
```

You should see banners like:

```
[ComfyUI-Dramabox] v0.1.2 loaded from /mnt/.../ComfyUI-Dramabox/__init__.py
[ComfyUI-Dramabox/runtime] v0.1.2 module loaded from /mnt/.../nodes/__init__.py
[ComfyUI-Dramabox] sys.path += /mnt/.../ComfyUI-Dramabox/dramabox_source
```

Verify the nodes registered:

```bash
curl -s http://localhost:8188/object_info | python3 -c "
import json, sys
d = json.load(sys.stdin)
for n in ['DramaboxLoader', 'DramaboxGenerate', 'DramaboxVoiceRefFromPath']:
    print(f'  {n}: {\"✓\" if n in d else \"✗\"}')"
```

---

## Nodes

### `DramaboxLoader` → `DRAMABOX_MODEL`

Builds (and warm-caches) the `TTSServer`.

| Input | Type | Default | Notes |
|---|---|---|---|
| `device` | choice | `cuda:0` | also `cuda:1`, `cpu` |
| `dtype` | choice | `bf16` | also `fp16`, `fp32` |
| `model_root` | STRING | `""` | empty → use default HF cache |
| `lora_path` | STRING | `""` | optional Dramabox LoRA safetensors |
| `force_reload` | BOOLEAN | `false` | blow this entry from the cache |
| `evict_others` | BOOLEAN | `true` | drop OTHER cached entries (24 GB card hygiene) |

### `DramaboxGenerate` → `AUDIO`

Runs TTS inference.

| Input | Type | Default | Notes |
|---|---|---|---|
| `model` | `DRAMABOX_MODEL` | — | from `DramaboxLoader` |
| `prompt` | STRING (multiline) | — | the scene prompt — see below |
| `cfg_scale` | FLOAT | `2.5` | lower = more natural |
| `stg_scale` | FLOAT | `1.5` | skip-token guidance (block 29) |
| `seed` | INT | `42` | reproducibility |
| `watermark` | BOOLEAN | `true` | Resemble Perth imperceptible neural watermark |
| `voice_ref_audio` *(opt)* | AUDIO | — | 10+ s reference for cloning |
| `voice_ref_path` *(opt)* | `DRAMABOX_VOICE_REF` | — | alternative: path-based ref |
| `duration_multiplier` | FLOAT | `1.1` | 10 % headroom when auto-estimating |
| `gen_duration` | FLOAT | `0` (auto) | force length in seconds |
| `ref_duration` | FLOAT | `10.0` | how many seconds of the ref to condition on |
| `rescale_scale` | STRING | `auto` | `auto`, `0` (off), or a float in `[0, 1]` |

### `DramaboxVoiceRefFromPath` → `DRAMABOX_VOICE_REF`

Wraps an on-disk wav path. Useful from the CLI to skip ComfyUI's AUDIO
roundtrip, or to read voice samples from a shared NFS location.

| Input | Type | Default | Notes |
|---|---|---|---|
| `path` | STRING | `""` | absolute wav path |
| `require_exists` | BOOLEAN | `true` | error if the file is missing |

---

## Prompt format

```
<speaker description>, "<dialogue>" <action direction> "<more dialogue>"
```

**Inside double quotes** — the model speaks these literally:

- Dialogue: `"Hello, how are you?"`
- Phonetic vocalisations (one word, no separators): `"Hahaha"`, `"Hehehe"`,
  `"Mmmmm"`, `"Ugh"`, `"Argh"`, `"Hmm"`.

**Outside quotes** — stage directions interpreted as performance cues, never spoken:

- `She sighs deeply.` · `He clears his throat.` · `A long pause.` ·
  `Her voice cracks.` · `He gulps nervously.`

**Avoid inside quotes** (the model will speak the word literally): `Sigh`,
`Gasp`, `Cough`, `Ahem`, `Pfft`.

---

## Example workflow

See [`example_workflows/dramabox_basic.json`](example_workflows/dramabox_basic.json)
for a minimal `Loader → Generate → SaveAudio` flow.

For voice cloning, drop a `LoadAudio` node in and connect it to
`voice_ref_audio` on `DramaboxGenerate`.

---

## CLI

See [`cli/README.md`](cli/README.md).

Quick examples:

```bash
# Single shot:
python cli/dramabox_cli.py \
    'A warm announcer says, "Welcome to the show."' \
    --ip 10.8.0.12 --out /mnt/modelall/results/welcome.wav

# Voice cloning:
python cli/dramabox_cli.py \
    'A child gasps, "Wow, look at that!"' \
    --voice-sample ./ref10s.wav \
    --ip 10.8.0.12 --out wow.wav

# JSON batch (vocab-card pipeline):
/mnt/modelall/ComfyUI/.venv/bin/python cli/dramabox_batch.py \
    /mnt/modelall/results/vocab_today.json \
    --ip 10.8.0.12 \
    --out-dir /mnt/modelall/results/dramabox/today \
    --limit 16 --ws-recv-timeout 1200
```

---

## VRAM notes (RTX 3090, 24 GB)

Dramabox's official "VRAM ~24 GB peak" is measured on H100 / A100 with
generous headroom. On a 24 GB card with ~23.6 GB free (after Xorg /
gnome-shell), it fits but tightly:

| Component | bf16 | Notes |
|---|---|---|
| `dramabox-dit-v1` | 6.6 GB | DiT transformer (LoRA merged into base) |
| `dramabox-audio-components` | 1.9 GB | Audio VAE + vocoder + connector |
| Gemma 3 12B-IT (4-bit, bnb) | ~8 GB | text encoder, already quantised |
| Latents / activations | 2–6 GB | depends on duration |
| **Total warm peak** | **18–23 GB** |  |

If you OOM:

1. **`evict_others=true`** on the Loader (default) — drops any other cached
   model (Lance / Lens-Turbo / Z-Image / PaddleOCR).
2. `export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` — already set by
   the runtime banner code.
3. Restart ComfyUI between heavy model swaps:
   ```bash
   pkill -9 -f main.py; sleep 5
   ```
4. If `kernels==0.14.0` is installed, **uninstall it** (v3 §3 mode F).
5. If you absolutely need more headroom, run on `cuda:1` and let Xorg keep
   `cuda:0`.

---

## License

The wrapper code is Apache-2.0. The model weights and the upstream
`resemble-ai/DramaBox` source code are under the **LTX-2 Community License**
by Lightricks — read it before deploying.
