# ComfyUI-Dramabox CLI

Run Dramabox TTS against a remote ComfyUI server.

## Dependencies

These two files (`dramabox_cli.py` and `dramabox_batch.py`) are
**standalone-portable**. The only third-party requirement is
`websocket-client`; everything else is Python stdlib (urllib for HTTP, json,
argparse, uuid, pathlib).

```bash
# Mac / laptop / CI runner / anywhere with Python 3.10+:
uv pip install -r cli/requirements.txt
# or:
pip install websocket-client
```

You do **not** need:
- ComfyUI installed
- torch / transformers / accelerate / diffusers / safetensors
- soundfile / librosa / torchaudio
- the full `ComfyUI-Dramabox` package on PYTHONPATH

If you just want to drive a remote Dramabox-equipped ComfyUI server from your
laptop, copy these two files anywhere, install `websocket-client`, and run.

## Single shot (`dramabox_cli.py`)

```bash
# Without voice cloning (model picks a voice from the prompt):
python dramabox_cli.py \
    'A warm announcer says, "Welcome to the show."' \
    --ip 10.8.0.12 --out /mnt/modelall/results/welcome.wav

# With voice cloning (10+ second reference):
python dramabox_cli.py \
    'A child gasps, "Wow, look at that!"' \
    --voice-sample ./ref10s.wav \
    --ip 10.8.0.12 --out /mnt/modelall/results/wow.wav

# Debug — dump the workflow JSON so you can load it in the ComfyUI UI:
python dramabox_cli.py 'hello world' \
    --dump-workflow /mnt/modelall/tmp/wf.json
```

Useful flags:

| Flag | Default | Notes |
|---|---|---|
| `--cfg-scale` | `2.5` | Lower = more natural; higher = more text-faithful |
| `--stg-scale` | `1.5` | Skip-token guidance (block 29) |
| `--seed` | `42` | Reproducibility |
| `--gen-duration` | `0` (auto) | Force output length in seconds (20–60 for music) |
| `--ref-duration` | `10.0` | How many seconds of the voice reference to condition on (3–30) |
| `--rescale-scale` | `auto` | Latent-side CFG std-rescale; `0` to disable |
| `--no-watermark` | off | Skip Resemble Perth watermark (debug only) |
| `--ws-recv-timeout` | `600` | Raise to `1200+` on the first cold load |

## Batch (`dramabox_batch.py`)

Designed for the daily AI-news vocabulary-card pipeline. Reads a JSON file,
calls the server once per item, drops `.wav` files into `--out-dir`, skips
items whose output already exists (resumable).

Input format:

```json
[
  {
    "id": "0001",
    "prompt": "A warm announcer says, \"Welcome.\"",
    "voice_sample": "/abs/path/ref10s.wav",
    "cfg_scale": 2.5
  },
  {
    "id": "0002",
    "prompt": "An exhausted father sighs, \"Sweetie, daddy is asking very nicely.\""
  }
]
```

Or wrapped: `{"items": [ ... ]}`.

```bash
python dramabox_batch.py \
    /mnt/modelall/results/vocab_today.json \
    --ip 10.8.0.12 \
    --out-dir /mnt/modelall/results/dramabox/today \
    --limit 16 \
    --ws-recv-timeout 1200
```

Behaviour:

* **Health check** on startup: hits `/system_stats` and `/object_info`, refuses
  to run if `DramaboxLoader` / `DramaboxGenerate` aren't registered.
* **Resumable**: if `<id>.wav` already exists in `--out-dir`, skips that item.
  Pass `--force` to overwrite.
* **Retries**: each item retries up to `--retries` times (default 2) before
  counting as a failure.
* **Per-item overrides**: any of `cfg_scale`, `stg_scale`, `seed`,
  `duration_multiplier`, `gen_duration`, `ref_duration`, `rescale_scale` in a
  JSON entry takes precedence over the global CLI flag.

## Standalone deploy on a non-ComfyUI machine

The portable workflow: grab two files, install one dep, run.

```bash
# On the client (Mac, laptop, scheduler box, CI runner, anywhere):

# 1. Get the two files
mkdir -p ~/dramabox && cd ~/dramabox
scp server:/mnt/modelall/ComfyUI/custom_nodes/ComfyUI-Dramabox/cli/dramabox_cli.py .
scp server:/mnt/modelall/ComfyUI/custom_nodes/ComfyUI-Dramabox/cli/dramabox_batch.py .

# Or pull from a release tarball — they're at the top of cli/ in the archive.

# 2. One dependency
pip install websocket-client

# 3. Use
python dramabox_cli.py 'hello, world' --ip 10.8.0.12 --out hello.wav
```

That's it. No environment muddling, no torch on the laptop.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `[batch] required nodes missing` | nodes didn't load on server | check `comfy.log` for `IMPORT FAILED` on the server, see main INSTALL_NOTES |
| WebSocket idle timeout on first call | cold load (3–5 min) | `--ws-recv-timeout 1800` |
| `voice_sample` rejected | wrong format/sample rate | resample to 24 kHz mono wav |
| All items fail with `Illegal header value` | `kernels==0.14.0` bug on server (v3 §3 模式 F) | `uv pip uninstall kernels` on the SERVER, not the client |
| OOM on warm server | Dramabox peaks ~24 GB | restart ComfyUI on the server; evict the loader; close any other models |
| `ModuleNotFoundError: websocket` | dep missing on client | `pip install websocket-client` |
