from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from . import winapi
from .capture import InputCapture, ThreadedCapture
from .delivery import DesktopBackend, WindowTarget
from .discovery import WindowInfo
from .events import InputEvent
from .ratelimit import RateProfile, TokenBucket, get_rate_profile


@dataclass(frozen=True)
class EngineConfig:
    mode: str = "background"  # background / foreground
    rate_key: str = "balanced"
    sync_keyboard: bool = True
    sync_mouse: bool = True
    sync_wheel: bool = True

    def __post_init__(self) -> None:
        if self.mode not in ("background", "foreground"):
            raise ValueError("mode 必须是 background 或 foreground")
        if self.rate_key not in ("conservative", "balanced", "smooth"):
            raise ValueError("未知的频率档位")

    @property
    def rate(self) -> RateProfile:
        return get_rate_profile(self.rate_key)

    @property
    def mode_label(self) -> str:
        return "后台消息" if self.mode == "background" else "前台轮转（实验）"


@dataclass(frozen=True)
class HeldKey:
    scan: int
    extended: bool
    alt_down: bool
    # None 表示后台模式（持有期间一直向全部副窗发送）；集合表示前台模式下
    # 确实收到过 KEYDOWN 的副窗索引，收尾时只对这些副窗释放。
    targets: frozenset[int] | None


@dataclass
class PendingClick:
    button: str
    nx: float
    ny: float
    mods: int
    is_drag: bool = False


@dataclass
class PendingKeyTap:
    scan: int
    extended: bool
    alt_down: bool
    down_at: float
    cancelled: bool = False


@dataclass
class DragState:
    last_emit: float
    points: int
    last_nx: float
    last_ny: float


# 前台模式只重放短按；超过这个时长视为“按住”，不会投递（该模式不支持长按移动）。
FG_TAP_MAX_HOLD = 0.55
# 后台模式下的一个按键组合最多包含多少个不同按键；超过后新按键重新计一次动作。
MAX_CHORD_KEYS = 4
MODIFIER_VKS = frozenset(
    {
        winapi.VK_CONTROL,
        winapi.VK_LCONTROL,
        winapi.VK_RCONTROL,
        winapi.VK_SHIFT,
        winapi.VK_LSHIFT,
        winapi.VK_RSHIFT,
        winapi.VK_MENU,
        winapi.VK_LMENU,
        winapi.VK_RMENU,
    }
)


