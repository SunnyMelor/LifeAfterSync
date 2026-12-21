from __future__ import annotations

import time
import ctypes
from collections.abc import Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

from . import winapi
from .discovery import map_to_client


@dataclass(frozen=True)
class WindowTarget:
    hwnd: int
    surface_hwnd: int
    pid: int
    title: str = ""

    @classmethod
    def from_window_info(cls, info) -> "WindowTarget":
        return cls(
            hwnd=int(info.hwnd),
            surface_hwnd=int(info.surface_hwnd),
            pid=int(info.pid),
            title=str(info.title),
        )


@dataclass
class _ForegroundState:
    ready: bool = False
    switched: bool = False
    restore_ok: bool = True
    saved_cursor: tuple[int, int] | None = None


_BUTTON_WPARAM = {
    "left": winapi.MK_LBUTTON,
    "right": winapi.MK_RBUTTON,
    "middle": winapi.MK_MBUTTON,
    "x1": winapi.MK_XBUTTON1,
    "x2": winapi.MK_XBUTTON2,
}

# GetKeyState(VK_CONTROL/VK_SHIFT/VK_MENU) 取决于线程键盘状态表中对应左/右键的
# 高字节位；PostMessage(WM_KEYDOWN Ctrl) 不会自动更新它。这里为“带修饰键的
# 后台按键”提供一小段受控的键盘状态表辅助。
_MODIFIER_STATE_KEYS = {
    winapi.VK_CONTROL: (winapi.VK_CONTROL, winapi.VK_LCONTROL),
    winapi.VK_LCONTROL: (winapi.VK_CONTROL, winapi.VK_LCONTROL),
    winapi.VK_RCONTROL: (winapi.VK_CONTROL, winapi.VK_RCONTROL),
    winapi.VK_SHIFT: (winapi.VK_SHIFT, winapi.VK_LSHIFT),
    winapi.VK_LSHIFT: (winapi.VK_SHIFT, winapi.VK_LSHIFT),
    winapi.VK_RSHIFT: (winapi.VK_SHIFT, winapi.VK_RSHIFT),
    winapi.VK_MENU: (winapi.VK_MENU, winapi.VK_LMENU),
    winapi.VK_LMENU: (winapi.VK_MENU, winapi.VK_LMENU),
    winapi.VK_RMENU: (winapi.VK_MENU, winapi.VK_RMENU),
}

_MOUSE_MESSAGES = {
    "left": (winapi.WM_LBUTTONDOWN, winapi.WM_LBUTTONUP, winapi.MOUSEEVENTF_LEFTDOWN, winapi.MOUSEEVENTF_LEFTUP),
    "right": (winapi.WM_RBUTTONDOWN, winapi.WM_RBUTTONUP, winapi.MOUSEEVENTF_RIGHTDOWN, winapi.MOUSEEVENTF_RIGHTUP),
    "middle": (winapi.WM_MBUTTONDOWN, winapi.WM_MBUTTONUP, winapi.MOUSEEVENTF_MIDDLEDOWN, winapi.MOUSEEVENTF_MIDDLEUP),
    "x1": (winapi.WM_XBUTTONDOWN, winapi.WM_XBUTTONUP, winapi.MOUSEEVENTF_XDOWN, winapi.MOUSEEVENTF_XUP),
    "x2": (winapi.WM_XBUTTONDOWN, winapi.WM_XBUTTONUP, winapi.MOUSEEVENTF_XDOWN, winapi.MOUSEEVENTF_XUP),
}


def _mouse_wparam(held: Iterable[str], mods: int, *, xbutton: int = 0) -> int:
    wparam = int(mods) & (winapi.MK_SHIFT | winapi.MK_CONTROL)
    for button in held:
        wparam |= _BUTTON_WPARAM.get(button, 0)
    if xbutton:
        wparam |= (int(xbutton) & 0xFFFF) << 16
    return wparam


def _xbutton_number(button: str) -> int:
    return 2 if button == "x2" else 1


