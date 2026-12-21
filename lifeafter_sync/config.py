from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from .paths import config_path


_GEOMETRY_RE = re.compile(r"^\d{2,5}x\d{2,5}([+-]\d{1,5}[+-]\d{1,5})?$")


@dataclass
class AppConfig:
    mode: str = "background"
    rate: str = "balanced"
    sync_keyboard: bool = True
    sync_mouse: bool = True
    sync_wheel: bool = True
    geometry: str = ""

    def normalized(self) -> "AppConfig":
        """把损坏/旧版配置宽松地收敛到合法值，绝不让坏配置阻止启动。"""
        mode = self.mode if self.mode in ("background", "foreground") else "background"
        rate = self.rate if self.rate in ("conservative", "balanced", "smooth") else "balanced"
        geometry = self.geometry if isinstance(self.geometry, str) and _GEOMETRY_RE.match(self.geometry) else ""
        return AppConfig(
            mode=mode,
            rate=rate,
            sync_keyboard=bool(self.sync_keyboard),
            sync_mouse=bool(self.sync_mouse),
            sync_wheel=bool(self.sync_wheel),
            geometry=geometry,
        )

    @classmethod
    def load(cls, path: str | os.PathLike | None = None) -> "AppConfig":
        target = Path(path) if path is not None else config_path()
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return cls()
            config = cls(
                mode=raw.get("mode", "background"),
                rate=raw.get("rate", "balanced"),
                sync_keyboard=raw.get("sync_keyboard", True),
                sync_mouse=raw.get("sync_mouse", True),
                sync_wheel=raw.get("sync_wheel", True),
                geometry=raw.get("geometry", ""),
            )
            return config.normalized()
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self, path: str | os.PathLike | None = None) -> None:
        target = Path(path) if path is not None else config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(
            json.dumps(asdict(self.normalized()), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, target)