class SyncProcessor:
    """纯逻辑输入处理器：限频、配对、防卡键，不创建线程/窗口/钩子。

    这类把“Windows 系统调用”隔离在 backend 后面，单元测试可以精确控制时钟并
    注入 FakeBackend，从而验证限频、拖拽采样、前台点击门槛和释放逻辑。
    """

    def __init__(
        self,
        main: WindowInfo,
        companions: list[WindowInfo],
        config: EngineConfig,
        *,
        backend: Any | None = None,
        clock: Callable[[], float] = time.monotonic,
        emit: Callable[[str, str], None] | None = None,
    ) -> None:
        if not companions:
            raise ValueError("至少需要一个副窗口")
        self.main = main
        self.config = config
        self.rate = config.rate
        self.targets = [WindowTarget.from_window_info(w) for w in companions]
        self.backend = backend if backend is not None else DesktopBackend()
        self.clock = clock
        self.emit = emit if emit is not None else (lambda _level, _text: None)
        self._fg_mode = config.mode == "foreground"
        self._main_w = max(1, int(main.client_w))
        self._main_h = max(1, int(main.client_h))
        self.limiter = TokenBucket(
            self.rate.per_second,
            self.rate.burst,
            self.rate.min_interval,
            now=float(self.clock()),
        )

        self._keys: dict[int, HeldKey] = {}
        self._ignored_keys: set[int] = set()
        self._chord_count = 0
        self._chord_expires_at = 0.0
        self._held_mouse: set[str] = set()
        self._ignored_mouse: set[str] = set()
        self._fg_ignored_buttons: set[str] = set()
        self._pending_click: PendingClick | None = None
        self._fg_pending_keys: dict[int, PendingKeyTap] = {}
        self._drag: DragState | None = None
        self._fail_logged: set[int] = set()

        self._stats_lock = threading.Lock()
        self._accepted = 0
        self._throttled = 0
        self._unsupported_drags = 0
        self._unsupported_keys = 0
        self._target_sent = 0
        self._target_failed = 0
        self._last_action_at: float | None = None
        self._focus_grace_until = 0.0

    # ------------------------------------------------------------------ 统计/日志
    def _now(self) -> float:
        return float(self.clock())

    def snapshot(self) -> dict[str, Any]:
        with self._stats_lock:
            return {
                "accepted": self._accepted,
                "throttled": self._throttled,
                "unsupported_drags": self._unsupported_drags,
                "unsupported_keys": self._unsupported_keys,
                "target_sent": self._target_sent,
                "target_failed": self._target_failed,
                "last_action_at": self._last_action_at,
                "focus_grace_until": self._focus_grace_until,
            }

    def _record_accepted(self, now: float) -> None:
        with self._stats_lock:
            self._accepted += 1
            self._last_action_at = now

    def _record_throttled(self) -> None:
        with self._stats_lock:
            self._throttled += 1

    def _record_unsupported_drag(self) -> None:
        with self._stats_lock:
            self._unsupported_drags += 1

    def _record_unsupported_key(self) -> None:
        with self._stats_lock:
            self._unsupported_keys += 1

    def _record_results(self, results: list[tuple[int, bool]]) -> None:
        ok_count = sum(1 for _idx, ok in results if ok)
        fail_count = len(results) - ok_count
        with self._stats_lock:
            self._target_sent += ok_count
            self._target_failed += fail_count
        for idx, ok in results:
            if not ok:
                self._warn_target_once(idx)

    def _warn_target_once(self, idx: int) -> None:
        if idx in self._fail_logged:
            return
        self._fail_logged.add(idx)
        target = self.targets[idx]
        reason = getattr(self.backend, "last_error", "") or "Windows 未接受投递"
        self.emit(
            "warn",
            f"副窗口“{target.title or target.hwnd}”投递失败：{reason}。后续仍会尝试，不再重复刷屏。",
        )

    def _focus_grace(self, seconds: float) -> None:
        if not self._fg_mode:
            return
        with self._stats_lock:
            self._focus_grace_until = max(
                self._focus_grace_until, self._now() + seconds
            )

    def _reset_focus_grace(self, seconds: float) -> None:
        """一次前台投递结束后，把宽限缩短为短暂尾窗，避免延迟发现真正的失焦。"""
        if not self._fg_mode:
            return
        with self._stats_lock:
            self._focus_grace_until = self._now() + seconds

    def is_focus_grace_active(self) -> bool:
        with self._stats_lock:
            return self._now() < self._focus_grace_until

    # ------------------------------------------------------------------ 公共入口
    def handle_event(self, ev: InputEvent) -> None:
        if ev.kind == "key_down":
            self._on_key_down(ev, self._now())
        elif ev.kind == "key_up":
            self._on_key_up(ev, self._now())
        elif ev.kind == "mouse_down":
            self._on_mouse_down(ev, self._now())
        elif ev.kind == "mouse_move":
            self._on_mouse_move(ev, self._now())
        elif ev.kind == "mouse_up":
            self._on_mouse_up(ev, self._now())
        elif ev.kind == "wheel":
            self._on_wheel(ev, self._now())

    def notify_main_inactive(self) -> None:
        self.release_all(force_post=False)

    # ------------------------------------------------------------------ 键盘
    def _bg_chord_active(self, now: float) -> bool:
        """当前是否仍在同一按键组合内（有键按住，或处于组合续接窗口）。"""
        if self._keys:
            return True
        if now < self._chord_expires_at:
            return True
        self._chord_count = 0
        return False

    def _held_modifier_vks(self, *, exclude_vk: int | None = None) -> tuple[int, ...]:
        """当前仍按住的 Ctrl/Shift/Alt 键；用于后台带修饰键组合的状态辅助。"""
        return tuple(
            key
            for key in self._keys
            if key in MODIFIER_VKS and (exclude_vk is None or key != exclude_vk)
        )

    def _bg_key_up_all(
        self, vk: int, held: HeldKey, *, modifiers: tuple[int, ...] = ()
    ) -> None:
        results: list[tuple[int, bool]] = []
        for i, target in enumerate(self.targets):
            ok = bool(
                self.backend.bg_key(
                    target,
                    vk=vk,
                    scan=held.scan,
                    extended=held.extended,
                    alt_down=held.alt_down,
                    is_up=True,
                    modifiers=modifiers,
                )
            )
            results.append((i, ok))
        self._record_results(results)

    def _on_key_down(self, ev: InputEvent, now: float) -> None:
        if not self.config.sync_keyboard:
            return
        vk = int(ev.vk)
        if self._fg_mode:
            # 前台模式的新方案：不直接把 DOWN 送到副窗，而是等主窗内的 keyup
            # 到达后，把一次完整短按一次性重放到各副窗。这样切换焦点不会发生
            # 在按键按住期间，避免主窗漏掉按下/抬起，或在副窗留下卡住的键。
            if ev.repeat or vk in self._ignored_keys or vk in self._fg_pending_keys:
                return
            if self._fg_pending_keys:
                # 组合键 / 滚键：取消已有短按并忽略新键，宁可不发也不留下半截状态。
                for pending in self._fg_pending_keys.values():
                    pending.cancelled = True
                self._ignored_keys.add(vk)
                return
            if not self.limiter.try_acquire(now):
                self._record_throttled()
                self._ignored_keys.add(vk)
                return
            self._fg_pending_keys[vk] = PendingKeyTap(
                int(ev.scan), bool(ev.extended), bool(ev.alt_down), now
            )
            return

        if ev.repeat or vk in self._ignored_keys or vk in self._keys:
            # Windows 自动重复不再转发：按住由首次 DOWN 与最后 UP 维持。
            # 同时按下的第二个键等不会因限频被丢，而是加入当前按键组合。
            return

        chord_active = self._bg_chord_active(now)
        joins_chord = chord_active and self._chord_count < MAX_CHORD_KEYS
        if not joins_chord:
            # 只有“新的动作组”才需要令牌和最短间隔；同组中的同时按键/续接键
            # 立即放行，避免同时按两个键时第二个键被丢弃，也避免额外等待。
            if not self.limiter.try_acquire(now):
                self._record_throttled()
                self._ignored_keys.add(vk)
                return

        modifiers = self._held_modifier_vks(exclude_vk=vk)
        results = []
        for i, target in enumerate(self.targets):
            ok = bool(
                self.backend.bg_key(
                    target,
                    vk=vk,
                    scan=int(ev.scan),
                    extended=bool(ev.extended),
                    alt_down=bool(ev.alt_down),
                    is_up=False,
                    repeat=False,
                    modifiers=modifiers,
                )
            )
            results.append((i, ok))
        self._record_results(results)
        if any(ok for _i, ok in results):
            self._keys[vk] = HeldKey(
                int(ev.scan), bool(ev.extended), bool(ev.alt_down), None
            )
            if joins_chord:
                self._chord_count += 1
            else:
                self._chord_count = 1
                self._record_accepted(now)
            self._chord_expires_at = now + self.rate.chord_window
        else:
            self._ignored_keys.add(vk)

    def _on_key_up(self, ev: InputEvent, now: float) -> None:
        if not self.config.sync_keyboard:
            return
        vk = int(ev.vk)
        if self._fg_mode:
            if vk in self._ignored_keys:
                self._ignored_keys.discard(vk)
                return
            pending = self._fg_pending_keys.pop(vk, None)
            if pending is None:
                return
            if pending.cancelled or (now - pending.down_at) > FG_TAP_MAX_HOLD:
                self._record_unsupported_key()
                return
            self._focus_grace(1.5)
            results: list[tuple[int, bool]] = []
            for i, target in enumerate(self.targets):
                ok = bool(
                    self.backend.fg_tap(
                        target,
                        vk=vk,
                        scan=pending.scan,
                        extended=pending.extended,
                        main_hwnd=self.main.hwnd,
                    )
                )
                results.append((i, ok))
            self._reset_focus_grace(0.15)
            self._record_results(results)
            if any(ok for _i, ok in results):
                self._record_accepted(now)
            return

        if vk in self._ignored_keys:
            self._ignored_keys.discard(vk)
            return
        held = self._keys.pop(vk, None)
        if held is None:
            return

        modifiers = self._held_modifier_vks(exclude_vk=vk)
        self._bg_key_up_all(vk, held, modifiers=modifiers)
        if not self._keys:
            # 全部键已抬起后，在组合窗口内继续按下的键仍算同一组（例如 Ctrl 先
            # 松再快速按 C）；超过窗口后下一个键才需要新的动作令牌。
            self._chord_expires_at = now + self.rate.chord_window

    # ------------------------------------------------------------------ 鼠标
    def _on_mouse_down(self, ev: InputEvent, now: float) -> None:
        if not self.config.sync_mouse:
            return
        button = ev.button
        if not button:
            return

        if self._fg_mode:
            # 前台模式只做“干净的单击”，拖拽和长按/多键不会发送任何按下。
            if button not in ("left", "right", "middle"):
                return
            if self._pending_click is not None:
                self._pending_click.is_drag = True
                return
            if button in self._fg_ignored_buttons:
                return
            if not self.limiter.try_acquire(now):
                self._record_throttled()
                self._fg_ignored_buttons.add(button)
                return
            self._pending_click = PendingClick(
                button, float(ev.nx), float(ev.ny), int(ev.mods)
            )
            return

        if button in self._held_mouse or button in self._ignored_mouse:
            return
        if not self.limiter.try_acquire(now):
            self._record_throttled()
            self._ignored_mouse.add(button)
            return
        held_before = set(self._held_mouse)
        results: list[tuple[int, bool]] = []
        for i, target in enumerate(self.targets):
            ok = bool(
                self.backend.bg_mouse_move(
                    target, ev.nx, ev.ny, held=held_before, mods=int(ev.mods)
                )
            )
            if ok:
                ok = bool(
                    self.backend.bg_mouse_button(
                        target,
                        button,
                        down=True,
                        nx=ev.nx,
                        ny=ev.ny,
                        held=held_before | {button},
                        mods=int(ev.mods),
                    )
                )
            results.append((i, ok))
        self._record_results(results)
        if any(ok for _i, ok in results):
            self._held_mouse.add(button)
            if len(self._held_mouse) == 1:
                self._drag = DragState(
                    last_emit=now, points=0, last_nx=ev.nx, last_ny=ev.ny
                )
            self._record_accepted(now)
        else:
            self._ignored_mouse.add(button)

    def _on_mouse_move(self, ev: InputEvent, now: float) -> None:
        if self._fg_mode:
            pending = self._pending_click
            if pending is not None and not pending.is_drag:
                dx = (ev.nx - pending.nx) * self._main_w
                dy = (ev.ny - pending.ny) * self._main_h
                if dx * dx + dy * dy > 36.0:  # 超过 6 像素即视为拖拽
                    pending.is_drag = True
            return
        if not self.config.sync_mouse or not self._held_mouse:
            return
        drag = self._drag
        if drag is None:
            drag = DragState(last_emit=now, points=0, last_nx=ev.nx, last_ny=ev.ny)
            self._drag = drag
        drag.last_nx = ev.nx
        drag.last_ny = ev.ny
        if drag.points >= self.rate.max_drag_points:
            return
        if now - drag.last_emit + 1e-9 < self.rate.drag_interval:
            return
        # 只按采样间隔尝试一次；被限频后在这一轮拖拽里等下一个间隔，绝不把
        # 底层钩子的每个 WM_MOUSEMOVE 都转发出去。
        drag.last_emit = now
        if not self.limiter.try_acquire(now):
            self._record_throttled()
            return
        results: list[tuple[int, bool]] = []
        for i, target in enumerate(self.targets):
            ok = bool(
                self.backend.bg_mouse_move(
                    target,
                    ev.nx,
                    ev.ny,
                    held=set(self._held_mouse),
                    mods=int(ev.mods),
                )
            )
            results.append((i, ok))
        self._record_results(results)
        if any(ok for _i, ok in results):
            drag.points += 1
            self._record_accepted(now)

    def _on_mouse_up(self, ev: InputEvent, now: float) -> None:
        if self._fg_mode:
            pending = self._pending_click
            if pending is None or pending.button != ev.button:
                return
            self._pending_click = None
            if pending.is_drag:
                self._record_unsupported_drag()
                return
            self._focus_grace(1.5)
            results: list[tuple[int, bool]] = []
            for i, target in enumerate(self.targets):
                ok = bool(
                    self.backend.fg_click(
                        target,
                        pending.button,
                        pending.nx,
                        pending.ny,
                        main_hwnd=self.main.hwnd,
                    )
                )
                results.append((i, ok))
            self._reset_focus_grace(0.15)
            self._record_results(results)
            if any(ok for _i, ok in results):
                self._record_accepted(now)
            return

        if not self.config.sync_mouse:
            return
        button = ev.button
        if button in self._ignored_mouse:
            self._ignored_mouse.discard(button)
            return
        if button not in self._held_mouse:
            return
        held_before = set(self._held_mouse)
        self._held_mouse.discard(button)
        held_after = set(self._held_mouse)
        results = []
        for i, target in enumerate(self.targets):
            ok = bool(
                self.backend.bg_mouse_move(
                    target, ev.nx, ev.ny, held=held_before, mods=int(ev.mods)
                )
            )
            if ok:
                ok = bool(
                    self.backend.bg_mouse_button(
                        target,
                        button,
                        down=False,
                        nx=ev.nx,
                        ny=ev.ny,
                        held=held_after,
                        mods=int(ev.mods),
                    )
                )
            results.append((i, ok))
        self._record_results(results)
        if not self._held_mouse:
            self._drag = None

    def _on_wheel(self, ev: InputEvent, now: float) -> None:
        if not self.config.sync_wheel:
            return
        if not self.limiter.try_acquire(now):
            self._record_throttled()
            return
        results: list[tuple[int, bool]] = []
        if self._fg_mode:
            self._focus_grace(1.5)
            for i, target in enumerate(self.targets):
                ok = bool(
                    self.backend.fg_wheel(
                        target,
                        int(ev.delta),
                        horizontal=bool(ev.horizontal),
                        nx=ev.nx,
                        ny=ev.ny,
                        main_hwnd=self.main.hwnd,
                    )
                )
                results.append((i, ok))
            self._reset_focus_grace(0.15)
        else:
            for i, target in enumerate(self.targets):
                ok = bool(
                    self.backend.bg_wheel(
                        target,
                        int(ev.delta),
                        horizontal=bool(ev.horizontal),
                        nx=ev.nx,
                        ny=ev.ny,
                        mods=int(ev.mods),
                    )
                )
                results.append((i, ok))
        self._record_results(results)
        if any(ok for _i, ok in results):
            self._record_accepted(now)

    # ------------------------------------------------------------------ 收尾
    def release_all(self, *, force_post: bool = False) -> None:
        """释放所有已投递的按键/鼠标并按模式清空状态，绝不留下“按下”。"""
        # ---- 键盘
        if self._keys:
            restore_hwnd = 0
            if self._fg_mode and not force_post:
                restore_hwnd = winapi.get_foreground_window() or self.main.hwnd
            for vk, held in list(self._keys.items()):
                if held.targets is None or force_post or not self._fg_mode:
                    modifiers = self._held_modifier_vks(exclude_vk=vk)
                    self._bg_key_up_all(vk, held, modifiers=modifiers)
                    continue
                results: list[tuple[int, bool]] = []
                for idx in sorted(held.targets):
                    target = self.targets[idx]
                    ok = False
                    try:
                        release_fn = getattr(self.backend, "fg_release_key", None)
                        if release_fn is not None:
                            ok = bool(
                                release_fn(
                                    target,
                                    vk=vk,
                                    scan=held.scan,
                                    extended=held.extended,
                                    restore_hwnd=restore_hwnd,
                                )
                            )
                    except Exception as exc:
                        self.emit("warn", f"释放前台按键时出现异常：{exc}")
                        ok = False
                    if not ok:
                        ok = bool(
                            self.backend.bg_key(
                                target,
                                vk=vk,
                                scan=held.scan,
                                extended=held.extended,
                                alt_down=held.alt_down,
                                is_up=True,
                            )
                        )
                    results.append((idx, ok))
                self._record_results(results)

        # ---- 鼠标（只有后台模式会留下按下的按钮；前台模式在抬起时才发送点击）
        if self._held_mouse:
            drag = self._drag
            nx = drag.last_nx if drag is not None else 0.5
            ny = drag.last_ny if drag is not None else 0.5
            for button in list(self._held_mouse):
                held_before = set(self._held_mouse)
                self._held_mouse.discard(button)
                held_after = set(self._held_mouse)
                results = []
                for i, target in enumerate(self.targets):
                    try:
                        ok = bool(
                            self.backend.bg_mouse_move(
                                target, nx, ny, held=held_before, mods=0
                            )
                        )
                        if ok:
                            ok = bool(
                                self.backend.bg_mouse_button(
                                    target,
                                    button,
                                    down=False,
                                    nx=nx,
                                    ny=ny,
                                    held=held_after,
                                    mods=0,
                                )
                            )
                    except Exception:
                        ok = False
                    results.append((i, ok))
                self._record_results(results)

        self._keys.clear()
        self._ignored_keys.clear()
        self._chord_count = 0
        self._chord_expires_at = 0.0
        self._held_mouse.clear()
        self._ignored_mouse.clear()
        self._fg_ignored_buttons.clear()
        self._pending_click = None
        self._fg_pending_keys.clear()
        self._drag = None


