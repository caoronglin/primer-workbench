"""Explicit isolated UI acceptance server; never imported by production startup."""
import argparse
import os
import threading


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--port", type=int, default=8768)
    args = parser.parse_args()
    os.environ["PRIMER_DATA_DIR"] = args.data_dir

    import uvicorn
    from fastapi import HTTPException

    from primer3.web import create_app
    from primer3.web.services.synthesis_service import SynthesisService
    from primer3.web.settings import get_settings

    normal_timeout = get_settings().synthesis_timeout_seconds
    app = create_app()
    entered = threading.Event()
    release = threading.Event()
    state = {"mode": "normal"}
    solve = SynthesisService._solve

    def controlled_solve(self, problem, request, *, resolve):
        if resolve and state["mode"] == "pause":
            entered.set()
            if not release.wait(120):
                raise RuntimeError("verification solver barrier timed out")
        return solve(self, problem, request, resolve=resolve)

    SynthesisService._solve = controlled_solve

    @app.post("/__verification/mode/{mode}")
    def mode(mode: str):
        if mode not in {"normal", "timeout", "pause", "release"}:
            raise HTTPException(400, "unknown verification mode")
        if mode == "release":
            release.set()
        else:
            if entered.is_set() and not release.is_set():
                raise HTTPException(409, "release paused solver first")
            entered.clear()
            release.clear()
            state["mode"] = mode
            os.environ["PRIMER_SYNTHESIS_TIMEOUT_SECONDS"] = str(0.000001 if mode == "timeout" else normal_timeout)
        return {"mode": state["mode"], "solver_entered": entered.is_set()}

    try:
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    finally:
        release.set()
        SynthesisService._solve = solve


if __name__ == "__main__":
    main()
