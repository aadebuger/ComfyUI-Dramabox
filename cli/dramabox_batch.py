"""Batch Dramabox TTS driver against a remote ComfyUI server.

Matches v3 ComfyUI playbook §12 套路 C:
- already-existing files auto-skip (resumable)
- ``sanitize_filename`` handles CJK / odd chars
- per-item retry x2
- health check (``/system_stats`` + ``/object_info``) before kicking off
- imports :class:`ComfyClient` + :func:`build_workflow` from ``dramabox_cli`` —
  no duplicate workflow logic.

Input JSON
----------
Either a list of records or ``{"items": [...]}``. Each record:

    {
      "id": "0001",                    # used as filename stem (sanitized)
      "prompt": "A warm announcer ...",
      "voice_sample": "/abs/path/ref.wav",   # optional
      "cfg_scale": 2.5,                # optional, overrides --cfg-scale
      "stg_scale": 1.5,                # optional
      "seed": 42                       # optional
    }

Run::

    /mnt/modelall/ComfyUI/.venv/bin/python dramabox_batch.py vocab.json \\
        --ip 10.8.0.12 --out-dir /mnt/modelall/results/dramabox \\
        --limit 16 --ws-recv-timeout 1200
"""
from __future__ import annotations

import argparse
import json
import os.path as osp
import re
import sys
import time
from pathlib import Path
from typing import Any
from urllib import request as urlrequest

# Reuse the CLI's ComfyClient / build_workflow / extract_audio_files
sys.path.insert(0, osp.dirname(osp.abspath(__file__)))
from dramabox_cli import ComfyClient, build_workflow, extract_audio_files  # noqa: E402


_BAD_FN = re.compile(r"[^\w\-.]+", re.UNICODE)


def sanitize_filename(stem: str) -> str:
    """Keep CJK / latin word chars, replace everything else with '_'."""
    s = _BAD_FN.sub("_", stem).strip("._")
    return s or "item"


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------
def health_check(server: str, *, required_nodes: list[str]) -> bool:
    try:
        with urlrequest.urlopen(f"http://{server}/system_stats", timeout=10) as r:
            r.read()
    except Exception as exc:
        print(f"[batch] /system_stats failed: {exc}", file=sys.stderr)
        return False

    try:
        with urlrequest.urlopen(f"http://{server}/object_info", timeout=30) as r:
            info = json.loads(r.read().decode("utf-8"))
    except Exception as exc:
        print(f"[batch] /object_info failed: {exc}", file=sys.stderr)
        return False

    missing = [n for n in required_nodes if n not in info]
    if missing:
        print(f"[batch] required nodes missing on server: {missing}", file=sys.stderr)
        return False

    print(f"[batch] health check OK ({len(required_nodes)} nodes registered)", flush=True)
    return True


