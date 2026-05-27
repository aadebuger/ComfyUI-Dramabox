# ComfyUI-Dramabox — Install Notes (v0.1.1)

Field notes from deploying on the standard v3 ComfyUI playbook box, plus a
hand-curated list of the four Dramabox-specific gotchas that surfaced during
the 0.1.0 → 0.1.1 debugging session.

| Item | Value |
|---|---|
| OS | Ubuntu 22.04 |
| GPU | 2 × RTX 3090 (24 GB, sm_86) |
| CUDA | 12.6 (toolkit) / runtime varies — see G1 |
| Python | 3.13 |
| Server path | `/mnt/modelall/ComfyUI/` |
| Venv | `/mnt/modelall/ComfyUI/.venv` (uv-managed) |
| HF cache | `/mnt/modelall/hf_cache` |
| TMPDIR | `/mnt/modelall/tmp` |

If your box differs, read `scripts/` and adjust env vars before running.

---

## 1. Order of operations

```bash
cd /mnt/modelall/ComfyUI/custom_nodes/ComfyUI-Dramabox

# 1. Vendor upstream source
bash scripts/fetch_upstream.sh

# 2. Confirm Hugging Face auth + gated repo access
bash scripts/hf_login_check.sh

# 3. Download weights (~17 GB, foreground or tmux)
bash scripts/download_models.sh

# 4. Install deps into the ComfyUI venv (auto-verifies torch family after)
bash scripts/install_deps.sh

# 5. Restart ComfyUI
pkill -9 -f main.py; sleep 5
cd /mnt/modelall/ComfyUI && source .venv/bin/activate
export HF_HOME=/mnt/modelall/hf_cache TMPDIR=/mnt/modelall/tmp
unset HF_HUB_ENABLE_HF_TRANSFER
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
nohup stdbuf -oL -eL python main.py --listen 0.0.0.0 --port 8188 \
    > /mnt/modelall/tmp/comfy.log 2>&1 &
sleep 30

grep -iE "ComfyUI-Dramabox|IMPORT FAILED|Traceback" /mnt/modelall/tmp/comfy.log | head -20
```

---

## 2. Dramabox-specific gotchas (G1 – G4)

### G1. torch family ABI drift (v3 playbook §3 mode G)

**Symptom**, Stage 1 import:

```
xFormers can't load C++/CUDA extensions. xFormers was built for:
    PyTorch 2.10.0+cu126 ... (you have 2.8.0+cu128)
...
RuntimeError: operator torchvision::nms does not exist
```

Or:

```
OSError: .../libtorchaudio.so: undefined symbol:
    _ZN3c104cuda29c10_cuda_check_implementationEiPKcS2_ib
```

**Root cause**. Upstream `requirements.txt` pinned a different torch version
than what the venv already had. `uv pip install -r requirements.txt`
downgraded torch but did NOT re-install `torchvision` / `torchaudio` /
`xformers`, leaving them linked against the old libtorch ABI. The next time
anything imports torchvision (e.g. via `transformers.AutoImageProcessor`,
which Dramabox triggers transitively through `ltx_pipelines/__init__.py`'s
eager video-pipeline import), the dlopen fails.

**Fix**. Reinstall the binary-ABI-bound packages against the current torch:

```bash
VENV=/mnt/modelall/ComfyUI/.venv/bin/python

# See full picture first
$VENV -c "
import importlib
for m in ['torch', 'torchvision', 'torchaudio', 'xformers',
         'triton', 'flash_attn', 'bitsandbytes']:
    try:
        x = importlib.import_module(m)
        print(f'  OK  {m}: {getattr(x, \"__version__\", \"?\")}')
    except Exception as e:
        print(f'  FAIL {m}: {type(e).__name__}: {str(e)[:100]}')
"

# Reinstall the failed ones, matched against current torch
uv pip uninstall --python $VENV torchvision torchaudio xformers
uv pip install --python $VENV \
    torchvision torchaudio xformers \
    --index-url https://download.pytorch.org/whl/cu128 \
    --no-cache-dir
```

(Replace `cu128` with whichever cuda your torch reports — `$VENV -c
"import torch; print(torch.version.cuda)"`.)

**Prevention (v0.1.1)**. `install_deps.sh` now pins the current torch
version into the override file before running upstream `requirements.txt`,
so upstream pins can't sneak through. It also runs an import check after
install and prints a directed fix if anything fails.

### G2. Upstream-default file names ≠ HF distribution file names

**Symptom**, Stage 2:

```
FileNotFoundError: No such file or directory:
.../dramabox_source/models/ltx-2.3-22b-dev.safetensors
```

**Root cause**. `inference_server.py:120-125`:

```python
self.checkpoint = checkpoint or str(MODELS / "ltx-2.3-22b-dev-audio-only-v13-merged.safetensors")
self.full_checkpoint = full_checkpoint or os.environ.get(
    "LTX_FULL_CHECKPOINT", str(MODELS / "ltx-2.3-22b-dev.safetensors"))
```

The defaults are internal Resemble names that don't exist on Hugging Face.
The HF distribution has these two files instead:

| Upstream default (code) | HF distribution (actual) | Size |
|---|---|---|
| `ltx-2.3-22b-dev-audio-only-v13-merged.safetensors` | `dramabox-dit-v1.safetensors` | 6.6 GB |
| `ltx-2.3-22b-dev.safetensors` | `dramabox-audio-components.safetensors` | 1.9 GB |

