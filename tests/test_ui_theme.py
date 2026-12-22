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
from lifeafter_sync.config import RISK_ACK_VERSION, AppConfig

ROOT = Path(__file__).resolve().parent.parent


def _pump(app, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            app.update()
        except Exception:
            break
        time.sleep(0.01)


class ThemeAndGitHubTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="sync_ui18_")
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
                    "risk_ack_version": RISK_ACK_VERSION,
                    "theme": "light",
                }
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._log_path_patch.stop()
        self._config_path_patch.stop()
        self._tmp.cleanup()

    def test_light_dark_toggle_recolors_all_windows_and_persists(self) -> None:
        app = ui_module.SyncApp()
        try:
            _pump(app, 0.35)
            self.assertFalse(app._risk_gate_active)
            self.assertEqual(app.theme_name, "light")
            self.assertEqual(ui_module.C["bg"], ui_module.LIGHT_THEME["bg"])
            self.assertEqual(str(app.cget("bg")), ui_module.LIGHT_THEME["bg"])
            self.assertEqual(str(app.start_btn.cget("bg")), ui_module.LIGHT_THEME["blue"])
            self.assertEqual(str(app.theme_btn.cget("text")), "深色模式")
            self.assertEqual(
                str(app.status_dot.itemcget(app._dot_item, "fill")),
                ui_module.LIGHT_THEME["status_idle"],
            )

            app._show_settings_dialog()
            app._show_log_dialog()
            app._show_help_dialog()
            _pump(app, 0.15)
            self.assertEqual(str(app._settings_dialog.cget("bg")), ui_module.LIGHT_THEME["bg"])
            self.assertEqual(str(app.log_text.cget("bg")), ui_module.LIGHT_THEME["log_bg"])

            brush_before = winapi.get_window_class_background(app._render_guard_hwnd)
            self.assertTrue(brush_before)
            permission_light = str(app.permission_badge.cget("bg")).lower()
            permission_role = {
                value.lower(): role for role, value in ui_module.LIGHT_THEME.items()
            }[permission_light]
            app._toggle_theme()
            _pump(app, 0.2)
            dark = ui_module.DARK_THEME
            self.assertEqual(app.theme_name, "dark")
            self.assertEqual(ui_module.C["bg"], dark["bg"])
            self.assertEqual(app.cfg.theme, "dark")
            self.assertEqual(str(app.cget("bg")), dark["bg"])
            self.assertEqual(str(app.start_btn.cget("bg")), dark["blue"])
            self.assertEqual(str(app.start_btn._sync_palette["bg"]), dark["blue"])
            self.assertEqual(str(app.theme_btn.cget("text")), "浅色模式")
            self.assertEqual(str(app._settings_dialog.cget("bg")), dark["bg"])
            self.assertEqual(str(app.log_text.cget("bg")), dark["log_bg"])
            self.assertEqual(str(app.log_text.cget("selectbackground")), dark["log_select"])
            self.assertEqual(str(app.log_text.tag_cget("info", "foreground")), dark["log_fg"])
            self.assertEqual(
                str(app._ttk_style.lookup("Sync.Vertical.TScrollbar", "troughcolor")).lower(),
                dark["bg"].lower(),
            )
            self.assertEqual(
                str(app._ttk_style.lookup("SyncLog.Vertical.TScrollbar", "background")).lower(),
                dark["log_select"].lower(),
            )
            self.assertEqual(str(app.github_link.cget("fg")), dark["muted"])
            self.assertEqual(
                str(app.status_dot.itemcget(app._dot_item, "fill")), dark["status_idle"]
            )
            brush_after = winapi.get_window_class_background(app._render_guard_hwnd)
            self.assertTrue(brush_after)
            self.assertNotEqual(brush_after, brush_before)
            self.assertEqual(
                json.loads(self.settings.read_text(encoding="utf-8"))["theme"], "dark"
            )
            self.assertEqual(
                str(app.permission_badge.cget("bg")).lower(), dark[permission_role].lower()
            )
            # 切换后再新建的卡片也必须使用当前主题（默认参数不能绑定到导入时的旧颜色）。
            self.assertEqual(str(app._card(app).cget("bg")).lower(), dark["card"].lower())

            # 切换回来，确认没有旧主题残留且控件调色板同步恢复。
            app._toggle_theme()
            _pump(app, 0.15)
            self.assertEqual(app.theme_name, "light")
            self.assertEqual(str(app.start_btn.cget("bg")), ui_module.LIGHT_THEME["blue"])
            self.assertEqual(str(app.start_btn._sync_palette["bg"]), ui_module.LIGHT_THEME["blue"])
            self.assertEqual(str(app.theme_btn.cget("text")), "深色模式")
        finally:
            app._on_close()
        _pump(app, 0.05)

        # 下次启动沿用上次保存的深色主题。
        raw = json.loads(self.settings.read_text(encoding="utf-8"))
        raw["theme"] = "dark"
        self.settings.write_text(json.dumps(raw), encoding="utf-8")
        again = ui_module.SyncApp()
        try:
            _pump(again, 0.3)
            self.assertEqual(again.theme_name, "dark")
            self.assertEqual(str(again.cget("bg")), ui_module.DARK_THEME["bg"])
            self.assertEqual(str(again.start_btn.cget("bg")), ui_module.DARK_THEME["blue"])
        finally:
            again._on_close()

    def test_github_link_is_a_themed_icon_hyperlink_without_raw_url_text(self) -> None:
        app = ui_module.SyncApp()
        try:
            _pump(app, 0.3)
            label = app.github_link
            self.assertEqual(label.cget("text"), "GitHub")
            self.assertEqual(app._open_github(), "break")
            self.assertTrue(ui_module.GITHUB_URL.endswith("/SunnyMelor/LifeAfterSync"))
            self.assertNotIn("http", str(label.cget("text")))
            image_name = str(label.cget("image"))
            self.assertTrue(image_name)
            self.assertEqual(int(app.tk.call("image", "width", image_name)), 18)
            self.assertEqual(int(app.tk.call("image", "height", image_name)), 18)
            self.assertTrue(label.bind("<Button-1>"))
            self.assertTrue(label.bind("<Enter>"))
            self.assertTrue(label.bind("<Leave>"))

            with patch.object(ui_module.webbrowser, "open") as opened:
                app._open_github()
                opened.assert_called_once_with(
                    "https://github.com/SunnyMelor/LifeAfterSync"
                )

            light_image = image_name
            app._set_github_hover(True)
            self.assertEqual(str(label.cget("fg")), ui_module.LIGHT_THEME["accent_text"])
            self.assertNotEqual(str(label.cget("image")), light_image)
            app._set_github_hover(False)
            self.assertEqual(str(label.cget("fg")), ui_module.LIGHT_THEME["muted"])

            app._toggle_theme()
            _pump(app, 0.15)
            dark_image = str(label.cget("image"))
            self.assertTrue(dark_image)
            self.assertEqual(str(label.cget("fg")), ui_module.DARK_THEME["muted"])
            self.assertNotEqual(dark_image, light_image)
            self.assertEqual(int(app.tk.call("image", "width", dark_image)), 18)
        finally:
            app._on_close()
        _pump(app, 0.05)

    def test_theme_value_is_normalized(self) -> None:
        self.assertEqual(AppConfig(theme="dark").normalized().theme, "dark")
        self.assertEqual(AppConfig(theme="light").normalized().theme, "light")
        self.assertEqual(AppConfig(theme="neon").normalized().theme, "light")
        self.assertEqual(AppConfig(theme=None).normalized().theme, "light")

    def test_only_exe_launcher_remains_and_build_requests_admin(self) -> None:
        cmds = sorted(path.name for path in ROOT.glob("*.cmd"))
        self.assertEqual(cmds, [])
        build_script = (ROOT / "tools" / "build_exe.ps1").read_text(encoding="utf-8")
        self.assertIn("--uac-admin", build_script)
        self.assertIn("--add-data \"$Root\\assets;assets\"", build_script)


if __name__ == "__main__":
    unittest.main()
