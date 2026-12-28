"""AMEA Motion Studio — Interactive Browser-Based SakugaScript (.skg) Animator.

Zero external dependencies (pure Python stdlib + NumPy).
Usage:
    python tools/motion_studio.py
    python tools/motion_studio.py --port 8765 --no-open
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.motion_lang.sakuga_script import compile_sakuga, generate_blender_script, get_presets

HTML_PATH = ROOT / "engine" / "studio_app" / "index.html"
OUT_DIR = ROOT / "assets" / "samples" / "_out_studio"


def _find_blender() -> str | None:
    found = shutil.which("blender")
    if found:
        return found
    for root in (Path(r"C:\Program Files\Blender Foundation"),):
        if root.is_dir():
            matches = sorted(root.glob("**/blender.exe"), reverse=True)
            if matches:
                return str(matches[0])
    return None


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:  # keep console clean
        pass

    def _send_json(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            raw = HTML_PATH.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if self.path == "/api/presets":
            self._send_json(HTTPStatus.OK, {"ok": True, "presets": get_presets(), "blender_found": bool(_find_blender())})
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        ln = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(ln).decode("utf-8") if ln > 0 else "{}"
        try:
            data = json.loads(body)
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"Invalid JSON: {exc}"})
            return

        source = str(data.get("source", ""))
        if self.path == "/api/compile":
            try:
                res = compile_sakuga(source)
                self._send_json(HTTPStatus.OK, res)
            except Exception as exc:
                self._send_json(HTTPStatus.OK, {"ok": False, "error": str(exc)})
            return

        if self.path == "/api/export":
            run_blender = bool(data.get("run_blender", False))
            try:
                OUT_DIR.mkdir(parents=True, exist_ok=True)
                skg_path = OUT_DIR / "scene.skg"
                py_path = OUT_DIR / "build_from_skg.py"
                blend_path = OUT_DIR / "sakuga_scene.blend"
                skg_path.write_text(source, encoding="utf-8")
                py_code = generate_blender_script(source, blend_path)
                py_path.write_text(py_code, encoding="utf-8")
                msg = f"Saved {skg_path.name} and {py_path.name}"
                ran = False
                if run_blender:
                    bexe = _find_blender()
                    if bexe:
                        subprocess.run([bexe, "-b", "--factory-startup", "--python-exit-code", "1", "-P", str(py_path)], check=True)
                        msg = f"Built {blend_path}"
                        ran = True
                    else:
                        msg += " (Blender not found on system; run build_from_skg.py manually)"
                self._send_json(HTTPStatus.OK, {"ok": True, "message": msg, "skg": str(skg_path), "py": str(py_path), "blend": str(blend_path) if ran else None})
            except Exception as exc:
                self._send_json(HTTPStatus.OK, {"ok": False, "error": str(exc)})
            return

        self.send_error(HTTPStatus.NOT_FOUND)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-open", action="store_true")
    args = ap.parse_args()

    url = f"http://{args.host}:{args.port}"
    srv = ThreadingHTTPServer((args.host, args.port), StudioHandler)
    print(f"[AMEA Motion Studio] Running at {url}  (Ctrl+C to stop)")
    if not args.no_open:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[AMEA Motion Studio] Stopped.")


if __name__ == "__main__":
    main()
