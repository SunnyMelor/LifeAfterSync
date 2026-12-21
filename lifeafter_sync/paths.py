from __future__ import annotations

import os
import sys
from pathlib import Path


APP_DIR_NAME = "LifeAfterSync"


def app_data_dir() -> Path:
    """可写配置与日志目录：%LOCALAPPDATA%\\LifeAfterSync。"""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if base:
        return Path(base) / APP_DIR_NAME
    return Path.home() / f".{APP_DIR_NAME.lower()}"


def config_path() -> Path:
    return app_data_dir() / "settings.json"


def log_path() -> Path:
    return app_data_dir() / "logs" / "sync.log"


def resource_root() -> Path:
    """开发时是项目根目录；PyInstaller onefile 时是 _MEIPASS。"""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    return resource_root().joinpath(*parts)


def source_entry_path() -> Path:
    return resource_root() / "run.py"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))

