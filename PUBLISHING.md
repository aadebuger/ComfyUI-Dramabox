# Publishing to GitHub

Step-by-step for cutting a `ComfyUI-Dramabox` release on
`github.com/aadebuger/ComfyUI-Dramabox`. Follows v3 ComfyUI playbook §14
conventions.

---

## 1. Pre-flight (local box)

```bash
# Unpack the release tarball
cd ~/Downloads
tar xzf ComfyUI-Dramabox-0.1.2.tar.gz
cd ComfyUI-Dramabox

# Verify the package is sane
python3 -c "import ast, os
for r, _, fs in os.walk('.'):
    if '.git' in r: continue
    for f in fs:
        if f.endswith('.py'):
            ast.parse(open(os.path.join(r, f)).read())
print('python OK')"
for s in scripts/*.sh; do bash -n "$s" && echo OK $s; done

# Confirm vendored upstream is NOT included (it's gitignored)
test ! -d dramabox_source && echo "vendor correctly absent"
```

---

## 2. Initial push (one-time)

```bash
git init
git add .
git commit -m "v0.1.2: initial public release

- 3 ComfyUI nodes (loader / generate / voice-ref) wrapping ResembleAI/Dramabox
- HF cache auto-resolve for upstream's mismatched default filenames
- standalone websocket-client-only CLI (single-shot + JSON batch, resumable)
- defensive scripts: vendor fetch, uv-based install with torch ABI guards,
  hf download with symlink fallback, gated-repo auth check
- v3 ComfyUI playbook conventions throughout"

git remote add origin git@github.com:aadebuger/ComfyUI-Dramabox.git
git branch -M main
git push -u origin main

git tag -a v0.1.2 -m "v0.1.2 — initial public release"
git push origin v0.1.2
```

If the repo doesn't exist yet, create it empty on GitHub first
(no README, no LICENSE — those come from the push).

---

## 3. Repository metadata (GitHub UI)

### About

Set on the right side of the repo page (gear icon next to "About"):

**Description**:
```
ComfyUI nodes + CLI for Resemble AI Dramabox — prompt-driven expressive TTS with voice cloning, built on LTX-2.3.
```

**Website** (optional):
```
https://huggingface.co/ResembleAI/Dramabox
```

**Topics** (10 tags, comma-separated when adding):
```
comfyui
comfyui-nodes
comfyui-custom-nodes
tts
text-to-speech
voice-cloning
dramabox
ltx-2
resemble-ai
audio-generation
```

### Settings

- [x] Issues enabled
- [x] Discussions disabled (PRs + issues are enough)
- [x] Wiki disabled (docs live in the repo)
- [x] Projects disabled
- [x] "Automatically delete head branches" enabled (after PR merge)
- [x] Branch protection on `main`: require PR + at least 1 review *(after the
      first external contributor; not needed for solo)*

---

## 4. GitHub Release for v0.1.2

Go to **Releases → Draft a new release**. Tag: `v0.1.2` (already pushed).

**Release title**:
```
v0.1.2 — initial public release
```

**Release body** (copy directly from `CHANGELOG.md`, formatted for the
Releases page):

```markdown
First public release of ComfyUI-Dramabox — ComfyUI custom nodes plus a
standalone CLI for [ResembleAI/Dramabox](https://huggingface.co/ResembleAI/Dramabox),
an expressive TTS model with voice cloning built on Lightricks' LTX-2.3.

## Highlights

- **3 nodes**: `DramaboxLoader`, `DramaboxGenerate`, `DramaboxVoiceRefFromPath`
  — output `AUDIO` that plugs into ComfyUI's `Preview Audio` / `Save Audio`.
- **Warm cache** on the loader: subsequent generations skip the 2-3 minute
  cold load. `evict_others=True` keeps it polite on 24 GB cards.
- **HF cache auto-resolve**: works around upstream's mismatched default
  filenames (`ltx-2.3-22b-dev-*.safetensors` ↔ `dramabox-*.safetensors`)
  without symlinks or env vars.
- **CLI is websocket-client-only**: copy two files, `pip install websocket-client`,
  drive a remote Dramabox-equipped ComfyUI server from a laptop / scheduler /
  CI runner. No torch or ComfyUI on the client.
- **Resumable batch driver** with health check, per-item overrides, retries
  — designed for daily vocab-card pipelines.
- **uv-based install scripts** that pin torch and verify the binary-ABI
  family (torchvision / torchaudio / xformers / bitsandbytes) after install,
  catching v3 §3 mode G drift before it bites at runtime.

## Requirements

- NVIDIA GPU, ~24 GB VRAM (tested on RTX 3090, sm_86 + H100)
- CUDA 12.x
- ~17 GB disk for weights (Dramabox 8.5 GB + Gemma 4-bit 8 GB)
- ComfyUI with audio node support

## Installation

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/aadebuger/ComfyUI-Dramabox
cd ComfyUI-Dramabox
bash scripts/fetch_upstream.sh
bash scripts/hf_login_check.sh
bash scripts/download_models.sh
bash scripts/install_deps.sh
```

