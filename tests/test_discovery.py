from __future__ import annotations

import unittest

from lifeafter_sync import winapi
from lifeafter_sync.discovery import (
    aspect_ratio_compatible,
    classify_window,
    discover_windows,
    map_to_client,
    normalize_point,
)
from lifeafter_sync.mocklab import create_lab_windows, destroy_lab_windows

from helpers import make_window


class ClassificationTests(unittest.TestCase):
    def test_official_client_is_auto_confirmed_by_process_or_class(self) -> None:
        result = classify_window("任意窗口名", "G66Win32Window", "lifeafter.exe")
        self.assertIsNotNone(result)
        self.assertTrue(result.verified)
        self.assertEqual(result.kind, "lifeafter_pc")
        self.assertEqual(result.verification, "process")
        self.assertEqual(
            classify_window("我的窗口", "G66Win32Window", "").verification, "process"
        )

    def test_ldplayer_window_title_containing_game_is_auto_confirmed(self) -> None:
        result = classify_window("明日之后 - 雷电模拟器-1", "LDPlayerMainFrame", "dnplayer.exe")
        self.assertTrue(result.verified)
        self.assertEqual(result.kind, "ldplayer")
        self.assertEqual(result.verification, "title")

    def test_ldplayer_plain_title_needs_manual_confirmation(self) -> None:
        result = classify_window("雷电模拟器-1", "LDPlayerMainFrame", "dnplayer.exe")
        self.assertFalse(result.verified)
        self.assertEqual(result.kind, "ldplayer")
        self.assertEqual(result.verification, "unverified")

    def test_mumu_plain_title_needs_manual_confirmation(self) -> None:
        result = classify_window("MuMu模拟器12", "Qt5156QWindowIcon", "MuMuPlayer.exe")
        self.assertFalse(result.verified)
        self.assertEqual(result.kind, "mumu")
        self.assertEqual(result.verification, "unverified")

    def test_mumu_title_with_game_name_is_auto_confirmed(self) -> None:
        result = classify_window("明日之后 - MuMu模拟器12", "Qt5156QWindowIcon", "MuMuPlayer.exe")
        self.assertTrue(result.verified)
        self.assertEqual(result.kind, "mumu")
        self.assertEqual(result.verification, "title")

    def test_harness_browser_and_chat_windows_are_not_game_candidates(self) -> None:
        cases = [
            ("明日之后多开同步器 - DeepSeek Harness", "Chrome_WidgetWin_1", "DeepSeek Harness.exe"),
            ("明日之后攻略 - Google Chrome", "Chrome_WidgetWin_1", "chrome.exe"),
            ("明日之后交流群", "ChatWnd", "WeChat.exe"),
            ("明日之后.docx - Word", "OpusApp", "WINWORD.EXE"),
            ("雷电模拟器下载 - Microsoft Edge", "Chrome_WidgetWin_1", "msedge.exe"),
        ]
        for title, cls, proc in cases:
            with self.subTest(title=title):
                self.assertIsNone(classify_window(title, cls, proc))

    def test_unrelated_window_is_ignored(self) -> None:
        self.assertIsNone(classify_window("计算器", "ApplicationFrameWindow", "Calculator.exe"))
        self.assertIsNone(classify_window("文档.txt - 记事本", "Notepad", "Notepad.exe"))

    def test_safe_test_lab_window_is_classified_separately(self) -> None:
        result = classify_window("【安全测试】明日之后 · 主窗", "SyncLabWindow", "python.exe")
        self.assertIsNotNone(result)
        self.assertEqual(result.kind, "mocklab")
        self.assertTrue(result.verified)
        self.assertEqual(result.verification, "lab")


class CoordinateTests(unittest.TestCase):
    def test_same_size_round_trip_is_lossless(self) -> None:
        for width, height in ((960, 540), (480, 270), (1334, 750)):
            for x, y in ((0, 0), (1, 1), (width // 3, height // 2), (width - 1, height - 1)):
                nx, ny = normalize_point(x, y, width, height)
                self.assertEqual(map_to_client(nx, ny, width, height), (x, y))

    def test_scaling_keeps_relative_position(self) -> None:
        nx, ny = normalize_point(479, 269, 960, 540)
        self.assertEqual(map_to_client(nx, ny, 480, 270), (239, 134))
        self.assertEqual(map_to_client(1.0, 1.0, 480, 270), (479, 269))
        self.assertEqual(map_to_client(-5.0, -5.0, 480, 270), (0, 0))

    def test_out_of_window_coordinates_are_clamped(self) -> None:
        nx, ny = normalize_point(-300, 9999, 960, 540)
        self.assertEqual(map_to_client(nx, ny, 960, 540), (0, 539))

    def test_aspect_compat(self) -> None:
        main = make_window("m", hwnd=1, width=1334, height=750)
        same = make_window("a", hwnd=2, width=960, height=540)
        wide = make_window("b", hwnd=3, width=1200, height=500)
        self.assertTrue(aspect_ratio_compatible(main, same))
        self.assertFalse(aspect_ratio_compatible(main, wide))


class LiveDiscoveryTests(unittest.TestCase):
    def test_lab_windows_are_discovered_with_verified_status(self) -> None:
        winapi.enable_dpi_awareness()
        labs = create_lab_windows()
        try:
            rows = [w for w in discover_windows(exclude_pid=0) if w.kind == "mocklab"]
            self.assertEqual(len(rows), 3)
            self.assertEqual({r.hwnd for r in rows}, {lab.hwnd for lab in labs})
            for row in rows:
                self.assertTrue(row.verified)
                self.assertEqual(row.verification, "lab")
                self.assertEqual(row.surface_hwnd, row.hwnd)
                self.assertEqual(row.client_w, 480)
                self.assertEqual(row.client_h, 270)
                self.assertEqual(row.process_name.casefold(), "python.exe")
            main_rows = [r for r in rows if "主窗" in r.title]
            self.assertEqual(len(main_rows), 1)
        finally:
            destroy_lab_windows(labs)

    def test_current_machine_has_no_browser_or_harness_false_positive(self) -> None:
        # 只做分类断言，不依赖桌面上此刻有多少游戏窗口。
        rows = discover_windows()
        for row in rows:
            self.assertNotIn(row.class_name, ("Chrome_WidgetWin_1",))
        # 如果官方客户端在运行，它应该由进程名自动确认为 lifeafter_pc。
        for row in rows:
            if row.process_name.casefold() == "lifeafter.exe":
                self.assertEqual(row.kind, "lifeafter_pc")
                self.assertTrue(row.verified)


if __name__ == "__main__":
    unittest.main()