class DesktopBackend:
    """真正执行消息投递 / SendInput 的 Win32 后端。

    后台方法只调用 PostMessageW，目标父窗口/主窗口无需在前台；
    前台方法只在主窗口当前处于前台时，短暂切换到副窗口聚焦后 SendInput，
    并总是尝试把焦点和光标还给主窗口。
    """

    def __init__(self) -> None:
        self.last_error = ""

    def _fail(self, message: str) -> None:
        self.last_error = message

    # ------------------------------------------------------------------ 校验/映射
    def target_alive(self, target: WindowTarget, *, need_visible: bool = False) -> bool:
        try:
            if not winapi.is_window(target.hwnd) or not winapi.is_window(target.surface_hwnd):
                self._fail("副窗口已关闭")
                return False
            if winapi.get_window_pid(target.surface_hwnd) != target.pid:
                self._fail("副窗口句柄已被系统复用")
                return False
            if need_visible:
                if winapi.is_iconic(target.hwnd) or not winapi.is_window_visible(target.hwnd):
                    self._fail("副窗口已最小化或不可见")
                    return False
                width, height = winapi.get_client_size(target.surface_hwnd)
                if width < 80 or height < 80:
                    self._fail("副窗口渲染区域无效")
                    return False
            return True
        except Exception as exc:
            self._fail(f"校验副窗口失败：{exc}")
            return False

    def _norm_point_to_client(self, target: WindowTarget, nx: float, ny: float) -> tuple[int, int] | None:
        width, height = winapi.get_client_size(target.surface_hwnd)
        if width <= 0 or height <= 0:
            self._fail("副窗口没有可投递的渲染区域")
            return None
        return map_to_client(nx, ny, width, height)

    def _norm_point_to_screen(self, target: WindowTarget, nx: float, ny: float) -> tuple[int, int] | None:
        point = self._norm_point_to_client(target, nx, ny)
        if point is None:
            return None
        origin_x, origin_y = winapi.get_client_origin(target.surface_hwnd)
        return origin_x + point[0], origin_y + point[1]

    # ------------------------------------------------------------------ 后台消息：键盘
    def _bg_key_with_modifiers(
        self,
        target: WindowTarget,
        *,
        message: int,
        vk: int,
        lparam: int,
        modifiers: Iterable[int],
    ) -> bool | None:
        """带 Ctrl/Shift/Alt 的后台按键：同步临时设置目标线程的修饰键状态。

        返回 True/False 表示已完成辅助投递；返回 None 表示辅助条件不可用，
        调用方应退回普通 PostMessage。这个辅助只影响目标线程的 GetKeyState
        状态，不抢前台焦点，也不改变真实物理键盘；发送后立即恢复并分离线程。
        """
        indices: set[int] = set()
        for modifier in modifiers:
            indices.update(_MODIFIER_STATE_KEYS.get(int(modifier), ()))
        if not indices:
            return None
        hwnd = target.surface_hwnd
        target_tid = winapi.get_window_thread_id(hwnd)
        own_tid = winapi.current_thread_id()
        if not target_tid or target_tid == own_tid:
            return None

        attached = False
        state_set = False
        saved = (ctypes.c_ubyte * 256)()
        try:
            ctypes.set_last_error(0)
            if not winapi.user32.AttachThreadInput(own_tid, target_tid, True):
                return None
            attached = True
            if not winapi.user32.GetKeyboardState(ctypes.addressof(saved)):
                return None
            modified = (ctypes.c_ubyte * 256)()
            ctypes.memmove(ctypes.addressof(modified), ctypes.addressof(saved), 256)
            for index in indices:
                modified[index] = modified[index] | 0x80
            if not winapi.user32.SetKeyboardState(ctypes.addressof(modified)):
                return None
            state_set = True
            result = ctypes.c_size_t(0)
            ok = winapi.user32.SendMessageTimeoutW(
                hwnd,
                int(message),
                int(vk) & 0xFFFF,
                int(lparam),
                winapi.SMTO_BLOCK | winapi.SMTO_ABORTIFHUNG,
                60,
                ctypes.byref(result),
            )
            if not ok:
                self._fail("SendMessageTimeoutW 等待副窗口处理组合键超时")
                return False
            return True
        except Exception as exc:
            self._fail(f"组合键辅助投递异常：{type(exc).__name__}: {exc}")
            return None
        finally:
            if attached:
                if state_set:
                    try:
                        winapi.user32.SetKeyboardState(ctypes.addressof(saved))
                    except Exception:
                        pass
                try:
                    winapi.user32.AttachThreadInput(own_tid, target_tid, False)
                except Exception:
                    pass

    def bg_key(
        self,
        target: WindowTarget,
        *,
        vk: int,
        scan: int,
        extended: bool,
        alt_down: bool,
        is_up: bool,
        repeat: bool = False,
        modifiers: Iterable[int] = (),
    ) -> bool:
        if not self.target_alive(target):
            return False
        lparam = 1 | ((int(scan) & 0xFF) << 16)
        if extended:
            lparam |= 1 << 24
        if alt_down:
            lparam |= 1 << 29
        if repeat and not is_up:
            lparam |= 1 << 30
        if is_up:
            lparam |= (1 << 30) | (1 << 31)

        is_alt_key = vk in (
            winapi.VK_MENU,
            winapi.VK_LMENU,
            winapi.VK_RMENU,
        )
        system_key = bool(alt_down or is_alt_key)
        if system_key:
            message = winapi.WM_SYSKEYUP if is_up else winapi.WM_SYSKEYDOWN
        else:
            message = winapi.WM_KEYUP if is_up else winapi.WM_KEYDOWN
        modifier_list = tuple(int(m) for m in modifiers)
        if modifier_list:
            assisted = self._bg_key_with_modifiers(
                target,
                message=message,
                vk=int(vk) & 0xFFFF,
                lparam=lparam,
                modifiers=modifier_list,
            )
            if assisted is not None:
                return assisted
        ok = winapi.post_message(target.surface_hwnd, message, int(vk) & 0xFFFF, lparam)
        if not ok:
            self._fail("PostMessage 发送键盘消息失败（可能权限不足或窗口已关闭）")
        return ok

    # ------------------------------------------------------------------ 后台消息：鼠标
    def bg_mouse_move(
        self,
        target: WindowTarget,
        nx: float,
        ny: float,
        *,
        held: Iterable[str],
        mods: int,
    ) -> bool:
        if not self.target_alive(target):
            return False
        point = self._norm_point_to_client(target, nx, ny)
        if point is None:
            return False
        wparam = _mouse_wparam(held, mods)
        ok = winapi.post_message(
            target.surface_hwnd,
            winapi.WM_MOUSEMOVE,
            wparam,
            winapi.pack_lparam_xy(*point),
        )
        if not ok:
            self._fail("PostMessage 发送鼠标移动失败")
        return ok

    def bg_mouse_button(
        self,
        target: WindowTarget,
        button: str,
        *,
        down: bool,
        nx: float,
        ny: float,
        held: Iterable[str],
        mods: int,
    ) -> bool:
        if not self.target_alive(target):
            return False
        spec = _MOUSE_MESSAGES.get(button)
        if spec is None:
            self._fail(f"不支持的鼠标按钮：{button}")
            return False
        point = self._norm_point_to_client(target, nx, ny)
        if point is None:
            return False
        message = spec[0] if down else spec[1]
        xbutton = _xbutton_number(button) if button in ("x1", "x2") else 0
        wparam = _mouse_wparam(held, mods, xbutton=xbutton)
        ok = winapi.post_message(
            target.surface_hwnd, message, wparam, winapi.pack_lparam_xy(*point)
        )
        if not ok:
            self._fail("PostMessage 发送鼠标按键失败")
        return ok

    def bg_wheel(
        self,
        target: WindowTarget,
        delta: int,
        *,
        horizontal: bool,
        nx: float,
        ny: float,
        mods: int,
    ) -> bool:
        if not self.target_alive(target):
            return False
        point = self._norm_point_to_screen(target, nx, ny)
        if point is None:
            return False
        message = winapi.WM_MOUSEHWHEEL if horizontal else winapi.WM_MOUSEWHEEL
        wparam = winapi.pack_mouse_wheel_wparam(mods, delta)
        ok = winapi.post_message(
            target.surface_hwnd, message, wparam, winapi.pack_lparam_xy(*point)
        )
        if not ok:
            self._fail("PostMessage 发送滚轮消息失败")
        return ok

    # ------------------------------------------------------------------ 前台兼容模式
    def _activate_window(self, hwnd: int, timeout: float = 0.16) -> bool:
        """短暂将 hwnd 激活为前台窗口；仅在 hwnd 当前可见且未最小化时使用。"""
        if not winapi.is_window(hwnd):
            return False
        if winapi.foreground_root_window() == hwnd:
            return True
        if winapi.is_iconic(hwnd) or not winapi.is_window_visible(hwnd):
            return False

        current_tid = winapi.current_thread_id()
        foreground = winapi.get_foreground_window()
        attach_tids: list[int] = []
        for tid in (
            winapi.get_window_thread_id(foreground) if foreground else 0,
            winapi.get_window_thread_id(hwnd),
        ):
            if tid and tid != current_tid and tid not in attach_tids:
                attached = winapi.user32.AttachThreadInput(current_tid, tid, True)
                if attached:
                    attach_tids.append(tid)
        try:
            winapi.user32.BringWindowToTop(hwnd)
            winapi.user32.SetForegroundWindow(hwnd)
        finally:
            for tid in attach_tids:
                winapi.user32.AttachThreadInput(current_tid, tid, False)

        if winapi.foreground_root_window() == hwnd:
            return True
        # 某些 Windows 会话中 SetForegroundWindow 仍被前台锁拦下；尝试一次
        # 传统的 SwitchToThisWindow 回退，然后轮询验证结果。
        try:
            winapi.user32.SwitchToThisWindow(hwnd, True)
        except Exception:
            pass
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if winapi.foreground_root_window() == hwnd:
                return True
            time.sleep(0.003)
        return winapi.foreground_root_window() == hwnd

    def _target_has_visible_rect(self, target: WindowTarget) -> bool:
        left, top, right, bottom = winapi.get_window_rect(target.hwnd)
        if right <= left or bottom <= top:
            return False
        vx, vy, vw, vh = winapi.get_virtual_screen()
        if vw <= 0 or vh <= 0:
            return False
        return right > vx and left < vx + vw and bottom > vy and top < vy + vh

    @contextmanager
    def _fg_window(
        self,
        target: WindowTarget,
        main_hwnd: int,
        *,
        move_cursor: bool = False,
    ) -> Iterator[_ForegroundState]:
        state = _ForegroundState()
        try:
            if winapi.foreground_root_window() != main_hwnd:
                self._fail("主窗口当前不在前台，已取消本次前台投递")
                yield state
                return
            if not self.target_alive(target, need_visible=True):
                yield state
                return
            if not self._target_has_visible_rect(target):
                self._fail("副窗口不在可见桌面范围内")
                yield state
                return
            if move_cursor:
                state.saved_cursor = winapi.get_cursor_position()
            if not self._activate_window(target.hwnd):
                self._fail("Windows 拒绝把焦点切到副窗口，前台兼容投递已跳过")
                yield state
                return
            state.switched = True
            time.sleep(0.006)
            if winapi.foreground_root_window() != target.hwnd:
                self._fail("焦点切换到副窗口后又被其他窗口抢走")
                yield state
                return
            state.ready = True
            yield state
        finally:
            if state.switched:
                state.restore_ok = self._activate_window(main_hwnd)
                if not state.restore_ok:
                    self._fail("未能把焦点还给主窗口")
                if state.saved_cursor is not None:
                    winapi.set_cursor_position(*state.saved_cursor)

    def fg_key(
        self,
        target: WindowTarget,
        *,
        vk: int,
        scan: int,
        extended: bool,
        is_up: bool,
        main_hwnd: int,
    ) -> bool:
        sent = False
        with self._fg_window(target, main_hwnd) as state:
            if not state.ready:
                return False
            flags = winapi.KEYEVENTF_EXTENDEDKEY if extended else 0
            if is_up:
                flags |= winapi.KEYEVENTF_KEYUP
            input_item = winapi.make_key_input(vk, scan, flags)
            sent = winapi.send_inputs([input_item]) == 1
            if not sent:
                self._fail("SendInput 发送键盘输入被 Windows 拒绝")
        return bool(sent and state.restore_ok)

    def fg_tap(
        self,
        target: WindowTarget,
        *,
        vk: int,
        scan: int,
        extended: bool,
        main_hwnd: int,
    ) -> bool:
        """前台模式：在一次焦点切换内完成 DOWN + 短按住 + UP，再还给主窗。

        一次完整的短按不跨越焦点切换，副窗不会留下“按下未抬起”的键；主窗早已
        处理完原始短按，因此切换焦点不会打断主窗的按键序列。
        """
        sent_down = False
        sent_up = False
        with self._fg_window(target, main_hwnd) as state:
            if not state.ready:
                return False
            flags = winapi.KEYEVENTF_EXTENDEDKEY if extended else 0
            sent_down = winapi.send_inputs([winapi.make_key_input(vk, scan, flags)]) == 1
            if sent_down:
                time.sleep(0.025)
                sent_up = (
                    winapi.send_inputs(
                        [winapi.make_key_input(vk, scan, flags | winapi.KEYEVENTF_KEYUP)]
                    )
                    == 1
                )
            if not (sent_down and sent_up):
                self._fail("SendInput 发送按键短按被 Windows 拒绝")
        return bool(sent_down and sent_up and state.restore_ok)

    def fg_release_key(
        self,
        target: WindowTarget,
        *,
        vk: int,
        scan: int,
        extended: bool,
        restore_hwnd: int,
    ) -> bool:
        """失焦/停止时的安全收尾：切到副窗口补发一个真实 KEYUP，再恢复原前台。

        与 fg_key 不同，此方法不要求主窗口仍在前台。调用方（SyncProcessor）只在
        清理已按下按键时、且目标此前确实收到过前台 KEYDOWN 时才调用它。
        """
        if not self.target_alive(target, need_visible=True):
            return False
        if not self._target_has_visible_rect(target):
            self._fail("副窗口不在可见桌面范围内")
            return False
        if not self._activate_window(target.hwnd):
            self._fail("释放按键时无法切换到副窗口")
            return False
        sent = False
        try:
            time.sleep(0.006)
            if winapi.foreground_root_window() != target.hwnd:
                self._fail("释放按键时副窗口没有保持前台")
                return False
            flags = winapi.KEYEVENTF_EXTENDEDKEY if extended else 0
            flags |= winapi.KEYEVENTF_KEYUP
            sent = winapi.send_inputs([winapi.make_key_input(vk, scan, flags)]) == 1
            if not sent:
                self._fail("SendInput 释放按键被 Windows 拒绝")
            return bool(sent)
        finally:
            if winapi.is_window(restore_hwnd):
                restored = self._activate_window(restore_hwnd)
                if not restored:
                    self._fail("释放按键后未能恢复原前台窗口")
            else:
                self._fail("释放按键后原前台窗口已不存在")

    def _absolute_mouse_coords(self, screen_x: int, screen_y: int) -> tuple[int, int, int, int]:
        vx, vy, vw, vh = winapi.get_virtual_screen()
        if vw <= 1 or vh <= 1:
            return 0, 0, 1, 1
        dx = round((screen_x - vx) * 65535 / (vw - 1))
        dy = round((screen_y - vy) * 65535 / (vh - 1))
        return max(0, min(65535, dx)), max(0, min(65535, dy)), vw, vh

    def fg_click(
        self,
        target: WindowTarget,
        button: str,
        nx: float,
        ny: float,
        *,
        main_hwnd: int,
    ) -> bool:
        spec = _MOUSE_MESSAGES.get(button)
        if spec is None:
            self._fail(f"前台模式不支持该鼠标按钮：{button}")
            return False
        sent_down = False
        sent_up = False
        with self._fg_window(target, main_hwnd, move_cursor=True) as state:
            if not state.ready:
                return False
            point = self._norm_point_to_screen(target, nx, ny)
            if point is None:
                return False
            screen_x, screen_y = point
            winapi.set_cursor_position(screen_x, screen_y)
            abs_x, abs_y, _vw, _vh = self._absolute_mouse_coords(screen_x, screen_y)
            mouse_data = _xbutton_number(button) if button in ("x1", "x2") else 0
            move_msg = winapi.make_mouse_input(
                abs_x,
                abs_y,
                0,
                winapi.MOUSEEVENTF_MOVE
                | winapi.MOUSEEVENTF_ABSOLUTE
                | winapi.MOUSEEVENTF_MOVE_NOCOALESCE,
            )
            down_msg = winapi.make_mouse_input(0, 0, mouse_data, spec[2])
            up_msg = winapi.make_mouse_input(0, 0, mouse_data, spec[3])
            sent_down = winapi.send_inputs([move_msg, down_msg]) == 2
            if sent_down:
                # 约 25 ms 的按下时长，让 60 Hz 的游戏至少有一次机会处理按下/抬起。
                time.sleep(0.025)
                sent_up = winapi.send_inputs([up_msg]) == 1
            if not (sent_down and sent_up):
                self._fail("SendInput 发送鼠标点击被 Windows 拒绝")
        return bool(sent_down and sent_up and state.restore_ok)

    def fg_wheel(
        self,
        target: WindowTarget,
        delta: int,
        *,
        horizontal: bool,
        nx: float,
        ny: float,
        main_hwnd: int,
    ) -> bool:
        sent = False
        with self._fg_window(target, main_hwnd, move_cursor=True) as state:
            if not state.ready:
                return False
            point = self._norm_point_to_screen(target, nx, ny)
            if point is None:
                return False
            screen_x, screen_y = point
            winapi.set_cursor_position(screen_x, screen_y)
            abs_x, abs_y, _vw, _vh = self._absolute_mouse_coords(screen_x, screen_y)
            move_msg = winapi.make_mouse_input(
                abs_x,
                abs_y,
                0,
                winapi.MOUSEEVENTF_MOVE
                | winapi.MOUSEEVENTF_ABSOLUTE
                | winapi.MOUSEEVENTF_MOVE_NOCOALESCE,
            )
            flags = winapi.MOUSEEVENTF_HWHEEL if horizontal else winapi.MOUSEEVENTF_WHEEL
            wheel_msg = winapi.make_mouse_input(0, 0, delta & 0xFFFFFFFF, flags)
            sent = winapi.send_inputs([move_msg, wheel_msg]) == 2
            if not sent:
                self._fail("SendInput 发送滚轮输入被 Windows 拒绝")
        return bool(sent and state.restore_ok)
