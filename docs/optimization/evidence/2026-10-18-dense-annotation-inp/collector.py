#!/usr/bin/env python3
"""Crash-proof evidence collector for the dense-annotation / INP verification.

This host's fork()/pthread_create() quota is intermittent: the Chrome renderer
can be killed mid-run, and the page under test cannot write to disk. Every step
is therefore POSTed here as a no-cors "simple request" and appended verbatim to
events.ndjson, so the evidence survives a renderer crash.

Read-only with respect to the application: the only files this writes are the
evidence artefacts inside this evidence directory.
"""
import json
import pathlib
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

EVIDENCE = pathlib.Path(__file__).resolve().parent
EVENTS = EVIDENCE / "events.ndjson"
RESULTS = EVIDENCE / "partials"
RESULTS.mkdir(parents=True, exist_ok=True)
LOCK = threading.Lock()
COUNTER = {"n": 0}


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "content-type")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", "replace")
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {"_unparsed": raw[:40000]}
        with LOCK:
            COUNTER["n"] += 1
            seq = COUNTER["n"]
            if isinstance(payload, dict):
                payload["_collectorSeq"] = seq
            with EVENTS.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
            # Named finals are also stored standalone so a killed renderer still
            # leaves a readable artefact on disk.
            kind = payload.get("kind") if isinstance(payload, dict) else None
            if isinstance(kind, str) and kind.startswith("final"):
                (RESULTS / (kind + ".json")).write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
                )
        self.send_response(204)
        self._cors()
        self.end_headers()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8899
    print(f"collecting into {EVIDENCE} on 127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
