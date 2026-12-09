"""路径配置。默认都在仓库的 data/ 目录下，可以用环境变量整体挪走。"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("UMAPS_DATA", BASE_DIR / "data"))
MASTER_DB = Path(os.environ.get("UMAPS_MASTER", DATA_DIR / "master.sqlite"))
ASSETS_DIR = Path(os.environ.get("UMAPS_ASSETS", DATA_DIR / "assets"))
SAVES_DB = Path(os.environ.get("UMAPS_SAVES", DATA_DIR / "saves.sqlite"))
WEB_DIR = BASE_DIR / "web"
