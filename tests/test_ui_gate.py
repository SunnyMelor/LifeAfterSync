from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from lifeafter_sync import winapi

winapi.enable_dpi_awareness()
import lifeafter_sync.config as config_module
import lifeafter_sync.ui as ui_module

from lifeafter_sync.config import RISK_ACK_VERSION


def _pump(app, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            app.update()
        except Exception:
            break
        time.sleep(0.01)


class RiskGateAndRenderTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="sync_ui17_")
        self.tmp = Path(self._tmp.name)
        self.settings = self.tmp / "settings.json"
        self._config_path_patch = patch.object(
            config_module, "config_path", lambda: self.settings
        )
        self._log_path_patch = patch.object(
            ui_module, "log_path", lambda: self.tmp / "logs" / "sync.log"
        )
        self._config_path_patch.start()
        self._log_path_patch.start()
        self.settings.write_text(
            json.dumps(
                {
                    "mode": "background",
                    "rate": "smooth",
                    "sync_keyboard": True,
                    "sync_mouse": True,
                    "sync_wheel": True,
                    "geometry": "1020x760+40+30",
                }
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._log_path_patch.stop()
        self._config_path_patch.stop()
        self._tmp.cleanup()

    def test_first_run_risk_gate_requires_five_seconds_and_persists_consent(self) -> None:
        app = ui_module.SyncApp()
        try:
            _pump(app, 0.45)
            self.assertTrue(app._risk_gate_active)
            self.assertIsNotNone(app._risk_dialog)
            self.assertTrue(app._risk_dialog.winfo_exists())
            self.assertEqual(str(app._risk_accept_btn.cget("state")), "disabled")
            self.assertGreater(app._risk_deadline - time.monotonic(), 3.5)
            self.assertLessEqual(app._risk_deadline - time.monotonic(), 5.0)
            self.assertEqual(ui_module.RISK_DWELL_SECONDS, 5.0)
            self.assertTrue(bool(int(app.attributes("-disabled"))))

            # 未到 5 秒时即使直接调用接受方法也必须无效。
            app._accept_risk_gate()
            self.assertTrue(app._risk_gate_active)
            self.assertEqual(app.cfg.risk_ack_version, 0)

            # 模拟倒计时结束：按钮才可用，接受后写入配置并关闭欢迎层。
            app._risk_deadline = time.monotonic() - 0.01
            app._update_risk_countdown()
            self.assertEqual(str(app._risk_accept_btn.cget("state")), "normal")
            app._accept_risk_gate()
            self.assertFalse(app._risk_gate_active)
            self.assertIsNone(app._risk_dialog)
            self.assertEqual(app.cfg.risk_ack_version, RISK_ACK_VERSION)
            self.assertFalse(bool(int(app.attributes("-disabled"))))
            saved = json.loads(self.settings.read_text(encoding="utf-8"))
            self.assertEqual(saved["risk_ack_version"], RISK_ACK_VERSION)
        finally:
            app._on_close()
        _pump(app, 0.05)

        again = ui_module.SyncApp()
        try:
            _pump(again, 0.4)
            self.assertFalse(again._risk_gate_active)
            self.assertIsNone(again._risk_dialog)
            self.assertEqual(again.cfg.risk_ack_version, RISK_ACK_VERSION)
        finally:
            again._on_close()

    def test_render_guard_sets_light_class_brush_and_keepalive_repaints_only_in_background(self) -> None:
        self.settings.write_text(
            json.dumps(
                {
                    "mode": "background",
                    "rate": "smooth",
                    "sync_keyboard": True,
                    "sync_mouse": True,
                    "sync_wheel": True,
                    "risk_ack_version": RISK_ACK_VERSION,
                }
            ),
            encoding="utf-8",
        )
        app = ui_module.SyncApp()
        calls: list[int] = []
        try:
            _pump(app, 0.35)
            hwnd = app._render_guard_hwnd
            self.assertTrue(hwnd)
            self.assertNotEqual(winapi.get_window_class_background(hwnd), 0)
            self.assertEqual(ui_module.RENDER_KEEPALIVE_MS, 120)

            if app._render_keepalive_job is not None:
                app.after_cancel(app._render_keepalive_job)
                app._render_keepalive_job = None
            with patch.object(ui_module.winapi, "redraw_window_now", side_effect=lambda h: calls.append(h) or True):
                with patch.object(ui_module.winapi, "foreground_root_window", return_value=0x123456):
                    app._render_keepalive()
                self.assertIn(hwnd, calls)
                before = len(calls)
                if app._render_keepalive_job is not None:
                    app.after_cancel(app._render_keepalive_job)
                    app._render_keepalive_job = None
                with patch.object(ui_module.winapi, "foreground_root_window", return_value=hwnd):
                    app._render_keepalive()
                self.assertEqual(len(calls), before)
            self.assertTrue(self.settings.exists())
        finally:
            app._on_close()
        _pump(app, 0.05)


if __name__ == "__main__":
    unittest.main()
