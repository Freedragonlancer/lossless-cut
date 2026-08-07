#!/usr/bin/env python3
"""LosslessCut MCP server — expose the quick export feature to AI CLIs
(Claude Code, Hermes, Cursor, ...) over the Model Context Protocol (stdio).

Tools:
  quick_export(input_path, output_dir?, preset?, fps?, crf?)
    preset: copy | h264 | h264-24fps | h264-720p-24fps (default copy)

Execution modes (in order of preference):
  1. LOSSLESSCUT_API_URL set  -> calls the running LosslessCut HTTP API
     (POST {url}/api/export). Start LosslessCut with: LosslessCut --httpApi 8080
  2. otherwise                -> spawns the LosslessCut executable directly
     (--auto-export --preset ...). Binary resolution: LOSSLESSCUT_EXE env var,
     script-adjacent paths, /Applications, then PATH.

Usage:
  python3 mcp/losslesscut_mcp.py
  # register in Claude Code:
  claude mcp add losslesscut -- python3 /path/to/losslesscut_mcp.py
  # register in Hermes:
  hermes mcp add losslesscut -- python3 /path/to/losslesscut_mcp.py
"""

import json
import os
import shutil
import subprocess
import sys

PRESET_SUFFIX = {
    "copy": None,
    "h264": "h264",
    "h264-24fps": "24fps",
    "h264-720p-24fps": "720p-24fps",
}

SERVER_INFO = {
    "protocolVersion": "2025-03-26",
    "capabilities": {"tools": {}},
    "serverInfo": {"name": "losslesscut", "version": "1.0.0"},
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
                    "description": "Output directory. Defaults to the input file's folder.",
                },
                "preset": {
                    "type": "string",
                    "enum": ["copy", "h264", "h264-24fps", "h264-720p-24fps"],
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


def find_losslesscut():
    candidates = []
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
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return shutil.which("LosslessCut") or shutil.which("losslesscut")


def guess_output(input_path, output_dir, preset):
    d = output_dir or os.path.dirname(input_path)
    base = os.path.splitext(os.path.basename(input_path))[0]
    if preset == "copy" or not preset:
        return os.path.join(d, base + "-export" + os.path.splitext(input_path)[1])
    return os.path.join(d, base + "-" + PRESET_SUFFIX[preset] + ".mp4")


def latest_file(d):
    try:
        files = [os.path.join(d, f) for f in os.listdir(d)
                 if os.path.isfile(os.path.join(d, f))]
        if not files:
            return None
        return max(files, key=os.path.getmtime)
    except OSError:
        return None


def quick_export(input_path, output_dir=None, preset=None, fps=None, crf=None):
    if not input_path or not os.path.isfile(input_path):
        return {"ok": False, "error": f"input file not found: {input_path}"}
    preset = preset or "copy"
    if preset not in PRESET_SUFFIX:
        return {"ok": False, "error": f"Unknown preset '{preset}'. Available: {', '.join(PRESET_SUFFIX)}"}

    api_url = os.environ.get("LOSSLESSCUT_API_URL")
    if api_url:
        import urllib.error
        import urllib.request
        body = json.dumps({
            "inputPath": input_path,
            "outputDir": output_dir,
            "preset": preset,
            "fps": fps,
            "crf": crf,
        }).encode("utf-8")
        req = urllib.request.Request(
            api_url.rstrip("/") + "/api/export",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=3600) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return {"ok": False, "error": e.read().decode("utf-8", "replace")[:1000]}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"HTTP API call failed: {e}"}

    exe = find_losslesscut()
    if not exe:
        return {"ok": False, "error": (
            "LosslessCut executable not found. Set LOSSLESSCUT_EXE, put the binary "
            "next to this script, or install LosslessCut."
        )}

    out_dir = output_dir or os.path.dirname(input_path)
    before = latest_file(out_dir)
    cmd = [exe, "--auto-export", "--disable-networking", "--preset", preset]
    if output_dir:
        cmd += ["--export-dir", output_dir]
    if fps is not None:
        cmd += ["--fps", str(fps)]
    if crf is not None:
        cmd += ["--crf", str(crf)]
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

    # CLI copy mode goes through the GUI pipeline with a timestamped name, so
    # detect the newest file in the output dir instead of guessing.
    after = latest_file(out_dir)
    if preset != "copy" or not after or after == before:
        return {"ok": True, "outputPath": guess_output(input_path, output_dir, preset)}
    return {"ok": True, "outputPath": after}


def respond(msg_id, result):
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": msg_id, "result": result}, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        method = msg.get("method")
        msg_id = msg.get("id")

        if method == "initialize":
            respond(msg_id, SERVER_INFO)
        elif method == "notifications/initialized":
            continue
        elif method == "ping":
            respond(msg_id, {})
        elif method == "tools/list":
            respond(msg_id, {"tools": TOOLS})
        elif method == "tools/call":
            params = msg.get("params", {})
            name = params.get("name")
            args = params.get("arguments", {}) or {}
            if name == "quick_export":
                result = quick_export(**args)
                respond(msg_id, {
                    "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
                    "isError": not result.get("ok", False),
                })
            else:
                respond(msg_id, {
                    "content": [{"type": "text", "text": f"unknown tool: {name}"}],
                    "isError": True,
                })
        elif msg_id is not None:
            respond(msg_id, {"error": {"code": -32601, "message": "method not found"}})


if __name__ == "__main__":
    main()
