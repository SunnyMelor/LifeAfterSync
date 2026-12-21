from __future__ import annotations

import time as _time
from dataclasses import dataclass, field


@dataclass(frozen=True)
class InputEvent:
    """从主窗口捕获到的、已经归一化的单个输入事件。"""

    kind: str  # key_down / key_up / mouse_down / mouse_up / mouse_move / wheel
    nx: float = 0.0
    ny: float = 0.0
    vk: int = 0
    scan: int = 0
    extended: bool = False
    repeat: bool = False
    alt_down: bool = False
    button: str = ""
    delta: int = 0
    horizontal: bool = False
    mods: int = 0
    time: float = field(default_factory=_time.monotonic)