# ---------------------------------------------------------------------------
# Input loading
# ---------------------------------------------------------------------------
def load_items(path: Path) -> list[dict]:
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw)
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict) and isinstance(data.get("items"), list):
        items = data["items"]
    else:
        raise ValueError(
            f"Expected a JSON list or {{'items': [...]}}, got {type(data).__name__}"
        )
    out = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            print(f"[batch] skip non-dict entry at index {i}", file=sys.stderr)
            continue
        if "prompt" not in item:
            print(f"[batch] skip entry without 'prompt' at index {i}", file=sys.stderr)
            continue
        item.setdefault("id", f"{i:04d}")
        out.append(item)
    return out


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------
def parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Batch Dramabox TTS against ComfyUI")
    ap.add_argument("items_json", type=Path, help="JSON file with batch items")

    # Server
    ap.add_argument("--ip", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8188)
    ap.add_argument("--server", default=None)

    # GPU / model
    ap.add_argument("--gpu", type=int, default=0)
    ap.add_argument("--dtype", choices=["bf16", "fp16", "fp32"], default="bf16")
    ap.add_argument("--model-root", default="")
    ap.add_argument("--lora", default="")

    # Sampling defaults (per-item can override)
    ap.add_argument("--cfg-scale", type=float, default=2.5)
    ap.add_argument("--stg-scale", type=float, default=1.5)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--duration-multiplier", type=float, default=1.1)
    ap.add_argument("--gen-duration", type=float, default=0.0)
    ap.add_argument("--ref-duration", type=float, default=10.0)
    ap.add_argument("--rescale-scale", default="auto")
    ap.add_argument("--no-watermark", action="store_true")

    # Batch control
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--limit", type=int, default=0,
                    help="Stop after N successful generations (0 = all)")
    ap.add_argument("--force", action="store_true",
                    help="Re-generate even if output already exists")
    ap.add_argument("--retries", type=int, default=2)

    # Debug
    ap.add_argument("--timeout", type=float, default=1800.0)
    ap.add_argument("--ws-recv-timeout", type=float, default=1200.0)
    ap.add_argument("--dry-run", action="store_true")

    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    server = args.server or f"{args.ip}:{args.port}"
    args.out_dir.mkdir(parents=True, exist_ok=True)

    items = load_items(args.items_json)
    print(f"[batch] loaded {len(items)} items from {args.items_json}", flush=True)
    if args.dry_run:
        for it in items[:5]:
            print(json.dumps(it, ensure_ascii=False)[:200])
        return 0

    if not health_check(server, required_nodes=["DramaboxLoader", "DramaboxGenerate"]):
        return 4

    device = "cpu" if args.gpu < 0 else f"cuda:{args.gpu}"
    client = ComfyClient(server=server, ws_recv_timeout=args.ws_recv_timeout)

    n_done = 0
    n_skip = 0
    n_fail = 0
    t_start = time.time()

    for idx, item in enumerate(items, 1):
        if args.limit and n_done >= args.limit:
            print(f"[batch] limit {args.limit} reached, stop", flush=True)
            break

        stem = sanitize_filename(str(item.get("id") or f"{idx:04d}"))
        out_path = args.out_dir / f"{stem}.wav"
        if out_path.exists() and not args.force:
            print(f"[batch] skip (exists): {out_path.name}", flush=True)
            n_skip += 1
            continue

        # ---- Upload voice ref if present ----
        voice_ref_filename = None
        sample_path = item.get("voice_sample")
        if sample_path:
            if not osp.isfile(sample_path):
                print(f"[batch] {stem}: voice_sample missing: {sample_path}",
                      file=sys.stderr)
                n_fail += 1
                continue
            try:
                voice_ref_filename = client.upload_image(sample_path)
            except Exception as exc:
                print(f"[batch] {stem}: voice upload failed: {exc}", file=sys.stderr)
                n_fail += 1
                continue

        # ---- Build workflow ----
        wf = build_workflow(
            prompt=item["prompt"],
            cfg_scale=float(item.get("cfg_scale", args.cfg_scale)),
            stg_scale=float(item.get("stg_scale", args.stg_scale)),
            seed=int(item.get("seed", args.seed)),
            watermark=not args.no_watermark,
            voice_ref_filename=voice_ref_filename,
            duration_multiplier=float(item.get("duration_multiplier",
                                                args.duration_multiplier)),
            gen_duration=float(item.get("gen_duration", args.gen_duration)),
            ref_duration=float(item.get("ref_duration", args.ref_duration)),
            rescale_scale=str(item.get("rescale_scale", args.rescale_scale)),
            device=device,
            dtype=args.dtype,
            model_root=args.model_root,
            lora_path=args.lora,
            save_prefix=f"dramabox_batch_{stem}",
        )

        # ---- Run with retries ----
        ok = False
        for attempt in range(args.retries + 1):
            try:
                t0 = time.time()
                hist = client.run(wf, timeout_s=args.timeout)
                files = extract_audio_files(hist, "save")
                if not files:
                    raise RuntimeError("no audio in history outputs")
                rec = files[0]
                raw = client.view(rec["filename"], rec.get("subfolder", ""),
                                  rec.get("type", "output"))
                out_path.write_bytes(raw)
                elapsed = time.time() - t0
                print(
                    f"[batch] {idx}/{len(items)} {stem} OK "
                    f"({len(raw)} bytes, {elapsed:.1f}s)",
                    flush=True,
                )
                ok = True
                n_done += 1
                break
            except Exception as exc:
                print(
                    f"[batch] {idx}/{len(items)} {stem} attempt {attempt + 1} "
                    f"failed: {exc}",
                    file=sys.stderr,
                )
                time.sleep(2.0 * (attempt + 1))

        if not ok:
            n_fail += 1

    elapsed = time.time() - t_start
    print(
        f"[batch] DONE total={len(items)} done={n_done} skip={n_skip} "
        f"fail={n_fail} in {elapsed:.1f}s",
        flush=True,
    )
    return 0 if n_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