class SyncEngine:
    """SyncProcessor 的运行外壳：钩子、队列线程、启停和消息。

    start/stop 必须从安装低级钩子的线程调用（本程序是 Tk 主线程），因为低级
    Windows 钩子由安装它的线程的消息队列驱动。测试中可用 allow_injected=True
    配合 mock 窗口做 SendInput 端到端测试；生产路径默认忽略一切注入事件。
    """

    def __init__(
        self,
        main: WindowInfo,
        companions: list[WindowInfo],
        config: EngineConfig,
        *,
        allow_injected: bool = False,
        clock: Callable[[], float] = time.monotonic,
        backend: Any | None = None,
        capture_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.main = main
        self.companions = list(companions)
        self.config = config
        self.rate = config.rate
        self.allow_injected = bool(allow_injected)
        self._clock = clock
        self._backend = backend
        self._capture_factory = capture_factory if capture_factory is not None else InputCapture

        self._queue: queue.Queue[Any] = queue.Queue()
        self._messages: queue.Queue[tuple[str, str]] = queue.Queue()
        self._stop_requested = threading.Event()
        self._inactive_event = threading.Event()
        self._worker_done = threading.Event()
        self._worker_done.set()
        self._life_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._capture: InputCapture | None = None
        self._started = False
        self._processor: SyncProcessor | None = None
        self._worker_error = ""
        self._stop_force_post = False

    # ------------------------------------------------------------------ 属性
    @property
    def running(self) -> bool:
        return bool(self._started and not self._worker_done.is_set())

    @property
    def worker_error(self) -> str:
        return self._worker_error

    # ------------------------------------------------------------------ 运行外壳
    def _emit(self, level: str, text: str) -> None:
        self._messages.put((level, text))

    def drain_messages(self) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = []
        while True:
            try:
                items.append(self._messages.get_nowait())
            except queue.Empty:
                break
        return items

    def _on_capture_event(self, ev: InputEvent) -> None:
        if self._stop_requested.is_set() or self._worker_done.is_set():
            return
        self._queue.put(ev)

    def start(self) -> None:
        with self._life_lock:
            if self._started:
                return
            self._stop_requested.clear()
            self._inactive_event.clear()
            self._worker_done.clear()
            self._worker_error = ""
            self._processor = SyncProcessor(
                self.main,
                self.companions,
                self.config,
                backend=self._backend,
                clock=self._clock,
                emit=self._emit,
            )
            capture = self._capture_factory(
                self.main,
                self._on_capture_event,
                allow_injected=self.allow_injected,
                suppress_injected=lambda: bool(
                    self._processor and self._processor.is_focus_grace_active()
                ),
                on_error=lambda message: self._emit("warn", f"输入监听错误：{message}"),
            )
            # 真实的低级键鼠钩子会持续接收全系统的输入事件，绝不能让它占用 Tk
            # 界面线程的消息泵（否则切回窗口时 WM_PAINT 被饿死，会露出黑底）。
            # 生产路径统一在线程化捕获器里安装钩子；测试注入的 FakeCapture 保持原样。
            if isinstance(capture, InputCapture):
                capture = ThreadedCapture(capture)
            try:
                capture.install()
            except Exception:
                self._worker_done.set()
                raise
            self._capture = capture
            thread = threading.Thread(
                target=self._run_worker,
                name="LifeAfterSyncWorker",
                daemon=True,
            )
            self._thread = thread
            self._started = True
            thread.start()

    def _run_worker(self) -> None:
        processor = self._processor
        assert processor is not None
        try:
            while not self._stop_requested.is_set():
                if self._inactive_event.is_set():
                    self._inactive_event.clear()
                    try:
                        processor.notify_main_inactive()
                    except Exception as exc:
                        self._emit("warn", f"主窗失焦收尾时出现异常：{exc}")
                    continue
                try:
                    item = self._queue.get(timeout=0.04)
                except queue.Empty:
                    continue
                if self._stop_requested.is_set():
                    break
                try:
                    processor.handle_event(item)
                except Exception as exc:
                    self._worker_error = f"{type(exc).__name__}: {exc}"
                    self._emit(
                        "error",
                        f"同步引擎内部错误，已停止投递：{self._worker_error}",
                    )
                    break
        finally:
            try:
                processor.release_all(force_post=self._stop_force_post)
            except Exception as exc:
                self._emit("error", f"收尾释放输入失败：{type(exc).__name__}: {exc}")
            self._worker_done.set()

    def stop(self, *, reason: str = "用户停止", force_post: bool = False) -> None:
        del reason  # 文案由界面/日志负责；引擎只负责收尾
        with self._life_lock:
            self._stop_force_post = bool(force_post)
            capture = self._capture
            self._capture = None
            if capture is not None:
                capture.uninstall()
            started = self._started
            thread = self._thread
            if started:
                self._stop_requested.set()
                self._queue.put(None)
        if not started:
            return
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=5.0)
        with self._life_lock:
            self._started = False
            self._thread = None
        if thread is not None and thread.is_alive():
            self._emit("error", "后台同步线程未在 5 秒内结束；已取消低级键鼠监听。")

    def notify_main_inactive(self) -> None:
        if self._started and not self._worker_done.is_set():
            self._inactive_event.set()

    def reset_capture_state(self) -> None:
        """丢弃捕获端残留的 down 状态（通常和 notify_main_inactive 成对调用）。"""
        capture = self._capture
        if capture is not None:
            capture.reset_state()

    def is_focus_grace_active(self) -> bool:
        processor = self._processor
        return bool(processor and processor.is_focus_grace_active())

    def snapshot(self) -> dict[str, Any]:
        processor = self._processor
        data = processor.snapshot() if processor is not None else {}
        data["running"] = self.running
        data["worker_error"] = self._worker_error
        return data
