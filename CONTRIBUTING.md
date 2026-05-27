# Contributing to ComfyUI-Dramabox

Thanks for your interest. This is an indie project; PRs are welcome but kept
small and focused.

## Quick start

```bash
git clone https://github.com/aadebuger/ComfyUI-Dramabox
cd ComfyUI-Dramabox
bash scripts/fetch_upstream.sh   # vendor resemble-ai/DramaBox
bash scripts/install_deps.sh     # install into your ComfyUI venv
```

The v3 ComfyUI playbook conventions apply:

- **`uv` everywhere** — never `pip install` or `python -m pip`.
- **`/mnt/modelall/tmp`**, never `/tmp` — the v3 box's root partition is small.
- **`hf` CLI**, not `huggingface-cli` (deprecated in `huggingface_hub` ≥ 1.x).
- **Banners** at the top of `__init__.py` files (stdout + stderr); see `nodes/__init__.py`.
- **Cache evict** by default — 24 GB cards can't keep two big models warm.
- **API-format workflows** for the CLI (string node ids, `[upstream, idx]`
  references), not UI format.

If you don't run on a v3-style box, that's fine — just adapt the paths in
`scripts/install_deps.sh` and `scripts/download_models.sh` before running.

## Layout

```
ComfyUI-Dramabox/
├── nodes/             # ComfyUI custom nodes (loader / generator / voice_ref)
├── cli/               # standalone websocket-client-only CLI
├── scripts/           # uv install / hf download / vendor fetch
├── dramabox_source/   # vendored upstream — gitignored, fetched by script
├── example_workflows/ # API-format workflow JSONs
└── INSTALL_NOTES.md   # field notes + Dramabox-specific gotchas (G1-G4)
```

## What good PRs look like

1. **One concern per PR.** Either a bug fix, a new node input, a doc tweak —
   not all three together.
2. **Update CHANGELOG.md** in the same PR. Follow the Keep-a-Changelog format
   already in there.
3. **Run the smoke test before pushing**:
   ```bash
   /mnt/modelall/ComfyUI/.venv/bin/python /path/to/dramabox_smoke.py
   ```
4. **Bump version** in `pyproject.toml`, `__init__.py`, and `nodes/__init__.py`
   if behavior or interface changes.
5. **Don't break the CLI's "websocket-client only" guarantee** — if you add a
   new dep to `dramabox_cli.py` or `dramabox_batch.py` it has to go through
   the stdlib (or be a very strong case justified in the PR).

## What to test before opening a PR

| Change touches | Run |
|---|---|
| `nodes/loader.py` | smoke test (3 stages) + ComfyUI cold start + cache hit on 2nd call |
| `nodes/generator.py` | example_workflow + voice-cloning path + watermark on/off |
| `cli/*.py` | CLI single shot + CLI batch with `--limit 2` |
| `scripts/install_deps.sh` | full fresh install on a clean venv |
| `scripts/download_models.sh` | re-run on existing cache (should be idempotent) |

## Bug reports

See `.github/ISSUE_TEMPLATE/bug_report.md` — the more of those fields you can
fill in, the faster the round-trip.

## Style

- Python: stdlib + `websocket-client` for CLI; whatever the ComfyUI venv has
  for nodes. No Black / isort hard requirements — readable beats consistent.
- Print-debugging is fine; logging frameworks are not. Match the existing
  `[dramabox/loader]` / `[dramabox/generate]` / `[cli]` / `[batch]` tag style.
- Inline comments explaining *why*, not *what*.

## License

By contributing you agree the wrapper code is Apache-2.0. The Dramabox model
weights remain under the LTX-2 Community License (Lightricks).
