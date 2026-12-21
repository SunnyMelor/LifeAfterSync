from __future__ import annotations

import unittest
from dataclasses import replace

from lifeafter_sync.discovery import MAX_COMPANIONS
from lifeafter_sync.ui import select_all_companion_hwnds

from helpers import make_window


class SelectAllCompanionsTests(unittest.TestCase):
    def test_selects_all_verified_selectable_windows_except_main_and_keeps_existing(self) -> None:
        main = make_window("主窗", hwnd=10)
        a = make_window("副窗 A", hwnd=20, pid=1001)
        b = make_window("副窗 B", hwnd=30, pid=1002)
        c = make_window("副窗 C", hwnd=40, pid=1003)
        pending = replace(make_window("待确认", hwnd=50), verified=False)
        minimized = replace(make_window("最小化", hwnd=60), minimized=True)
        windows = [main, a, b, c, pending, minimized]

        selected, added, skipped = select_all_companion_hwnds(
            windows, main.hwnd, {main.hwnd, b.hwnd}, MAX_COMPANIONS
        )

        self.assertEqual(selected, {a.hwnd, b.hwnd, c.hwnd})
        self.assertEqual(added, 2)
        self.assertEqual(skipped, 0)

    def test_limit_selects_only_remaining_slots_and_reports_overflow(self) -> None:
        main = make_window("主窗", hwnd=10)
        companions = [make_window(f"副窗{i}", hwnd=100 + i, pid=1001 + i) for i in range(14)]
        windows = [main, *companions]

        selected, added, skipped = select_all_companion_hwnds(
            windows, main.hwnd, set(), MAX_COMPANIONS
        )

        self.assertEqual(len(selected), MAX_COMPANIONS)
        self.assertEqual(selected, {w.hwnd for w in companions[:MAX_COMPANIONS]})
        self.assertEqual(added, MAX_COMPANIONS)
        self.assertEqual(skipped, 14 - MAX_COMPANIONS)
        self.assertNotIn(main.hwnd, selected)

    def test_without_main_selects_candidates_and_is_idempotent(self) -> None:
        a = make_window("A", hwnd=20, pid=1001)
        b = make_window("B", hwnd=30, pid=1002)
        windows = [a, b]

        selected, added, skipped = select_all_companion_hwnds(
            windows, None, set(), MAX_COMPANIONS
        )
        self.assertEqual(selected, {a.hwnd, b.hwnd})
        self.assertEqual(added, 2)
        self.assertEqual(skipped, 0)

        again, added_again, skipped_again = select_all_companion_hwnds(
            windows, None, selected, MAX_COMPANIONS
        )
        self.assertEqual(again, selected)
        self.assertEqual(added_again, 0)
        self.assertEqual(skipped_again, 0)

    def test_when_already_full_adds_nothing_and_counts_remaining(self) -> None:
        main = make_window("主窗", hwnd=10)
        companions = [make_window(f"副窗{i}", hwnd=100 + i, pid=1001 + i) for i in range(3)]
        selected, added, skipped = select_all_companion_hwnds(
            [main, *companions], main.hwnd, {companions[0].hwnd}, limit=1
        )
        self.assertEqual(selected, {companions[0].hwnd})
        self.assertEqual(added, 0)
        self.assertEqual(skipped, 2)


if __name__ == "__main__":
    unittest.main()

