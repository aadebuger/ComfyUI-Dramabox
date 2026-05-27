"""Single-shot Dramabox TTS CLI driver against a remote ComfyUI server.

Follows v3 ComfyUI playbook §5 (ComfyClient + build_workflow + extract) and
§12 套路 A (prompt + flags + optional file input).

Dependencies
------------
This file is **standalone-portable**. Its only third-party requirement is
``websocket-client``; everything else (HTTP, JSON, argparse, multipart upload,
uuid, pathlib) is Python standard library.

To run on any client machine (Mac, laptop, CI runner) without installing the
whole ComfyUI-Dramabox node package::

    # 1) Copy these two files to the client:
    #      cli/dramabox_cli.py
    #      cli/dramabox_batch.py    (optional, only if you want batch)
    # 2) Install the one dep:
    pip install websocket-client          # or: uv pip install websocket-client
    # 3) Run.

Examples
--------
    # No voice cloning, model picks a voice from the prompt:
    python dramabox_cli.py \\
        'A warm announcer says, "Welcome to the show."' \\
        --ip 10.8.0.12 --out /mnt/modelall/results/welcome.wav

    # With voice cloning:
    python dramabox_cli.py \\
        'A child gasps, "Wow! Look at that!"' \\
        --voice-sample /path/to/ref10s.wav \\
        --ip 10.8.0.12 --out /mnt/modelall/results/wow.wav

    # Dump workflow JSON for debugging in the ComfyUI UI:
    python dramabox_cli.py 'hello' --dump-workflow /mnt/modelall/tmp/wf.json
"""
from __future__ import annotations

import argparse
import json
import os
import os.path as osp
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Optional
from urllib import request as urlrequest
from urllib import parse as urlparse

import websocket  # websocket-client


