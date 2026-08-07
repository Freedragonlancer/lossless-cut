#!/usr/bin/env python3
"""LosslessCut MCP server — expose quick export to AI CLIs over MCP (stdio).

Tools:
  quick_export(input_path, output_dir?, preset?, fps?, crf?)
    preset: copy | h264 | h264-24fps | h264-720p-24fps (default copy)

Execution modes (in order of preference):
  1. LOSSLESSCUT_API_URL set  -> POST {url}/api/export on a running instance
     (start with: LosslessCut --httpApi 8080)
  2. otherwise                -> spawn LosslessCut --auto-export ...
     Binary: LOSSLESSCUT_EXE, script-adjacent paths, /Applications, PATH.

Supports both MCP Content-Length framing and newline-delimited JSON-RPC
(for simple tests / some hosts).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

PRESETS = {
    "copy": "export",
    "h264": "h264",
    "h264-24fps": "24fps",
    "h264-720p-24fps": "720p-24fps",
}

SERVER_INFO = {
    "protocolVersion": "2024-11-05",
    "capabilities": {"tools": {}},
    "serverInfo": {"name": "losslesscut", "version": "1.1.0"},
}

TOOLS = [
    {
        "name": "quick_export",
        "description": (
            "Export a video/audio file quickly: lossless stream copy (preset 'copy') "
            "or re-encode to H.264 with optional fps/scale (e.g. 'h264-24fps' for AI "
            "video reference). Runs synchronously; returns the output file path."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {
                    "type": "string",
                    "description": "Absolute path of the input video/audio file.",
                },
                "output_dir": {
                    "type": "string",
                    "description": "Output directory. Defaults to the input file's folder. Created if missing.",
                },
                "preset": {
                    "type": "string",
                    "enum": list(PRESETS.keys()),
                    "description": (
                        "copy: lossless (default). h264: re-encode, keep fps. "
                        "h264-24fps: re-encode + 24fps (AI reference). h264-720p-24fps: +720p."
                    ),
                },
                "fps": {
                    "type": "number",
                    "description": "Override output fps (encode presets only).",
                },
                "crf": {
                    "type": "number",
                    "description": "Override x264 quality, lower = better (encode presets only, default 18).",
                },
            },
            "required": ["input_path"],
        },
    },
]


def eprint(*args):
    print(*args, file=sys.stderr, flush=True)


def find_losslesscut() -> str | None:
    candidates: list[str] = []
    env = os.environ.get("LOSSLESSCUT_EXE")
    if env:
        candidates.append(env)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    candidates += [
        os.path.join(script_dir, "LosslessCut.exe"),
        os.path.join(script_dir, "LosslessCut"),
        os.path.join(script_dir, "..", "dist", "win", "win-unpacked", "LosslessCut.exe"),
        os.path.join(script_dir, "..", "dist", "win-unpacked", "LosslessCut.exe"),
        os.path.join(script_dir, "..", "dist", "mac", "mac-arm64", "LosslessCut.app", "Contents", "MacOS", "LosslessCut"),
        os.path.join(script_dir, "..", "dist", "mac-arm64", "LosslessCut.app", "Contents", "MacOS", "LosslessCut"),
        "/Applications/LosslessCut.app/Contents/MacOS/LosslessCut",
        os.path.expanduser("~/Applications/LosslessCut.app/Contents/MacOS/LosslessCut"),
    ]
    for c in candidates:
        if not c:
            continue
        path = os.path.abspath(c)
        if not os.path.isfile(path):
            continue
        # On Windows, X_OK is unreliable for .exe; isfile is enough.
        if os.name != "nt" and not os.access(path, os.X_OK):
            continue
        return path
    return shutil.which("LosslessCut") or shutil.which("losslesscut")


def expected_output(input_path: str, output_dir: str | None, preset: str) -> str:
    d = output_dir or os.path.dirname(os.path.abspath(input_path))
    base, ext = os.path.splitext(os.path.basename(input_path))
    suffix = PRESETS[preset]
    if preset == "copy":
        return os.path.join(d, f"{base}-{suffix}{ext or '.mp4'}")
    return os.path.join(d, f"{base}-{suffix}.mp4")


def as_number(value) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) if value == value else None  # NaN check
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def quick_export(
    input_path: str | None = None,
    output_dir: str | None = None,
    preset: str | None = None,
    fps=None,
    crf=None,
    **_ignored,
):
    if not input_path or not isinstance(input_path, str):
        return {"ok": False, "error": "input_path (string) is required"}
    input_path = os.path.abspath(input_path)
    if not os.path.isfile(input_path):
        return {"ok": False, "error": f"input file not found: {input_path}"}

    preset = preset or "copy"
    if preset not in PRESETS:
        return {"ok": False, "error": f"Unknown preset '{preset}'. Available: {', '.join(PRESETS)}"}

    fps_n = as_number(fps)
    crf_n = as_number(crf)
    if fps is not None and fps != "" and fps_n is None:
        return {"ok": False, "error": "fps must be a number"}
    if crf is not None and crf != "" and crf_n is None:
        return {"ok": False, "error": "crf must be a number"}
    if preset == "copy" and (fps_n is not None or crf_n is not None):
        return {"ok": False, "error": "fps/crf require an encode preset (e.g. h264-24fps), not copy"}

    out_dir = os.path.abspath(output_dir) if output_dir else os.path.dirname(input_path)
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as e:
        return {"ok": False, "error": f"cannot create output_dir: {e}"}

    api_url = os.environ.get("LOSSLESSCUT_API_URL")
    if api_url:
        body: dict = {
            "inputPath": input_path,
            "outputDir": out_dir,
            "preset": preset,
        }
        if fps_n is not None:
            body["fps"] = fps_n
        if crf_n is not None:
            body["crf"] = crf_n
        req = urllib.request.Request(
            api_url.rstrip("/") + "/api/export",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=3600) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")[:1000]
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass
            return {"ok": False, "error": raw or str(e)}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"HTTP API call failed: {e}"}

    exe = find_losslesscut()
    if not exe:
        return {
            "ok": False,
            "error": (
                "LosslessCut executable not found. Set LOSSLESSCUT_EXE, put the binary "
                "next to this script, or install LosslessCut."
            ),
        }

    cmd = [exe, "--auto-export", "--disable-networking", "--preset", preset, "--export-dir", out_dir]
    if fps_n is not None:
        cmd += ["--fps", str(fps_n)]
    if crf_n is not None:
        cmd += ["--crf", str(crf_n)]
    cmd.append(input_path)

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "export timed out after 1 hour"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"failed to launch LosslessCut: {e}"}

    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "")[-1000:]
        return {"ok": False, "error": f"export failed (exit {proc.returncode}): {tail}"}

    out_path = expected_output(input_path, out_dir, preset)
    if not os.path.isfile(out_path):
        return {
            "ok": False,
            "error": f"export exited 0 but output missing: {out_path}",
        }
    return {"ok": True, "outputPath": out_path}


# ── MCP stdio transport ──────────────────────────────────────────────────────

_use_content_length = False


def write_message(payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if _use_content_length:
        sys.stdout.buffer.write(f"Content-Length: {len(data)}\r\n\r\n".encode("ascii"))
        sys.stdout.buffer.write(data)
    else:
        # newline-delimited JSON-RPC (Hermes / simple hosts)
        sys.stdout.buffer.write(data + b"\n")
    sys.stdout.buffer.flush()


def read_message():
    """Read one JSON-RPC message (Content-Length or newline-delimited)."""
    global _use_content_length
    line = sys.stdin.buffer.readline()
    if not line:
        return None
    stripped = line.strip()
    if stripped.startswith(b"{"):
        _use_content_length = False
        return json.loads(stripped.decode("utf-8"))

    # Content-Length framing
    _use_content_length = True
    headers = line
    while True:
        more = sys.stdin.buffer.readline()
        if not more:
            return None
        headers += more
        if more in (b"\r\n", b"\n"):
            break
        if len(headers) > 65536:
            raise ValueError("headers too large")

    length = None
    for h in headers.decode("ascii", "replace").split("\r\n"):
        if h.lower().startswith("content-length:"):
            length = int(h.split(":", 1)[1].strip())
    if length is None:
        raise ValueError("missing Content-Length")
    body = sys.stdin.buffer.read(length)
    return json.loads(body.decode("utf-8"))


def handle(msg: dict) -> dict | None:
    method = msg.get("method")
    msg_id = msg.get("id")

    if method == "initialize":
        return {"jsonrpc": "2.0", "id": msg_id, "result": SERVER_INFO}
    if method == "notifications/initialized" or method == "notifications/cancelled":
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            args = {}
        if name == "quick_export":
            # Accept camelCase aliases from some clients
            normalized = {
                "input_path": args.get("input_path") or args.get("inputPath"),
                "output_dir": args.get("output_dir") or args.get("outputDir"),
                "preset": args.get("preset"),
                "fps": args.get("fps"),
                "crf": args.get("crf"),
            }
            result = quick_export(**normalized)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
                    "isError": not result.get("ok", False),
                    "structuredContent": result,
                },
            }
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [{"type": "text", "text": f"unknown tool: {name}"}],
                "isError": True,
            },
        }
    if msg_id is not None:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"method not found: {method}"},
        }
    return None


def main() -> None:
    while True:
        try:
            msg = read_message()
        except Exception as e:  # noqa: BLE001
            eprint(f"mcp read error: {e}")
            break
        if msg is None:
            break
        if not isinstance(msg, dict):
            continue
        try:
            resp = handle(msg)
            if resp is not None:
                write_message(resp)
        except Exception as e:  # noqa: BLE001
            eprint(f"mcp handle error: {e}")
            if msg.get("id") is not None:
                write_message({
                    "jsonrpc": "2.0",
                    "id": msg.get("id"),
                    "error": {"code": -32000, "message": str(e)},
                })


if __name__ == "__main__":
    main()