These are NOT the LTX-2.3 22 B base model (despite the names). Dramabox is a
3.3 B audio-only fine-tune. **Do not download `Lightricks/LTX-2.3`** — it
isn't needed and is ~44 GB.

**Fix (v0.1.1, automatic)**. `DramaboxLoader` resolves the actual cached
paths from `$HF_HOME/hub/models--ResembleAI--Dramabox/snapshots/<hash>/` and
passes them as `checkpoint=` / `full_checkpoint=` kwargs to `TTSServer`.

**Fix (manual, v0.1.0)**. Symlink both files to the upstream names:

```bash
PKG=/mnt/modelall/ComfyUI/custom_nodes/ComfyUI-Dramabox
HF_HOME=/mnt/modelall/hf_cache

DIT=$(find $HF_HOME -path "*ResembleAI*Dramabox*" -name "dramabox-dit-v1.safetensors" | head -1)
COMP=$(find $HF_HOME -path "*ResembleAI*Dramabox*" -name "dramabox-audio-components.safetensors" | head -1)

mkdir -p $PKG/dramabox_source/models
cd $PKG/dramabox_source/models
ln -sf "$DIT" ltx-2.3-22b-dev-audio-only-v13-merged.safetensors
ln -sf "$COMP" ltx-2.3-22b-dev.safetensors
```

`scripts/download_models.sh` in v0.1.1 does this automatically as a defensive
fallback — the symlinks coexist with the Loader's HF-cache resolution.

### G3. `torch.compile` cold-start cost on first generation

**Symptom**. First generation reports something like:

```
INFO Total: 269.25s for 6.7s audio
```

…but Resemble advertises 2.5 s on H100. Even accounting for H100 vs RTX 3090,
that's an order of magnitude too slow.

**Root cause**. Upstream `TTSServer.__init__` defaults `compile_model=True`.
`torch.compile` JIT-compiles the velocity model graph on the first forward
pass, which takes 3–5 minutes. The second generation pays nothing and runs at
steady-state speed (~25 s on Ampere).

**Behavior in v0.1.1**. The `DramaboxLoader` node exposes `compile_model` as
an input with **`compile_model=False` as the default** — explicit opt-in.

| Use case | Recommendation |
|---|---|
| One-shot / debugging | `compile_model=False` (fast first gen, slower steady state) |
| Batch (≥3 generations) | `compile_model=True` (eat the compile cost once) |
| Always-on server | `compile_model=True`, warm it during startup |

### G4. `bitsandbytes` is required (Gemma 4-bit), not optional

**Symptom**. Stage 2 fails with an import error mentioning `bnb` or
`bitsandbytes` after the Gemma download completes.

**Root cause**. `TTSServer.__init__` defaults `bnb_4bit=True`, and the
Hugging Face Gemma snapshot ships with `quantization_config.json` baked in,
so `transformers` will demand `bitsandbytes` regardless of the flag unless
you explicitly download a non-quantized Gemma.

**Fix**.

```bash
uv pip install --python /mnt/modelall/ComfyUI/.venv/bin/python \
    --force-reinstall --no-cache-dir bitsandbytes
```

If `bitsandbytes` is on the v3 §3 mode G ABI-drift list (rare), also pass
`--index-url https://download.pytorch.org/whl/cu128` (or whatever matches
your torch).

---

## 3. Smoke test (per-stage, v3 §13.2)

```python
# /mnt/modelall/tmp/dramabox_smoke.py — see test helpers tarball
```

Each stage maps to a different failure class:

* **Stage 1 failure** → §G1 (torch ABI) or upstream import drift (v3 §3 mode E)
* **Stage 2 failure** → §G2 (file names), §G4 (bitsandbytes), or VRAM (v3 §8)
* **Stage 3 failure** → real generation runtime → paste the traceback

In v0.1.1 the smoke test should reach Stage 3 without symlinks or env vars
once Stage 1 (torch ABI) is fixed once.

---

## 4. Sample server log on a clean v0.1.1 start

```
[ComfyUI-Dramabox] v0.1.1 loaded from .../ComfyUI-Dramabox/__init__.py
[ComfyUI-Dramabox/runtime] v0.1.1 module loaded from .../nodes/__init__.py
[ComfyUI-Dramabox] sys.path += .../ComfyUI-Dramabox/dramabox_source
...
[dramabox/loader] resolved weights:
  checkpoint     = /mnt/modelall/hf_cache/hub/models--ResembleAI--Dramabox/snapshots/.../dramabox-dit-v1.safetensors
  full_checkpoint= /mnt/modelall/hf_cache/hub/models--ResembleAI--Dramabox/snapshots/.../dramabox-audio-components.safetensors
[dramabox/loader] cold-loading TTSServer device=cuda:0 dtype=bf16 compile=False bnb_4bit=True
[dramabox/loader] post-load cuda_alloc=18.42 GB free=4.81 GB total=23.59 GB
[dramabox/loader] cold-load done in 142.3s
[dramabox/generate] start  cfg=2.5 stg=1.5 seed=42 voice_ref=<none> ...
[dramabox/generate] done in 25.84s → /mnt/modelall/tmp/comfyui_dramabox_gen_.../out.wav
```

If first gen still shows >100 s with `compile_model=False`, check
`nvidia-smi` for sm util — if it's saturated you're CPU-bound on the text
encoder; the prompt encoder runs on the Gemma 4-bit path which is sequential.
