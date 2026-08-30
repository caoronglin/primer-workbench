"""
Primer3 Web - New modular backend package.

This replaces the monolithic primer3/web.py with a layered architecture.
The package __init__ re-exports create_app and main for backward compatibility.
"""
from .app import create_app


# Import main CLI entry point
def main():
    """CLI entry point - delegates to the new app."""
    import argparse
    import os
    import sys
    import webbrowser
    from pathlib import Path

    import uvicorn

    parser = argparse.ArgumentParser(description='Start Primer3 local Web UI')
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', default=8000, type=int)
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--reload', action='store_true')
    args = parser.parse_args()

    if 'PRIMER_DATA_DIR' not in os.environ:
        if getattr(sys, 'frozen', False):
            base = Path(sys.executable).parent
        else:
            base = Path.cwd()
        os.environ['PRIMER_DATA_DIR'] = str(base / 'primer-data')

    url = f'http://{args.host}:{args.port}'
    print(f'Primer3 Web Workbench 3.6.0: {url}')
    print(f'Data directory: {os.environ["PRIMER_DATA_DIR"]}')
    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    uvicorn.run(
        'primer3.web:create_app',
        host=args.host,
        port=args.port,
        reload=args.reload,
        factory=True,
    )


__all__ = ["create_app", "main"]
