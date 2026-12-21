from __future__ import annotations

from typing import Any

from lifeafter_sync.discovery import WindowInfo


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.t = float(start)

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> float:
        self.t += float(seconds)
        return self.t


def make_window(
    title: str,
    *,
    hwnd: int,
    pid: int = 1000,
    width: int = 960,
    height: int = 540,
    kind: str = "lifeafter_pc",
    surface_hwnd: int | None = None,
) -> WindowInfo:
    return WindowInfo(
        hwnd=hwnd,
        surface_hwnd=surface_hwnd if surface_hwnd is not None else hwnd,
        pid=pid,
        title=title,
        class_name="G66Win32Window",
        process_name="lifeafter.exe",
        kind=kind,
        source="测试",
        verified=True,
        verification="process",
        client_w=width,
        client_h=height,
        origin_x=0,
        origin_y=0,
        minimized=False,
    )


class FakeBackend:
    """记录每次投递，并可指定某个副窗在某些方法上失败。"""

    def __init__(
        self,
        companion_hwnds: list[int] | None = None,
        *,
        fail: dict[str, set[int]] | None = None,
    ) -> None:
        self.companion_hwnds = list(companion_hwnds or [])
        self.fail: dict[str, set[int]] = {
            key: set(value) for key, value in (fail or {}).items()
        }
        self.calls: list[dict[str, Any]] = []
        self.last_error = ""
        self.held_keys: dict[int, set[int]] = {h: set() for h in self.companion_hwnds}
        self.held_mouse: dict[int, set[str]] = {h: set() for h in self.companion_hwnds}

    def _call(self, method: str, target, **data: Any) -> bool:
        data = {key: value for key, value in data.items() if key != "target"}
        self.calls.append({"method": method, "hwnd": target.hwnd, **data})
        if target.hwnd in self.fail.get(method, set()):
            self.last_error = "fake failure"
            return False
        return True

    def calls_to(self, method: str, hwnd: int | None = None) -> list[dict[str, Any]]:
        return [
            c
            for c in self.calls
            if c["method"] == method and (hwnd is None or c["hwnd"] == hwnd)
        ]

    def bg_key(
        self,
        target,
        *,
        vk: int,
        scan: int,
        extended: bool,
        alt_down: bool,
        is_up: bool,
        repeat: bool = False,
        modifiers=(),
    ) -> bool:
        if not self._call(
            "bg_key",
            target,
            vk=vk,
            scan=scan,
            extended=extended,
            alt_down=alt_down,
            is_up=is_up,
            repeat=repeat,
            modifiers=tuple(modifiers),
        ):
            return False
        if is_up:
            self.held_keys.setdefault(target.hwnd, set()).discard(vk)
        else:
            self.held_keys.setdefault(target.hwnd, set()).add(vk)
        return True

    def bg_mouse_move(self, target, nx: float, ny: float, *, held, mods: int = 0) -> bool:
        return self._call(
            "bg_mouse_move", target, nx=nx, ny=ny, held=set(held), mods=mods
        )

    def bg_mouse_button(
        self,
        target,
        button: str,
        *,
        down: bool,
        nx: float,
        ny: float,
        held,
        mods: int = 0,
    ) -> bool:
        if not self._call(
            "bg_mouse_button",
            target,
            button=button,
            down=down,
            nx=nx,
            ny=ny,
            held=set(held),
            mods=mods,
        ):
            return False
        if down:
            self.held_mouse.setdefault(target.hwnd, set()).add(button)
        else:
            self.held_mouse.setdefault(target.hwnd, set()).discard(button)
        return True

    def bg_wheel(self, target, delta: int, *, horizontal: bool, nx: float, ny: float, mods: int = 0) -> bool:
        return self._call(
            "bg_wheel",
            target,
            delta=delta,
            horizontal=horizontal,
            nx=nx,
            ny=ny,
            mods=mods,
        )

    def fg_key(self, target, *, vk: int, scan: int, extended: bool, is_up: bool, main_hwnd: int) -> bool:
        if not self._call(
            "fg_key",
            target,
            vk=vk,
            scan=scan,
            extended=extended,
            is_up=is_up,
            main_hwnd=main_hwnd,
        ):
            return False
        if is_up:
            self.held_keys.setdefault(target.hwnd, set()).discard(vk)
        else:
            self.held_keys.setdefault(target.hwnd, set()).add(vk)
        return True

    def fg_tap(self, target, *, vk: int, scan: int, extended: bool, main_hwnd: int) -> bool:
        return self._call(
            "fg_tap",
            target,
            vk=vk,
            scan=scan,
            extended=extended,
            main_hwnd=main_hwnd,
        )

    def fg_release_key(self, target, *, vk: int, scan: int, extended: bool, restore_hwnd: int) -> bool:
        if not self._call(
            "fg_release_key",
            target,
            vk=vk,
            scan=scan,
            extended=extended,
            restore_hwnd=restore_hwnd,
        ):
            return False
        self.held_keys.setdefault(target.hwnd, set()).discard(vk)
        return True

    def fg_click(self, target, button: str, nx: float, ny: float, *, main_hwnd: int) -> bool:
        return self._call(
            "fg_click",
            target,
            button=button,
            nx=nx,
            ny=ny,
            main_hwnd=main_hwnd,
        )

    def fg_wheel(self, target, delta: int, *, horizontal: bool, nx: float, ny: float, main_hwnd: int) -> bool:
        return self._call(
            "fg_wheel",
            target,
            delta=delta,
            horizontal=horizontal,
            nx=nx,
            ny=ny,
            main_hwnd=main_hwnd,
        )

    def target_alive(self, target, *, need_visible: bool = False) -> bool:
        return True


class FakeEmitter:
    def __init__(self) -> None:
        self.items: list[tuple[str, str]] = []

    def __call__(self, level: str, text: str) -> None:
        self.items.append((level, text))
