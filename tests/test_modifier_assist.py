from __future__ import annotations

import ctypes
import os
import threading
import time
import unittest

from lifeafter_sync import winapi
from lifeafter_sync.delivery import DesktopBackend, WindowTarget
from lifeafter_sync.mocklab import WNDCLASSEXW, WNDPROC, pump_messages, user32


def _wait_until(predicate, timeout: float = 1.5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return bool(predicate())


class ModifierAssistTests(unittest.TestCase):
    """真实跨线程窗口：验证后台 Ctrl+B 时目标 WndProc 能看到 Ctrl 按键状态。"""

    def test_plain_postmessage_loses_modifier_but_assist_sets_it_and_restores(self) -> None:
        winapi.enable_dpi_awareness()
        user32.GetKeyState.argtypes = [ctypes.c_int]
        user32.GetKeyState.restype = ctypes.c_short
        class_name = f"SyncModifierProbe{os.getpid()}_{id(self)}"
        observations: list[tuple[int, int, bool]] = []
        lock = threading.Lock()
        ready = threading.Event()
        hwnd_box: list[int] = []
        stop = threading.Event()

        def wndproc(hwnd, msg, wparam, lparam):
            if msg in (winapi.WM_KEYDOWN, winapi.WM_KEYUP):
                ctrl_down = bool(int(user32.GetKeyState(winapi.VK_CONTROL)) & 0x8000)
                with lock:
                    observations.append((msg, int(wparam), ctrl_down))
            return int(user32.DefWindowProcW(hwnd, msg, wparam, lparam))

        proc = WNDPROC(wndproc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(wc)
        wc.lpfnWndProc = ctypes.cast(proc, ctypes.c_void_p).value
        wc.hInstance = winapi.get_hook_module_handle()
        wc.lpszClassName = class_name
        atom = int(user32.RegisterClassExW(ctypes.byref(wc)) or 0)
        self.assertTrue(atom, "RegisterClassExW failed")

        def target_thread():
            hwnd = int(
                user32.CreateWindowExW(
                    0,
                    class_name,
                    "modifier-probe",
                    0,
                    0,
                    0,
                    64,
                    64,
                    0,
                    0,
                    winapi.get_hook_module_handle(),
                    None,
                )
                or 0
            )
            hwnd_box.append(hwnd)
            ready.set()
            deadline = time.monotonic() + 5.0
            while not stop.is_set() and time.monotonic() < deadline:
                pump_messages(0.01)

        thread = threading.Thread(target=target_thread, name="ModifierProbeTarget", daemon=True)
        thread.start()
        self.assertTrue(ready.wait(2.0))
        hwnd = hwnd_box[0]
        self.assertTrue(hwnd)
        target = WindowTarget(hwnd=hwnd, surface_hwnd=hwnd, pid=os.getpid(), title="modifier-probe")
        backend = DesktopBackend()

        def pop_obs() -> list[tuple[int, int, bool]]:
            with lock:
                items = list(observations)
                observations.clear()
            return items

        try:
            # 1) 对照组：普通 PostMessage 发送 Ctrl 状态不会进入目标线程的 GetKeyState。
            self.assertTrue(
                backend.bg_key(
                    target, vk=0x42, scan=0x30, extended=False, alt_down=False, is_up=False
                )
            )
            self.assertTrue(
                backend.bg_key(
                    target, vk=0x42, scan=0x30, extended=False, alt_down=False, is_up=True
                )
            )
            self.assertTrue(_wait_until(lambda: _has_events(lock, observations, 2)))
            plain = pop_obs()
            self.assertEqual(len(plain), 2)
            self.assertTrue(all(not ctrl for _m, _v, ctrl in plain))

            # 2) 辅助投递：B down/up 时目标线程 GetKeyState(VK_CONTROL) 应为按下。
            self.assertTrue(
                backend.bg_key(
                    target,
                    vk=0x42,
                    scan=0x30,
                    extended=False,
                    alt_down=False,
                    is_up=False,
                    modifiers=(winapi.VK_LCONTROL,),
                )
            )
            self.assertTrue(
                backend.bg_key(
                    target,
                    vk=0x42,
                    scan=0x30,
                    extended=False,
                    alt_down=False,
                    is_up=True,
                    modifiers=(winapi.VK_LCONTROL,),
                )
            )
            self.assertEqual(backend.last_error, "")
            assisted = pop_obs()
            self.assertEqual(len(assisted), 2)
            self.assertEqual({msg for msg, _v, _c in assisted}, {winapi.WM_KEYDOWN, winapi.WM_KEYUP})
            self.assertTrue(all(ctrl for _m, _v, ctrl in assisted))

            # 3) 辅助结束后目标线程的键盘状态已恢复，普通按键不会残留 Ctrl 按下。
            self.assertTrue(
                backend.bg_key(
                    target, vk=0x43, scan=0x2E, extended=False, alt_down=False, is_up=False
                )
            )
            self.assertTrue(
                backend.bg_key(
                    target, vk=0x43, scan=0x2E, extended=False, alt_down=False, is_up=True
                )
            )
            self.assertTrue(_wait_until(lambda: _has_events(lock, observations, 2)))
            after = pop_obs()
            self.assertEqual(len(after), 2)
            self.assertTrue(all(not ctrl for _m, _v, ctrl in after))
        finally:
            stop.set()
            thread.join(1.0)
            if winapi.is_window(hwnd):
                user32.DestroyWindow(hwnd)


def _has_events(lock: threading.Lock, observations: list, count: int) -> bool:
    with lock:
        return len(observations) >= count


if __name__ == "__main__":
    unittest.main()
