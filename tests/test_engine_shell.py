from __future__ import annotations

import threading
import time
import unittest

from lifeafter_sync.engine import EngineConfig, SyncEngine
from lifeafter_sync.events import InputEvent

from helpers import FakeBackend, FakeClock, make_window


def _wait_until(predicate, timeout: float = 2.5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return bool(predicate())


class FakeCapture:
    next_install_error: Exception | None = None

    def __init__(self, main, on_event, **kwargs) -> None:
        self.main = main
        self.on_event = on_event
        self.kwargs = kwargs
        self.installed = False
        self.uninstalled = False
        self.reset_count = 0
        self.install_error: Exception | None = FakeCapture.next_install_error
        FakeCapture.next_install_error = None
        self.last = None

    def install(self) -> None:
        if self.install_error is not None:
            raise self.install_error
        self.installed = True

    def uninstall(self) -> None:
        self.installed = False
        self.uninstalled = True

    def reset_state(self) -> None:
        self.reset_count += 1

    def fire(self, event: InputEvent) -> None:
        self.last = event
        self.on_event(event)


def _kd(vk: int) -> InputEvent:
    return InputEvent(kind="key_down", vk=vk, scan=0x10)


def _ku(vk: int) -> InputEvent:
    return InputEvent(kind="key_up", vk=vk, scan=0x10)


class EngineShellTests(unittest.TestCase):
    def _make(self, backend=None, clock=None):
        main = make_window("主窗", hwnd=10)
        c1 = make_window("副窗1", hwnd=20, width=480, height=270)
        c2 = make_window("副窗2", hwnd=30, width=640, height=360)
        backend = backend or FakeBackend([20, 30])
        clock = clock or FakeClock(0.0)
        holder: dict = {}

        def factory(*args, **kwargs):
            capture = FakeCapture(*args, **kwargs)
            holder["capture"] = capture
            return capture

        engine = SyncEngine(
            main,
            [c1, c2],
            EngineConfig(mode="background", rate_key="balanced"),
            backend=backend,
            clock=clock,
            capture_factory=factory,
        )
        holder["backend"] = backend
        holder["clock"] = clock
        holder["engine"] = engine
        return engine, holder

    def test_worker_queue_capture_lifecycle_and_idempotent_stop(self) -> None:
        engine, h = self._make()
        backend: FakeBackend = h["backend"]
        clock: FakeClock = h["clock"]
        engine.start()
        capture: FakeCapture = h["capture"]
        self.assertTrue(engine.running)
        self.assertTrue(capture.installed)
        self.assertFalse(capture.uninstalled)
        # 生产默认忽略注入来源；只有在测试中显式 allow_injected=True 才放开。
        self.assertFalse(capture.kwargs["allow_injected"])

        capture.fire(_kd(0x41))
        capture.fire(_ku(0x41))
        self.assertTrue(
            _wait_until(
                lambda: len(backend.calls_to("bg_key")) == 4
                and engine.snapshot()["accepted"] == 1
            )
        )
        self.assertTrue(all(not held for held in backend.held_keys.values()))
        self.assertEqual(engine.snapshot()["accepted"], 1)

        # 失焦通知走同一个队列：应把仍按住的键补发 KEYUP。
        clock.advance(0.30)
        capture.fire(_kd(0x42))
        self.assertTrue(_wait_until(lambda: 0x42 in backend.held_keys[20]))
        engine.notify_main_inactive()
        self.assertTrue(_wait_until(lambda: not backend.held_keys[20]))
        self.assertFalse(backend.held_keys[30])
        engine.reset_capture_state()
        self.assertEqual(capture.reset_count, 1)

        # 停止必须卸载监听、结束工作线程且可重复调用。
        engine.stop()
        self.assertTrue(_wait_until(lambda: not engine.running))
        self.assertTrue(capture.uninstalled)
        self.assertFalse(capture.installed)
        calls_before = len(backend.calls)
        capture.fire(_kd(0x43))
        time.sleep(0.05)
        self.assertEqual(len(backend.calls), calls_before)
        engine.stop()
        self.assertFalse(engine.running)
        # 没有残留的非 daemon 线程；当前线程也不是后台线程。
        self.assertTrue(all(not t.name.startswith("LifeAfterSyncWorker") for t in threading.enumerate()))

    def test_capture_install_failure_is_reported_and_leaves_engine_usable(self) -> None:
        engine, h = self._make()
        FakeCapture.next_install_error = OSError("hook denied")
        with self.assertRaises(OSError):
            engine.start()
        capture: FakeCapture = h["capture"]
        self.assertTrue(capture.install_error is not None)
        self.assertFalse(engine.running)
        engine.stop()  # 不应抛异常
        self.assertFalse(engine.running)

    def test_worker_exception_stops_engine_and_releases_held_state(self) -> None:
        class BoomBackend(FakeBackend):
            def __init__(self) -> None:
                super().__init__([20, 30])
                self.boom = True

            def bg_key(self, target, **kwargs):
                if self.boom and not kwargs.get("is_up"):
                    self.boom = False
                    raise RuntimeError("boom")
                return super().bg_key(target, **kwargs)

        engine, h = self._make(backend=BoomBackend())
        engine.start()
        capture: FakeCapture = h["capture"]
        capture.fire(_kd(0x41))
        self.assertTrue(_wait_until(lambda: not engine.running))
        self.assertIn("boom", engine.worker_error)
        logs = engine.drain_messages()
        self.assertTrue(any(level == "error" and "同步引擎内部错误" in text for level, text in logs))
        engine.stop()
        self.assertFalse(engine.running)
        self.assertTrue(capture.uninstalled)


if __name__ == "__main__":
    unittest.main()
