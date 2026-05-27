---
name: Bug report
about: Something doesn't work — please include the diagnostic info below
title: '[bug] '
labels: bug
assignees: ''
---

## What happened
<!-- One or two sentences. What did you try, what did you expect, what did you get? -->

## Environment

- ComfyUI-Dramabox version: <!-- check `pyproject.toml` or the banner line -->
- ComfyUI commit / version: <!-- `git -C /path/to/ComfyUI rev-parse --short HEAD` -->
- OS: <!-- e.g. Ubuntu 22.04 -->
- GPU: <!-- e.g. RTX 3090 24 GB, sm_86 -->
- CUDA driver / runtime: <!-- `nvidia-smi | head -3` -->
- Python: <!-- `python --version` -->
- Server- or client-side: <!-- where the error appears -->

## Reproduction

The shortest command / workflow that triggers it:

```
# paste here
```

If you have a custom `model_root` or LoRA, mention it.

## Symptom checks — pre-flight

Please paste the output of each block (or X out anything that's not applicable):

**Banner & node registration**
```bash
grep -E "ComfyUI-Dramabox" /mnt/modelall/tmp/comfy.log | tail -10
curl -s http://YOUR-SERVER:8188/object_info | python3 -c "
import json,sys; d=json.load(sys.stdin)
for n in ['DramaboxLoader','DramaboxGenerate','DramaboxVoiceRefFromPath']:
    print(f'  {n}: {\"OK\" if n in d else \"MISSING\"}')"
```

**Torch family health (catches v3 §3 mode G ABI drift)**
```bash
VENV=/mnt/modelall/ComfyUI/.venv/bin/python
$VENV -c "
import importlib
for m in ['torch','torchvision','torchaudio','xformers','bitsandbytes']:
    try:
        x = importlib.import_module(m)
        print(f'  OK   {m}: {getattr(x, \"__version__\", \"?\")}')
    except Exception as e:
        print(f'  FAIL {m}: {type(e).__name__}: {str(e)[:120]}')"
```

**Weight resolution**
```bash
HF_HOME=${HF_HOME:-/mnt/modelall/hf_cache}
ls -la $HF_HOME/hub/models--ResembleAI--Dramabox/snapshots/*/*.safetensors 2>/dev/null
find $HF_HOME -path "*ResembleAI*Dramabox*" -name "*.safetensors" 2>/dev/null
```

## Traceback

```
# full Python traceback, please don't truncate
```

## What I tried

<!--
Did you already try any of these? Tick the ones you did.

- [ ] Restart ComfyUI (`pkill -9 -f main.py; sleep 5`)
- [ ] Re-run `bash scripts/install_deps.sh`
- [ ] Re-run `bash scripts/download_models.sh`
- [ ] `uv pip uninstall kernels` (v3 §3 mode F)
- [ ] Reinstall torchvision/torchaudio/xformers matching torch (§G1 in INSTALL_NOTES)
- [ ] `force_reload=True` on the Loader node
- [ ] Smoke test passed in isolation (`dramabox_smoke.py`)
-->
