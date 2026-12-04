#!/usr/bin/env python3
"""AG:NG Play - Catch the Sky: local web app (stdlib only). http://127.0.0.1:48357"""
import json, mimetypes, os, re, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
import pipeline  # noqa
import publish   # noqa

OUT_ROOT = Path(os.environ.get("CTS_OUT_ROOT") or pipeline.default_out_root())
PORT = int(os.environ.get("CTS_PORT", "48357"))
CUR = {"run": None, "thread": None}
DOORWAY = (APP / "doorway.txt").read_text().strip() if (APP / "doorway.txt").exists() else ""
SAFE = re.compile(r"^[\w.-]+$")


def current():
    if CUR["run"] is None:
        runs = sorted((p for p in OUT_ROOT.glob("*/state.json")), key=lambda p: p.stat().st_mtime)
        if runs:
            CUR["run"] = pipeline.Run(runs[-1].parent)
    return CUR["run"]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json", extra=None):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/":
            return self._send(200, (APP / "index.html").read_bytes(), "text/html; charset=utf-8")
        if p == "/api/authority":
            return self._send(200, (APP / "AUTHORITY.md").read_bytes(), "text/plain; charset=utf-8")
        if p == "/api/identity":
            return self._json({"app":"catch-the-sky","narration":"elevenlabs-creator-chrome"})
        if p == "/api/state":
            r = current()
            busy = bool(CUR["thread"] and CUR["thread"].is_alive())
            if r is None:
                return self._json({"run": None, "doorway": DOORWAY, "busy": busy,
                                   "steps": [{"key": k, "label": l, "status": "pending"} for k, l in pipeline.STEPS]})
            if r.state["steps"]["publish"]["status"] == "handed_off":
                try:
                    publish.sync_results(r)
                except Exception:
                    pass
            d = r.d
            st = dict(r.state, busy=busy, doorway=DOORWAY,
                      steps=[dict(r.state["steps"][k], key=k) for k, _ in pipeline.STEPS])
            for f, key in (("formatted.txt", "formatted"), ("source.txt", "source"), ("ART_CREDITS.md", "credits")):
                st[key] = (d / f).read_text() if (d / f).exists() else None
            for f in ("format_source.json", "APPROVAL_REQUEST.json", "APPROVAL.json", "art_credits.json"):
                st[f.split(".")[0]] = json.loads((d / f).read_text()) if (d / f).exists() else None
            st["files"] = sorted(x.name for x in d.iterdir() if x.is_file())
            return self._json(st)
        m = re.match(r"^/runs/([\w.-]+)/([\w.-]+)$", p)
        if m and SAFE.match(m.group(1)) and SAFE.match(m.group(2)):
            f = OUT_ROOT / m.group(1) / m.group(2)
            if f.is_file():
                return self._file(f)
        self._send(404, "not found", "text/plain")

    def _file(self, f):
        size = f.stat().st_size; ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        rng = self.headers.get("Range")
        if rng and (m := re.match(r"bytes=(\d*)-(\d*)", rng)):
            a = int(m.group(1) or 0); b = int(m.group(2) or size - 1); b = min(b, size - 1)
            with open(f, "rb") as fh:
                fh.seek(a); data = fh.read(b - a + 1)
            self.send_response(206); self.send_header("Content-Type", ctype)
            self.send_header("Content-Range", f"bytes {a}-{b}/{size}"); self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data); return
        self._send(200, f.read_bytes(), ctype, {"Accept-Ranges": "bytes"})

    # sapp0-elevenlabs-host-hook-v1
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if CUR["thread"] and CUR["thread"].is_alive():
            return self._json({"error": "a step is already running"}, 409)
        if self.path == "/api/play":
            text = (body.get("text") or "").strip()
            if not text:
                return self._json({"error": "paste an aphorism first"}, 400)
            r = pipeline.new_run(text, OUT_ROOT, body.get("name") or None)
            CUR["run"] = r
            CUR["thread"] = threading.Thread(target=pipeline.run_chain, args=(r,), daemon=True)
            CUR["thread"].start()
            return self._json({"ok": True, "run": r.d.name})
        if self.path == "/api/approve":
            r = current()
            if r is None or r.state["steps"]["gate"]["status"] != "awaiting_approval":
                return self._json({"error": "nothing is waiting at the approval gate"}, 409)
            if body.get("confirm") != "APPROVE":
                return self._json({"error": "approval must come from the Approve button"}, 400)
            try:
                pipeline.approve(r, body.get("by") or "Edgar (Approve button)", body.get("text_sha"), body.get("video_sha"))
            except pipeline.StepFail as e:
                return self._json({"error": str(e)}, 409)
            CUR["thread"] = threading.Thread(target=pipeline.run_chain, args=(r,),
                                             kwargs={"upto": "publish", "start": "publish"}, daemon=True)
            CUR["thread"].start()
            return self._json({"ok": True})
        self._json({"error": "unknown"}, 404)


if __name__ == "__main__":
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    print(f"AG:NG Play - Catch the Sky on http://127.0.0.1:{PORT}  (runs in {OUT_ROOT})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
