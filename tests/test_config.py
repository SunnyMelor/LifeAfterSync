from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from lifeafter_sync.config import RISK_ACK_VERSION, AppConfig


class ConfigTests(unittest.TestCase):
    def test_round_trip_and_partial_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "settings.json"
            cfg = AppConfig(
                mode="foreground",
                rate="conservative",
                sync_keyboard=False,
                sync_mouse=True,
                sync_wheel=False,
                geometry="1160x880+700+270",
            )
            cfg.save(path)
            loaded = AppConfig.load(path)
            self.assertEqual(loaded, cfg)
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["mode"], "foreground")
            self.assertNotIn("password", raw)

    def test_missing_or_corrupt_file_returns_safe_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "settings.json"
            self.assertEqual(AppConfig.load(path), AppConfig())
            path.write_text("{not-json", encoding="utf-8")
            self.assertEqual(AppConfig.load(path), AppConfig())
            path.write_text("[]", encoding="utf-8")
            self.assertEqual(AppConfig.load(path), AppConfig())

    def test_invalid_field_values_are_normalized(self) -> None:
        cfg = AppConfig(
            mode="something",
            rate="100-per-second",
            geometry="200x200; import os",
            sync_keyboard=0,
            sync_mouse="",
            sync_wheel=1,
        ).normalized()
        self.assertEqual(cfg.mode, "background")
        self.assertEqual(cfg.rate, "balanced")
        self.assertEqual(cfg.geometry, "")
        self.assertFalse(cfg.sync_keyboard)
        self.assertFalse(cfg.sync_mouse)
        self.assertTrue(cfg.sync_wheel)
        self.assertEqual(AppConfig(geometry="1160x880+700+270").normalized().geometry, "1160x880+700+270")

    def test_save_is_atomic_and_leaves_no_tmp(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "nested" / "settings.json"
            AppConfig(rate="smooth").save(path)
            self.assertTrue(path.exists())
            self.assertFalse(path.with_suffix(".json.tmp").exists())
            self.assertEqual(AppConfig.load(path).rate, "smooth")

    def test_existing_settings_without_risk_consent_need_acknowledgement(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "settings.json"
            path.write_text('{"mode": "background", "rate": "smooth"}', encoding="utf-8")
            self.assertEqual(AppConfig.load(path).risk_ack_version, 0)

            accepted = AppConfig(risk_ack_version=RISK_ACK_VERSION)
            accepted.save(path)
            self.assertEqual(AppConfig.load(path).risk_ack_version, RISK_ACK_VERSION)
            self.assertEqual(
                json.loads(path.read_text(encoding="utf-8"))["risk_ack_version"],
                RISK_ACK_VERSION,
            )

    def test_invalid_risk_ack_values_are_clamped(self) -> None:
        self.assertEqual(AppConfig(risk_ack_version=True).normalized().risk_ack_version, 0)
        self.assertEqual(AppConfig(risk_ack_version="nope").normalized().risk_ack_version, 0)
        self.assertEqual(AppConfig(risk_ack_version=-3).normalized().risk_ack_version, 0)
        self.assertEqual(AppConfig(risk_ack_version=999).normalized().risk_ack_version, 1)


if __name__ == "__main__":
    unittest.main()
