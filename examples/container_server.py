"""Serve the synthetic local API and built dashboard from the same origin."""
from pathlib import Path
import os

from fastapi.staticfiles import StaticFiles

from examples.api_server import create_local_app


def create_container_app():
    static = Path(os.environ.get("VOICEGUARD_STATIC_DIR", str(Path(__file__).resolve().parents[1] / "frontend" / "dist")))
    if not (static / "index.html").is_file():
        raise RuntimeError("Built frontend missing; run npm ci and npm run build in frontend")
    app = create_local_app()
    # Register after the API routes: static content never shadows authentication.
    app.mount("/", StaticFiles(directory=static, html=True), name="dashboard")
    return app