# ---------------------------------------------------------------------------
# ComfyClient — minimal, matches v3 §5.1
# ---------------------------------------------------------------------------
class ComfyClient:
    def __init__(self, server: str = "127.0.0.1:8188", *,
                 ws_recv_timeout: float = 600.0, connect_timeout: float = 30.0):
        self.server = server
        self.client_id = str(uuid.uuid4())
        self.ws_recv_timeout = ws_recv_timeout
        self.connect_timeout = connect_timeout

    # ------------------------------------------------------------------
    # HTTP helpers
    # ------------------------------------------------------------------
    def _http(self, method: str, path: str, *, data: bytes | None = None,
              headers: dict | None = None) -> bytes:
        url = f"http://{self.server}{path}"
        req = urlrequest.Request(url, data=data, method=method, headers=headers or {})
        with urlrequest.urlopen(req, timeout=self.connect_timeout) as resp:
            return resp.read()

    def upload_image(self, file_path: str, *, overwrite: bool = True) -> str:
        """POST /upload/image — also used for arbitrary files (audio) by ComfyUI."""
        boundary = f"----dramaboxBoundary{uuid.uuid4().hex}"
        filename = osp.basename(file_path)
        with open(file_path, "rb") as f:
            payload = f.read()

        parts = []
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(
            f'Content-Disposition: form-data; name="image"; filename="{filename}"\r\n'
            f'Content-Type: application/octet-stream\r\n\r\n'.encode()
        )
        parts.append(payload)
        parts.append(b"\r\n")
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(b'Content-Disposition: form-data; name="overwrite"\r\n\r\n')
        parts.append(b"true" if overwrite else b"false")
        parts.append(b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        body = b"".join(parts)

        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        resp = self._http("POST", "/upload/image", data=body, headers=headers)
        info = json.loads(resp.decode("utf-8"))
        return info["name"]

    def submit(self, workflow: dict) -> str:
        body = json.dumps({"prompt": workflow, "client_id": self.client_id}).encode("utf-8")
        resp = self._http("POST", "/prompt", data=body,
                          headers={"Content-Type": "application/json"})
        info = json.loads(resp.decode("utf-8"))
        return info["prompt_id"]

    def history(self, prompt_id: str) -> dict:
        resp = self._http("GET", f"/history/{prompt_id}")
        return json.loads(resp.decode("utf-8"))

    def view(self, filename: str, subfolder: str = "", typ: str = "output") -> bytes:
        q = urlparse.urlencode({"filename": filename, "subfolder": subfolder, "type": typ})
        return self._http("GET", f"/view?{q}")

    # ------------------------------------------------------------------
    # Main run loop
    # ------------------------------------------------------------------
    def run(self, workflow: dict, *, timeout_s: float = 1800.0) -> dict:
        prompt_id = self.submit(workflow)
        print(f"[cli] submitted prompt_id={prompt_id}", flush=True)

        ws = websocket.WebSocket()
        ws_url = f"ws://{self.server}/ws?clientId={self.client_id}"
        ws.connect(ws_url, timeout=self.connect_timeout)
        # v3 §5.1: socket-level recv timeout for cold loads
        ws.settimeout(self.ws_recv_timeout)

        deadline = time.time() + timeout_s
        try:
            while True:
                if time.time() > deadline:
                    print("[cli] hit overall timeout; trying /history fallback", flush=True)
                    break
                try:
                    raw = ws.recv()
                except websocket.WebSocketTimeoutException:
                    # Cold-load idle; poll history to see if we missed completion.
                    hist = self.history(prompt_id)
                    if prompt_id in hist:
                        status = hist[prompt_id].get("status", {})
                        if status.get("completed"):
                            print("[cli] history says completed", flush=True)
                            return hist[prompt_id]
                    print("[cli] ws idle, still waiting...", flush=True)
                    continue

                if isinstance(raw, (bytes, bytearray)):
                    continue
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                mtype = msg.get("type")
                data = msg.get("data", {})
                if mtype == "executing" and data.get("node") is None and \
                        data.get("prompt_id") == prompt_id:
                    break
                if mtype == "execution_error" and data.get("prompt_id") == prompt_id:
                    raise RuntimeError(
                        f"ComfyUI execution_error: "
                        f"{json.dumps(data, ensure_ascii=False)[:1000]}"
                    )
        finally:
            try:
                ws.close()
            except Exception:
                pass

        hist = self.history(prompt_id)
        return hist.get(prompt_id, {})


# ---------------------------------------------------------------------------
# Workflow builder — API format (v3 §5.2)
# ---------------------------------------------------------------------------
def build_workflow(
    *,
    prompt: str,
    cfg_scale: float,
    stg_scale: float,
    seed: int,
    watermark: bool,
    voice_ref_filename: Optional[str] = None,
    duration_multiplier: float = 1.1,
    gen_duration: float = 0.0,
    ref_duration: float = 10.0,
    rescale_scale: str = "auto",
    device: str = "cuda:0",
    dtype: str = "bf16",
    model_root: str = "",
    lora_path: str = "",
    save_prefix: str = "dramabox",
) -> dict:
    wf: dict[str, dict] = {
        "loader": {
            "class_type": "DramaboxLoader",
            "inputs": {
                "device": device,
                "dtype": dtype,
                "model_root": model_root,
                "lora_path": lora_path,
                "force_reload": False,
                "evict_others": True,
            },
        },
        "generate": {
            "class_type": "DramaboxGenerate",
            "inputs": {
                "model": ["loader", 0],
                "prompt": prompt,
                "cfg_scale": cfg_scale,
                "stg_scale": stg_scale,
                "seed": seed,
                "watermark": watermark,
                "duration_multiplier": duration_multiplier,
                "gen_duration": gen_duration,
                "ref_duration": ref_duration,
                "rescale_scale": rescale_scale,
            },
        },
        "save": {
            "class_type": "SaveAudio",
            "inputs": {
                "audio": ["generate", 0],
                "filename_prefix": save_prefix,
            },
        },
    }

    if voice_ref_filename:
        wf["load_voice"] = {
            "class_type": "LoadAudio",
            "inputs": {"audio": voice_ref_filename},
        }
        wf["generate"]["inputs"]["voice_ref_audio"] = ["load_voice", 0]

    return wf


# ---------------------------------------------------------------------------
# History extraction
# ---------------------------------------------------------------------------
def extract_audio_files(history: dict, node_id: str) -> list[dict]:
    outs = history.get("outputs", {})
    if node_id not in outs:
        return []
    no = outs[node_id]
    # ComfyUI's SaveAudio puts records under "audio" key.
    for key in ("audio", "audios"):
        if key in no and isinstance(no[key], list):
            return no[key]
    return []


# ---------------------------------------------------------------------------
# argparse — standard v3 §6 set
# ---------------------------------------------------------------------------
def parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Dramabox single-shot CLI against ComfyUI")
    ap.add_argument("prompt", help="The Dramabox scene prompt")
    ap.add_argument("--voice-sample", default=None,
                    help="Optional path to a voice reference wav (10+ s)")

    # Server
    ap.add_argument("--ip", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8188)
    ap.add_argument("--server", default=None,
                    help="Full host:port, overrides --ip/--port")

    # GPU / model
    ap.add_argument("--gpu", type=int, default=0,
                    help="cuda:N (negative for cpu)")
    ap.add_argument("--dtype", choices=["bf16", "fp16", "fp32"], default="bf16")
    ap.add_argument("--model-root", default="",
                    help="Override Dramabox weights root (leave empty = HF cache)")
    ap.add_argument("--lora", default="", help="Optional Dramabox LoRA safetensors path")

    # Sampling
    ap.add_argument("--cfg-scale", type=float, default=2.5)
    ap.add_argument("--stg-scale", type=float, default=1.5)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--duration-multiplier", type=float, default=1.1)
    ap.add_argument("--gen-duration", type=float, default=0.0,
                    help="0 = auto-estimate from prompt")
    ap.add_argument("--ref-duration", type=float, default=10.0)
    ap.add_argument("--rescale-scale", default="auto",
                    help="'auto' or a float in [0, 1]")
    ap.add_argument("--no-watermark", action="store_true",
                    help="Skip the Resemble Perth watermark")

    # Output
    ap.add_argument("--out", type=Path, default=Path("./dramabox_out.wav"))
    ap.add_argument("--save-prefix", default="dramabox",
                    help="filename_prefix passed to SaveAudio")

    # Debug
    ap.add_argument("--dump-workflow", type=Path, default=None,
                    help="Save workflow JSON for UI inspection")
    ap.add_argument("--timeout", type=float, default=1800.0)
    ap.add_argument("--ws-recv-timeout", type=float, default=600.0,
                    help="WebSocket socket-level idle timeout (raise for cold loads)")

    return ap.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    server = args.server or f"{args.ip}:{args.port}"

    device = "cpu" if args.gpu < 0 else f"cuda:{args.gpu}"

    client = ComfyClient(server=server, ws_recv_timeout=args.ws_recv_timeout)

    # ----- Voice reference upload (if any) ---------------------------------
    voice_ref_filename: Optional[str] = None
    if args.voice_sample:
        sample_path = args.voice_sample
        if not osp.isfile(sample_path):
            print(f"[cli] voice sample not found: {sample_path}", file=sys.stderr)
            return 2
        print(f"[cli] uploading voice ref {sample_path}", flush=True)
        voice_ref_filename = client.upload_image(sample_path)
        print(f"[cli] uploaded as {voice_ref_filename}", flush=True)

    # ----- Build workflow ---------------------------------------------------
    wf = build_workflow(
        prompt=args.prompt,
        cfg_scale=args.cfg_scale,
        stg_scale=args.stg_scale,
        seed=args.seed,
        watermark=not args.no_watermark,
        voice_ref_filename=voice_ref_filename,
        duration_multiplier=args.duration_multiplier,
        gen_duration=args.gen_duration,
        ref_duration=args.ref_duration,
        rescale_scale=args.rescale_scale,
        device=device,
        dtype=args.dtype,
        model_root=args.model_root,
        lora_path=args.lora,
        save_prefix=args.save_prefix,
    )

    if args.dump_workflow:
        args.dump_workflow.parent.mkdir(parents=True, exist_ok=True)
        with open(args.dump_workflow, "w", encoding="utf-8") as f:
            json.dump(wf, f, ensure_ascii=False, indent=2)
        print(f"[cli] dumped workflow → {args.dump_workflow}", flush=True)

    # ----- Run --------------------------------------------------------------
    hist = client.run(wf, timeout_s=args.timeout)
    files = extract_audio_files(hist, "save")
    if not files:
        print("[cli] no audio in history outputs; full history follows:", file=sys.stderr)
        print(json.dumps(hist, ensure_ascii=False, indent=2, default=str)[:4000],
              file=sys.stderr)
        return 3

    rec = files[0]
    raw = client.view(rec["filename"], rec.get("subfolder", ""), rec.get("type", "output"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(raw)
    print(f"[cli] wrote {args.out} ({len(raw)} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
