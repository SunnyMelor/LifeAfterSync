from __future__ import annotations

import unittest

from lifeafter_sync import winapi
from lifeafter_sync.capture import InputCapture
from lifeafter_sync.delivery import DesktopBackend, WindowTarget
from lifeafter_sync.discovery import WindowInfo, discover_windows, map_to_client
from lifeafter_sync.mocklab import (
    create_lab_windows,
    destroy_lab_windows,
    pump_messages,
)


class LiveLabTests(unittest.TestCase):
    """真实 Win32 测试窗口的集成验证；不依赖前台焦点，也不触碰在线游戏。"""

    labs = []
    rows: dict[int, WindowInfo] = {}

    @classmethod
    def setUpClass(cls) -> None:
        winapi.enable_dpi_awareness()
        cls.labs = create_lab_windows()
        pump_messages(0.15)
        cls.rows = {}

    @classmethod
    def tearDownClass(cls) -> None:
        destroy_lab_windows(cls.labs)

    def setUp(self) -> None:
        for lab in self.labs:
            for key in lab.counts:
                lab.counts[key] = 0
            lab.last_point = None
            lab.last_key = ""
        pump_messages(0.05)

    def _rows(self) -> dict[int, WindowInfo]:
        if not self.rows:
            rows = [w for w in discover_windows(exclude_pid=0) if w.kind == "mocklab"]
            self.rows = {w.hwnd: w for w in rows}
        return self.rows

    def test_01_discovery_windows_hooks_install_and_uninstall(self) -> None:
        rows = self._rows()
        self.assertEqual(set(rows), {lab.hwnd for lab in self.labs})
        for lab in self.labs:
            info = rows[lab.hwnd]
            self.assertTrue(info.verified)
            self.assertEqual(info.verification, "lab")
            self.assertEqual(info.surface_hwnd, info.hwnd)
            self.assertEqual((info.client_w, info.client_h), (lab.client_w, lab.client_h))

        events = []
        main = rows[self.labs[0].hwnd]
        capture = InputCapture(main, events.append)
        capture.install()
        try:
            self.assertTrue(capture.installed)
            self.assertTrue(capture._kbd_hook)
            self.assertTrue(capture._mouse_hook)
            capture.reset_state()
            pump_messages(0.03)
        finally:
            capture.uninstall()
        self.assertFalse(capture.installed)
        self.assertEqual(capture.capture_errors, 0)

    def test_02_background_postmessage_reaches_real_wndprocs(self) -> None:
        rows = self._rows()
        lab_a, lab_b = self.labs[1], self.labs[2]
        info_a, info_b = rows[lab_a.hwnd], rows[lab_b.hwnd]
        target_a = WindowTarget.from_window_info(info_a)
        target_b = WindowTarget.from_window_info(info_b)
        backend = DesktopBackend()

        self.assertTrue(backend.bg_mouse_move(target_a, 0.25, 0.5, held=(), mods=0))
        self.assertTrue(
            backend.bg_mouse_button(
                target_a, "left", down=True, nx=0.25, ny=0.5, held={"left"}, mods=0
            )
        )
        self.assertTrue(
            backend.bg_mouse_button(
                target_a, "left", down=False, nx=0.25, ny=0.5, held=set(), mods=0
            )
        )
        self.assertTrue(
            backend.bg_key(
                target_b,
                vk=0x41,
                scan=0x1E,
                extended=False,
                alt_down=False,
                is_up=False,
            )
        )
        self.assertTrue(
            backend.bg_key(
                target_b,
                vk=0x41,
                scan=0x1E,
                extended=False,
                alt_down=False,
                is_up=True,
            )
        )
        self.assertTrue(
            backend.bg_wheel(target_b, 120, horizontal=False, nx=0.25, ny=0.5, mods=0)
        )
        pump_messages(0.15)

        expected = map_to_client(0.25, 0.5, info_a.client_w, info_a.client_h)
        self.assertEqual(lab_a.counts["left_down"], 1)
        self.assertEqual(lab_a.counts["left_up"], 1)
        self.assertEqual(lab_a.last_point, expected)
        self.assertEqual(lab_b.counts["key_down"], 1)
        self.assertEqual(lab_b.counts["key_up"], 1)
        self.assertEqual(lab_b.counts["wheel"], 1)
        self.assertIn("A", lab_b.last_key)
        self.assertEqual(backend.last_error, "")

    def test_03_foreground_guard_refuses_when_main_not_in_front(self) -> None:
        rows = self._rows()
        info_a = rows[self.labs[1].hwnd]
        backend = DesktopBackend()
        target = WindowTarget.from_window_info(info_a)
        if winapi.foreground_root_window() != self.labs[0].hwnd:
            ok = backend.fg_click(target, "left", 0.25, 0.5, main_hwnd=self.labs[0].hwnd)
            self.assertFalse(ok)
            self.assertIn("不在前台", backend.last_error)
            self.assertEqual(self.labs[1].counts["left_down"], 0)


if __name__ == "__main__":
    unittest.main()

