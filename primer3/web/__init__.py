"""
D509引物设计平台 - New modular backend package.

This replaces the monolithic primer3/web.py with a layered architecture.
The package __init__ re-exports create_app and main for backward compatibility.
"""
from .app import create_app


def _dotenv_data_dir() -> str | None:
    """Read ``PRIMER_DATA_DIR`` out of the ``.env`` file Settings will read.

    Settings ranks ``os.environ`` above its dotenv source, so anything injected
    into the environment here outranks the file.  Returning the file's value
    first is what keeps the documented precedence (explicit flag > environment
    / ``.env`` > Settings default) true when the two disagree.
    """
    from pathlib import Path

    from dotenv import dotenv_values

    env_file = Path.cwd() / ".env"
    if not env_file.is_file():
        return None
    try:
        value = dotenv_values(env_file).get("PRIMER_DATA_DIR")
    except (OSError, UnicodeDecodeError):
        return None
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value or None


def _resolve_data_dir() -> None:
    """Preserve the CLI default-data-dir rule used before the settings layer."""
    import os
    import sys
    from pathlib import Path

    if "PRIMER_DATA_DIR" in os.environ:
        return
    # The dotenv file has not been loaded into the environment yet, so ask it
    # directly.  Injecting a CWD-derived path without this check silently
    # overrode `PRIMER_DATA_DIR` from `.env` and created a second, empty data
    # tree in the working directory.
    configured = _dotenv_data_dir()
    if configured is not None:
        os.environ["PRIMER_DATA_DIR"] = configured
        return
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).parent
    else:
        base = Path.cwd()
    os.environ["PRIMER_DATA_DIR"] = str(base / "primer-data")


def build_arg_parser(settings):
    """Build the CLI parser with Settings as the source of defaults."""
    import argparse

    parser = argparse.ArgumentParser(prog="primer", description="Start Primer3 local Web UI")
    # Local-first, single-user application: bind to loopback by default so the
    # workbench is not exposed on every interface. Pass --host 0.0.0.0 (and put
    # it behind an authenticated TLS reverse proxy) deliberately.
    parser.add_argument("--host", default=settings.web_host)
    # PRIMER_WEB_PORT supplies the default port; an explicit --port still wins.
    parser.add_argument("--port", default=settings.web_port, type=int)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--reload", action="store_true")
    return parser


def parse_cli_args(argv, settings):
    """Parse CLI args with precedence: explicit flag > environment > default."""
    return build_arg_parser(settings).parse_args(argv)


def should_open_browser(args, settings) -> bool:
    """Honor PRIMER_OPEN_BROWSER unless the explicit --no-browser flag is set."""
    return bool(settings.open_browser) and not args.no_browser


def main(argv=None):
    """CLI entry point - delegates to the new app."""
    import os
    import webbrowser

    import uvicorn

    from ._version import app_version
    from .settings import Settings

    _resolve_data_dir()
    settings = Settings()
    args = parse_cli_args(argv, settings)

    url = f"http://{args.host}:{args.port}"
    print(f"D509引物设计平台 {app_version()}: {url}")
    print(f"Data directory: {os.environ['PRIMER_DATA_DIR']}")
    if should_open_browser(args, settings):
        try:
            webbrowser.open(url)
        except Exception:
            pass
    uvicorn.run(
        "primer3.web:create_app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        factory=True,
    )


__all__ = ["create_app", "main"]
