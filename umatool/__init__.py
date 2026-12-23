"""Uma Parent Tool: find the parent pairs that pass on the most distinct white sparks."""

from __future__ import annotations

import os
from pathlib import Path

from flask import Flask

ROOT = Path(__file__).resolve().parent.parent


def create_app(data_dir: str | Path | None = None) -> Flask:
    from . import routes
    from .affinity import Affinity
    from .gamedata import GameData

    app = Flask(
        __name__,
        template_folder=str(ROOT / "templates"),
        static_folder=str(ROOT / "static"),
    )
    # UmaDump exports run to several MB; the compact roster posted back is smaller.
    app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("MAX_UPLOAD_MB", "30")) * 1024 * 1024
    app.config["JSON_SORT_KEYS"] = False
    data_dir = Path(data_dir or ROOT / "data")
    app.extensions["gamedata"] = GameData(data_dir)
    app.extensions["affinity"] = Affinity.load(data_dir)
    app.register_blueprint(routes.bp)
    return app
