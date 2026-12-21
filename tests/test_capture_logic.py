from __future__ import annotations

import ctypes
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from lifeafter_sync import capture as capture_module
from lifeafter_sync import winapi
from lifeafter_sync.capture import InputCapture

from helpers import make_window


class CaptureLogicTests(unittest.TestCase):
    """不往真实桌面注入输入，直接构造低级钩子结构体验证解析/过滤/归一化。"""

    def setUp(self) -> None:
        self.main = make_window("主窗", hwnd=100, surface_hwnd=101, width=960, height=540)
        self.events = []
        self.cap = InputCapture(self.main, self.events.append)
        self.stack = ExitStack()
        self.patches = {
            "foreground_root_window": lambda: 100,
            "get_client_size": lambda hwnd: (960, 540) if hwnd == 101 else (0, 0),
            "screen_to_client": lambda hwnd, x, y: (x - 1000, y - 500, hwnd == 101),
            "mouse_mods_state": lambda: 0,
            "root_window_at": lambda x, y: 100 if 1000 <= x < 1960 and 500 <= y < 1040 else 999,
        }
        for name, fn in self.patches.items():
            self.stack.enter_context(patch.object(capture_module.winapi, name, fn))

    def tearDown(self) -> None:
        self.stack.close()

    def key(self, wparam: int, vk: int, scan: int = 0x1E, flags: int = 0) -> None:
        info = winapi.KEYBDLLHOOKSTRUCT(vk, scan, flags, 0, 0)
        self.cap._handle_keyboard(wparam, ctypes.addressof(info))

    def mouse(self, msg: int, local_x: int, local_y: int, *, flags: int = 0, mouse_data: int = 0) -> None:
        info = winapi.MSLLHOOKSTRUCT()
        info.pt.x = 1000 + local_x
        info.pt.y = 500 + local_y
        info.mouseData = mouse_data
        info.flags = flags
        info.time = 0
        info.dwExtraInfo = 0
        self.cap._handle_mouse(msg, ctypes.addressof(info))

    def test_keyboard_down_repeat_up_and_injected_filter(self) -> None:
        self.key(winapi.WM_KEYDOWN, 0x41)
        self.key(winapi.WM_KEYDOWN, 0x41)  # OS 自动重复：不产生新的转发事件
        self.key(winapi.WM_KEYUP, 0x41, flags=winapi.LLKHF_UP)
        self.key(winapi.WM_KEYDOWN, 0x42, flags=winapi.LLKHF_INJECTED)
        self.assertEqual([e.kind for e in self.events], ["key_down", "key_up"])
        self.assertFalse(self.events[0].repeat)
        self.assertFalse(self.events[1].repeat)
        self.assertEqual(self.events[0].scan, 0x1E)
        self.assertTrue(all(e.vk == 0x41 for e in self.events))
        # 不是从会话内按下开始的 KEYUP 必须忽略，防止释放未按下的键。
        self.key(winapi.WM_KEYUP, 0x43, flags=winapi.LLKHF_UP)
        self.assertEqual(len(self.events), 2)

    def test_allow_injected_only_when_not_suppressed(self) -> None:
        cap = InputCapture(self.main, self.events.append, allow_injected=True)
        cap.suppress_injected = lambda: True
        info = winapi.KEYBDLLHOOKSTRUCT(0x41, 0x1E, winapi.LLKHF_INJECTED, 0, 0)
        cap._handle_keyboard(winapi.WM_KEYDOWN, ctypes.addressof(info))
        self.assertEqual(self.events, [])
        cap.suppress_injected = lambda: False
        cap._handle_keyboard(winapi.WM_KEYDOWN, ctypes.addressof(info))
        self.assertEqual([e.kind for e in self.events], ["key_down"])

    def test_keyboard_requires_main_foreground_and_clears_stale_down_state(self) -> None:
        self.key(winapi.WM_KEYDOWN, 0x41)
        with patch.object(capture_module.winapi, "foreground_root_window", lambda: 999):
            self.key(winapi.WM_KEYDOWN, 0x42)  # 在别的程序里按下：忽略并清空捕获状态
            self.key(winapi.WM_KEYUP, 0x41, flags=winapi.LLKHF_UP)  # 释放也忽略
        self.key(winapi.WM_KEYUP, 0x41, flags=winapi.LLKHF_UP)  # 状态已清，不应发送
        self.assertEqual([(e.kind, e.vk) for e in self.events], [("key_down", 0x41)])

    def test_system_shortcuts_and_hotkeys_are_not_synced(self) -> None:
        self.cap._keys_down = {winapi.VK_CONTROL, winapi.VK_MENU}
        for vk in (winapi.VK_TAB, winapi.VK_F4, winapi.VK_ESCAPE, winapi.VK_F8, winapi.VK_F9):
            self.assertTrue(
                self.cap._is_system_shortcut(vk, winapi.LLKHF_ALTDOWN, self.cap._keys_down)
            )
        self.assertTrue(self.cap._is_system_shortcut(winapi.VK_LWIN, 0, set()))
        self.assertFalse(self.cap._is_system_shortcut(0x41, 0, {winapi.VK_CONTROL, winapi.VK_MENU}))
        self.cap._keys_down = set()
        self.assertFalse(self.cap._is_system_shortcut(winapi.VK_F4, 0, set()))

        # 通过完整 _handle_keyboard 路径验证 Ctrl+Alt+F8 组合不会进入同步事件。
        with patch.object(self.cap, "_is_system_shortcut", wraps=self.cap._is_system_shortcut):
            self.key(winapi.WM_KEYDOWN, winapi.VK_CONTROL, scan=0x1D)
            self.key(winapi.WM_KEYDOWN, winapi.VK_MENU, scan=0x38)
            self.key(winapi.WM_KEYDOWN, winapi.VK_F8, scan=0x42)
            self.key(winapi.WM_KEYUP, winapi.VK_F8, scan=0x42, flags=winapi.LLKHF_UP)
        self.assertNotIn(winapi.VK_F8, [e.vk for e in self.events])
        # 组合键中的普通字母仍不被误伤
        self.key(winapi.WM_KEYDOWN, 0x41)
        self.assertIn(0x41, [e.vk for e in self.events])

    def test_mouse_click_is_normalized_and_idle_moves_are_ignored(self) -> None:
        self.mouse(winapi.WM_MOUSEMOVE, 10, 20)
        self.assertEqual(self.events, [])
        self.mouse(winapi.WM_LBUTTONDOWN, 10, 20)
        self.mouse(winapi.WM_MOUSEMOVE, 480, 270)
        self.mouse(winapi.WM_LBUTTONUP, 950, 530)
        self.assertEqual([e.kind for e in self.events], ["mouse_down", "mouse_move", "mouse_up"])
        self.assertEqual([e.button for e in self.events], ["left", "", "left"])
        self.assertAlmostEqual(self.events[0].nx, 10.5 / 960)
        self.assertAlmostEqual(self.events[0].ny, 20.5 / 540)
        # 移出窗口时坐标被夹到边缘，但拖拽继续记录。
        self.assertLess(self.events[2].nx, 1.0)
        self.assertGreater(self.events[2].nx, 0.98)
        self.mouse(winapi.WM_MOUSEMOVE, 10, 20)
        self.assertEqual(len(self.events), 3)  # 抬起后的移动不再记录

    def test_idle_mouse_move_returns_before_querying_modifiers_or_coordinates(self) -> None:
        with patch.object(
            capture_module.winapi,
            "mouse_mods_state",
            side_effect=AssertionError("idle mouse move must not query modifier state"),
        ):
            self.mouse(winapi.WM_MOUSEMOVE, 10, 20)
        self.assertEqual(self.events, [])

    def test_mouse_down_outside_main_or_on_covered_window_is_ignored(self) -> None:
        self.mouse(winapi.WM_LBUTTONDOWN, 3000, 3000)
        self.mouse(winapi.WM_LBUTTONDOWN, 10, 20, flags=winapi.LLMHF_INJECTED)
        self.assertEqual(self.events, [])
        # 在窗口内但 WindowFromPoint 根窗口不是主窗（被别的窗口盖住）。
        with patch.object(capture_module.winapi, "root_window_at", lambda x, y: 999):
            self.mouse(winapi.WM_LBUTTONDOWN, 10, 20)
        self.assertEqual(self.events, [])

    def test_wheel_and_extra_buttons(self) -> None:
        wheel_data = (120 & 0xFFFF) << 16
        self.mouse(winapi.WM_MOUSEWHEEL, 100, 100, mouse_data=wheel_data)
        neg_data = ((-120) & 0xFFFF) << 16
        self.mouse(winapi.WM_MOUSEHWHEEL, 100, 100, mouse_data=neg_data)
        self.assertEqual([(e.kind, e.delta, e.horizontal) for e in self.events], [
            ("wheel", 120, False),
            ("wheel", -120, True),
        ])
        with patch.object(capture_module.winapi, "foreground_root_window", lambda: 999):
            self.mouse(winapi.WM_MOUSEWHEEL, 100, 100, mouse_data=wheel_data)
        self.assertEqual(len(self.events), 2)
        self.events.clear()
        self.mouse(winapi.WM_RBUTTONDOWN, 10, 20)
        self.mouse(winapi.WM_RBUTTONUP, 10, 20)
        self.mouse(winapi.WM_MBUTTONDOWN, 10, 20)
        self.mouse(winapi.WM_MBUTTONUP, 10, 20)
        self.mouse(winapi.WM_XBUTTONDOWN, 10, 20, mouse_data=(2 & 0xFFFF) << 16)
        self.mouse(winapi.WM_XBUTTONUP, 10, 20, mouse_data=(2 & 0xFFFF) << 16)
        self.assertEqual([e.kind for e in self.events], ["mouse_down", "mouse_up"] * 3)
        self.assertEqual(
            [e.button for e in self.events], ["right", "right", "middle", "middle", "x2", "x2"]
        )
        self.cap.reset_state()
        self.mouse(winapi.WM_LBUTTONUP, 10, 20)
        self.assertEqual(len(self.events), 6)


if __name__ == "__main__":
    unittest.main()
