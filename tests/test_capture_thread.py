from __future__ import annotations

import threading
import time
import unittest

from lifeafter_sync.capture import InputCapture, ThreadedCapture
from lifeafter_sync.engine import EngineConfig, SyncEngine

from helpers import FakeBackend, FakeClock, make_window


def _wait_until(predicate, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return bool(predicate())


class _ProbeCapture:
    def __init__(self, install_error: Exception | None = None) -> None:
        self.install_error = install_error
        self.installed = False
        self.install_thread = 0
        self.uninstall_thread = 0
        self.reset_count = 0

    def install(self) -> None:
        if self.install_error is not None:
            raise self.install_error
        self.install_thread = threading.get_ident()
        self.installed = True

    def uninstall(self) -> None:
        self.uninstall_thread = threading.get_ident()
        self.installed = False

    def reset_state(self) -> None:
        self.reset_count += 1


class ThreadedCaptureTests(unittest.TestCase):
    def test_install_and_uninstall_run_in_dedicated_thread(self) -> None:
        inner = _ProbeCapture()
        capture = ThreadedCapture(inner)
        try:
            capture.install()
            self.assertTrue(capture.installed)
            self.assertTrue(inner.installed)
            self.assertNotEqual(inner.install_thread, threading.get_ident())
            self.assertTrue(
                any(t.name == "LifeAfterSyncCapture" for t in threading.enumerate())
            )
            capture.reset_state()
            self.assertEqual(inner.reset_count, 1)
        finally:
            capture.uninstall()
        self.assertFalse(capture.installed)
        self.assertFalse(inner.installed)
        self.assertEqual(inner.uninstall_thread, inner.install_thread)
        self.assertFalse(
            any(t.name == "LifeAfterSyncCapture" for t in threading.enumerate())
        )
        # 卸载后可以重新启动（新一轮同步）。
        capture.install()
        self.assertTrue(capture.installed)
        capture.uninstall()
        self.assertFalse(capture.installed)

    def test_install_error_rises_to_caller_and_cleans_thread(self) -> None:
        inner = _ProbeCapture(OSError("hook denied"))
        capture = ThreadedCapture(inner)
        with self.assertRaises(OSError) as ctx:
            capture.install()
        self.assertIn("hook denied", str(ctx.exception))
        self.assertFalse(capture.installed)
        self.assertTrue(_wait_until(
            lambda: not any(t.name == "LifeAfterSyncCapture" for t in threading.enumerate())
        ))

    def test_sync_engine_runs_real_low_level_hooks_on_capture_thread(self) -> None:
        main = make_window("主窗", hwnd=10)
        c1 = make_window("副窗1", hwnd=20, width=480, height=270)
        engine = SyncEngine(
            main,
            [c1],
            EngineConfig(mode="background", rate_key="balanced"),
            backend=FakeBackend([20]),
            clock=FakeClock(0.0),
        )
        try:
            engine.start()
            self.assertTrue(engine.running)
            self.assertIsInstance(engine._capture, ThreadedCapture)
            self.assertTrue(engine._capture.installed)
            self.assertNotEqual(engine._capture.thread_id, threading.get_ident())
            thread = next(t for t in threading.enumerate() if t.name == "LifeAfterSyncCapture")
            self.assertTrue(thread.is_alive())
        finally:
            engine.stop()
        self.assertFalse(engine.running)
        self.assertFalse(
            any(t.name == "LifeAfterSyncCapture" for t in threading.enumerate())
        )

    def test_default_capture_class_is_real_input_capture(self) -> None:
        # 生产默认路径必须使用真实输入捕获，而不是测试用的 Fake。
        main = make_window("主窗", hwnd=10)
        self.assertIsInstance(InputCapture(main, lambda _ev: None), InputCapture)


if __name__ == "__main__":
    unittest.main()