Full setup notes: [INSTALL_NOTES.md](INSTALL_NOTES.md) (including the four
Dramabox-specific gotchas G1-G4: torch ABI drift, default-filename mismatch,
torch.compile cold cost, bitsandbytes requirement).

## Known limitations

- First generation pays a `torch.compile` cost when `compile_model=True`
  (~3-5 min on Ampere). Default is `compile_model=False` for predictable
  cold-start; flip it on for batch / always-on servers.
- 22B-sounding filenames in upstream code are misleading; Dramabox is a
  3.3B audio-only model. No need to download `Lightricks/LTX-2.3` despite
  the appearance.

## License

Wrapper: Apache-2.0. Model weights: LTX-2 Community License (Lightricks).
```

Check **"Set as the latest release"**. Publish.

---

## 5. Submit to ComfyUI-Manager

The ComfyUI-Manager keeps a JSON list of community custom_nodes. Adding an
entry makes the node installable through the Manager UI.

### Repository

`github.com/ltdrdata/ComfyUI-Manager`

### File to edit

`custom-node-list.json` — append an entry to the `custom_nodes` array.

### Entry to add

```json
{
    "author": "aadebuger",
    "title": "ComfyUI-Dramabox",
    "id": "comfyui-dramabox",
    "reference": "https://github.com/aadebuger/ComfyUI-Dramabox",
    "files": [
        "https://github.com/aadebuger/ComfyUI-Dramabox"
    ],
    "install_type": "git-clone",
    "description": "ComfyUI nodes + CLI for ResembleAI Dramabox — prompt-driven expressive TTS with voice cloning, built on LTX-2.3. Requires ~24 GB VRAM. Auto-resolves weights from HF cache; standalone websocket-client-only CLI for batch pipelines."
}
```

### PR commands

```bash
gh repo fork ltdrdata/ComfyUI-Manager --clone
cd ComfyUI-Manager
git checkout -b add-comfyui-dramabox

# Edit custom-node-list.json — keep alphabetic order under the relevant
# category. Validate JSON before commit:
python3 -m json.tool custom-node-list.json > /dev/null && echo "json OK"

git add custom-node-list.json
git commit -m "Add ComfyUI-Dramabox

ComfyUI nodes for ResembleAI Dramabox (LTX-2.3 expressive TTS with voice
cloning). 3 nodes + standalone websocket-client-only CLI. Auto-resolves
weights from HF cache."
git push -u origin add-comfyui-dramabox

gh pr create --title "Add ComfyUI-Dramabox" \
    --body "Adds an entry for ComfyUI-Dramabox, ComfyUI nodes and CLI for ResembleAI's Dramabox model (LTX-2.3 expressive TTS with voice cloning).

- Repo: https://github.com/aadebuger/ComfyUI-Dramabox
- Model: https://huggingface.co/ResembleAI/Dramabox
- License: wrapper Apache-2.0; weights LTX-2 Community

Tested on ComfyUI + RTX 3090 + CUDA 12.x with the included smoke test (3-stage end-to-end)."
```

After the PR merges, the node appears in ComfyUI-Manager's catalog within
a few hours (the Manager re-pulls the list periodically).

---

## 6. Follow-up release flow

For subsequent versions (0.1.3, 0.2.0, ...):

```bash
# 1. Update CHANGELOG.md with the new entry at the top
# 2. Bump version in pyproject.toml + __init__.py + nodes/__init__.py
# 3. Verify
python3 -c "import ast, os
for r,_,fs in os.walk('.'):
    if '.git' in r: continue
    for f in fs:
        if f.endswith('.py'):
            ast.parse(open(os.path.join(r,f)).read())
print('OK')"

# 4. Commit
git add CHANGELOG.md pyproject.toml __init__.py nodes/__init__.py
git commit -m "vX.Y.Z: <one-line summary>

<longer bullets matching CHANGELOG>"
git push

# 5. Tag and push
git tag -a vX.Y.Z -m "vX.Y.Z"
git push origin vX.Y.Z

# 6. Draft release on GitHub from the new tag, copy CHANGELOG entry
```

---

## 7. After-release checklist

- [ ] README badge: latest version number current
- [ ] Open an issue / Discussion announcement post if there are breaking changes
- [ ] Cross-link from any related repos (e.g. if you publish a daily-vocab pipeline that uses this, link both ways)
- [ ] Make sure the README screenshots/log samples are not from a stale version
- [ ] If a v3 ComfyUI playbook section changes (e.g. new §3 mode), update
      `INSTALL_NOTES.md` reference numbers

---

## Appendix: README badges (optional)

Drop these near the top of `README.md` once the repo is up:

```markdown
![License](https://img.shields.io/github/license/aadebuger/ComfyUI-Dramabox)
![Release](https://img.shields.io/github/v/release/aadebuger/ComfyUI-Dramabox)
![Stars](https://img.shields.io/github/stars/aadebuger/ComfyUI-Dramabox)
[![Upstream Dramabox](https://img.shields.io/badge/upstream-resemble--ai%2FDramaBox-blue)](https://github.com/resemble-ai/DramaBox)
[![Model HF](https://img.shields.io/badge/🤗-ResembleAI%2FDramabox-yellow)](https://huggingface.co/ResembleAI/Dramabox)
```
