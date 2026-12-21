from __future__ import annotations

import unittest

from lifeafter_sync import winapi
from lifeafter_sync.discovery import MAX_COMPANIONS
from lifeafter_sync.engine import EngineConfig, SyncProcessor
from lifeafter_sync.events import InputEvent

from helpers import FakeBackend, FakeClock, FakeEmitter, make_window


def _setup(mode: str = "background", rate: str = "balanced", **overrides):
    clock = FakeClock(0.0)
    main = make_window("主窗", hwnd=10, width=960, height=540)
    c1 = make_window("副窗1", hwnd=20, width=480, height=270)
    c2 = make_window("副窗2", hwnd=30, width=640, height=360)
    backend = FakeBackend([20, 30])
    emitter = FakeEmitter()
    cfg_options = dict(mode=mode, rate_key=rate)
    cfg_options.update(overrides)
    config = EngineConfig(**cfg_options)
    proc = SyncProcessor(
        main, [c1, c2], config, backend=backend, clock=clock, emit=emitter
    )
    return proc, backend, clock, emitter, (main, c1, c2)


def kd(vk: int, *, repeat: bool = False, scan: int = 0x10, ext: bool = False) -> InputEvent:
    return InputEvent(kind="key_down", vk=vk, scan=scan, extended=ext, repeat=repeat)


def ku(vk: int, *, scan: int = 0x10) -> InputEvent:
    return InputEvent(kind="key_up", vk=vk, scan=scan)


def md(button: str = "left", nx: float = 0.5, ny: float = 0.5) -> InputEvent:
    return InputEvent(kind="mouse_down", button=button, nx=nx, ny=ny)


def mu(button: str = "left", nx: float = 0.5, ny: float = 0.5) -> InputEvent:
    return InputEvent(kind="mouse_up", button=button, nx=nx, ny=ny)


def mm(nx: float, ny: float) -> InputEvent:
    return InputEvent(kind="mouse_move", nx=nx, ny=ny)


def wheel(delta: int = 120, nx: float = 0.5, ny: float = 0.5) -> InputEvent:
    return InputEvent(kind="wheel", delta=delta, nx=nx, ny=ny)


class BackgroundModeTests(unittest.TestCase):
    def test_throttled_key_start_and_its_release_are_both_dropped(self) -> None:
        # 用连续的独立点击消耗突发令牌，让随后一个“新动作组”的 keydown 被限频。
        proc, backend, clock, _emit, _w = _setup(rate="conservative")
        for _ in range(4):
            proc.handle_event(md())
            proc.handle_event(mu())
            clock.advance(0.04)
        self.assertEqual(proc.snapshot()["accepted"], 4)
        proc.handle_event(kd(0x41))
        proc.handle_event(ku(0x41))
        self.assertEqual(proc.snapshot()["throttled"], 1)
        self.assertEqual(backend.calls_to("bg_key"), [])
        self.assertTrue(all(not keys for keys in backend.held_keys.values()))

        # 令牌恢复后重按，按下和抬起必须成对。
        clock.advance(0.5)
        proc.handle_event(kd(0x41))
        proc.handle_event(ku(0x41))
        downs = [c for c in backend.calls_to("bg_key", 20) if not c["is_up"]]
        ups = [c for c in backend.calls_to("bg_key", 20) if c["is_up"]]
        self.assertEqual([c["vk"] for c in downs], [0x41])
        self.assertEqual([c["vk"] for c in ups], [0x41])
        self.assertFalse(backend.held_keys[20])
        self.assertFalse(backend.held_keys[30])

    def test_keyboard_auto_repeat_events_are_ignored(self) -> None:
        proc, backend, clock, _emit, _w = _setup(rate="conservative")
        proc.handle_event(kd(0x57))
        self.assertEqual(len(backend.calls_to("bg_key")), 2)  # 两个副窗各一个 DOWN
        for _ in range(50):
            clock.advance(0.01)
            proc.handle_event(kd(0x57, repeat=True))
        self.assertEqual(len(backend.calls_to("bg_key")), 2)
        self.assertEqual(proc.snapshot()["accepted"], 1)
        self.assertEqual(proc.snapshot()["target_sent"], 2)
        self.assertTrue(all(not c["repeat"] for c in backend.calls_to("bg_key")))
        proc.handle_event(ku(0x57))
        self.assertEqual(len(backend.calls_to("bg_key")), 4)
        self.assertFalse(backend.held_keys[20])
        self.assertFalse(backend.held_keys[30])

    def test_simultaneous_keys_share_one_chord_token_and_are_both_delivered(self) -> None:
        proc, backend, clock, _emit, _w = _setup(rate="conservative")  # 最短间隔 35 ms
        proc.handle_event(kd(0x57))  # W down
        clock.advance(0.01)  # 远小于 35 ms，但 W 还按着：D 属于同一组合，立即放行
        proc.handle_event(kd(0x44))  # D down
        for hwnd in (20, 30):
            self.assertIn(0x57, backend.held_keys[hwnd])
            self.assertIn(0x44, backend.held_keys[hwnd])
        downs = [c["vk"] for c in backend.calls_to("bg_key", 20) if not c["is_up"]]
        self.assertEqual(downs, [0x57, 0x44])
        snap = proc.snapshot()
        self.assertEqual(snap["accepted"], 1)  # 同一组合只算一个动作
        self.assertEqual(snap["throttled"], 0)
        self.assertEqual(snap["target_sent"], 4)  # 2 键 × 2 副窗
        clock.advance(0.02)
        proc.handle_event(ku(0x57))
        proc.handle_event(ku(0x44))
        ups = sorted(c["vk"] for c in backend.calls_to("bg_key", 20) if c["is_up"])
        self.assertEqual(ups, [0x44, 0x57])
        self.assertTrue(all(not keys for keys in backend.held_keys.values()))

    def test_rapid_sequential_taps_within_window_share_token_but_next_gesture_costs_one(self) -> None:
        proc, backend, clock, _emit, _w = _setup(rate="conservative")  # 组合窗口 180 ms
        proc.handle_event(kd(0x41))
        clock.advance(0.02)
        proc.handle_event(ku(0x41))
        clock.advance(0.04)  # t=0.06，仍在 180 ms 续接窗口内
        proc.handle_event(kd(0x42))
        clock.advance(0.02)
        proc.handle_event(ku(0x42))
        self.assertEqual(proc.snapshot()["accepted"], 1)
        self.assertEqual(proc.snapshot()["throttled"], 0)
        downs = [c["vk"] for c in backend.calls_to("bg_key", 20) if not c["is_up"]]
        self.assertEqual(downs, [0x41, 0x42])

        clock.advance(0.30)  # t=0.38，组合窗口已过期：下一个键算新动作
        proc.handle_event(kd(0x43))
        clock.advance(0.02)
        proc.handle_event(ku(0x43))
        self.assertEqual(proc.snapshot()["accepted"], 2)
        self.assertEqual(proc.snapshot()["throttled"], 0)
        self.assertFalse(backend.held_keys[20])
        self.assertFalse(backend.held_keys[30])

    def test_chord_caps_at_four_keys_then_extra_key_is_a_new_action(self) -> None:
        proc, backend, clock, _emit, _w = _setup(rate="conservative")
        for vk in (0x57, 0x44, 0x41, 0x53):
            proc.handle_event(kd(vk))
        self.assertEqual(proc.snapshot()["accepted"], 1)
        self.assertEqual(
            len([c for c in backend.calls_to("bg_key", 20) if not c["is_up"]]), 4
        )
        clock.advance(0.05)  # 已超过最短间隔，令牌也够：第 5 个键开启新动作组
        proc.handle_event(kd(0x46))
        self.assertEqual(proc.snapshot()["accepted"], 2)
        self.assertIn(0x46, backend.held_keys[20])
        for vk in (0x57, 0x44, 0x41, 0x53, 0x46):
            proc.handle_event(ku(vk))
        self.assertTrue(all(not keys for keys in backend.held_keys.values()))

    def test_background_modifier_combo_passes_held_modifiers_to_backend_only_for_the_other_key(self) -> None:
        proc, backend, clock, _emit, _w = _setup(rate="smooth")
        ctrl = winapi.VK_LCONTROL
        proc.handle_event(kd(ctrl, scan=0x1D))
        clock.advance(0.01)
        proc.handle_event(kd(0x42, scan=0x30))  # Ctrl + B
        clock.advance(0.01)
        proc.handle_event(ku(0x42, scan=0x30))
        clock.advance(0.01)
        proc.handle_event(ku(ctrl, scan=0x1D))
        calls = backend.calls_to("bg_key", 20)
        ctrl_down = next(c for c in calls if c["vk"] == ctrl and not c["is_up"])
        b_down = next(c for c in calls if c["vk"] == 0x42 and not c["is_up"])
        b_up = next(c for c in calls if c["vk"] == 0x42 and c["is_up"])
        ctrl_up = next(c for c in calls if c["vk"] == ctrl and c["is_up"])
        self.assertEqual(ctrl_down["modifiers"], ())
        self.assertEqual(b_down["modifiers"], (ctrl,))
        self.assertEqual(b_up["modifiers"], (ctrl,))
        self.assertEqual(ctrl_up["modifiers"], ())
        self.assertEqual(proc.snapshot()["accepted"], 1)
        self.assertEqual(proc.snapshot()["throttled"], 0)
        self.assertTrue(all(not keys for keys in backend.held_keys.values()))

    def test_twelve_companions_all_receive_one_modifier_chord(self) -> None:
        self.assertGreaterEqual(MAX_COMPANIONS, 12)
        clock = FakeClock(0.0)
        main = make_window("主窗", hwnd=10, width=960, height=540)
        hwnds = list(range(20, 20 + MAX_COMPANIONS))
        companions = [
            make_window(f"副窗{i}", hwnd=hwnd, pid=1001 + i, width=960, height=540)
            for i, hwnd in enumerate(hwnds)
        ]
        backend = FakeBackend(hwnds)
        proc = SyncProcessor(
            main,
            companions,
            EngineConfig(mode="background", rate_key="smooth"),
            backend=backend,
            clock=clock,
        )
        ctrl = winapi.VK_LCONTROL
        proc.handle_event(kd(ctrl, scan=0x1D))
        clock.advance(0.01)
        proc.handle_event(kd(0x42, scan=0x30))
        clock.advance(0.01)
        proc.handle_event(ku(0x42, scan=0x30))
        clock.advance(0.01)
        proc.handle_event(ku(ctrl, scan=0x1D))
        self.assertEqual(proc.snapshot()["accepted"], 1)
        self.assertEqual(proc.snapshot()["throttled"], 0)
        self.assertEqual(proc.snapshot()["target_sent"], 4 * len(hwnds))
        for hwnd in hwnds:
            calls = backend.calls_to("bg_key", hwnd)
            self.assertEqual(len(calls), 4)
            b_calls = [c for c in calls if c["vk"] == 0x42]
            self.assertEqual(len(b_calls), 2)
            self.assertTrue(all(c["modifiers"] == (ctrl,) for c in b_calls))
            self.assertTrue(all(not held for held in backend.held_keys.values()))

    def test_mouse_click_posts_move_down_up_to_every_target(self) -> None:
        proc, backend, clock, _emit, _w = _setup()
        proc.handle_event(md("left", 0.25, 0.75))
        proc.handle_event(mu("left", 0.25, 0.75))
        for hwnd in (20, 30):
            downs = [c for c in backend.calls_to("bg_mouse_button", hwnd) if c["down"]]
            ups = [c for c in backend.calls_to("bg_mouse_button", hwnd) if not c["down"]]
            self.assertEqual(len(downs), 1)
            self.assertEqual(len(ups), 1)
            self.assertEqual(downs[0]["held"], {"left"})
            self.assertEqual(ups[0]["held"], set())
            self.assertEqual(downs[0]["nx"], 0.25)
            self.assertEqual(downs[0]["ny"], 0.75)
            self.assertFalse(backend.held_mouse[hwnd])
        self.assertEqual(proc.snapshot()["accepted"], 1)

    def test_idle_mouse_moves_are_ignored(self) -> None:
        proc, backend, _clock, _emit, _w = _setup()
        for i in range(100):
            proc.handle_event(mm(i / 100, i / 200))
        self.assertEqual(backend.calls, [])
        self.assertEqual(proc.snapshot()["accepted"], 0)

    def test_drag_is_sampled_capped_and_ended_with_up(self) -> None:
        proc, backend, clock, _emit, _w = _setup(rate="smooth")
        proc.handle_event(md("left", 0.1, 0.1))
        for i in range(200):
            clock.advance(0.01)
            proc.handle_event(mm(0.1 + i / 1000, 0.1 + i / 1000))
        proc.handle_event(mu("left", 0.3, 0.3))
        all_moves = backend.calls_to("bg_mouse_move", 20)
        moves = [call for call in all_moves if call["held"]]
        self.assertLessEqual(len(moves), proc.rate.max_drag_points + 2)
        self.assertLess(len(moves), 48)
        self.assertTrue(moves)
        # 每次拖拽移动都带左键状态
        for call in moves:
            self.assertIn("left", call["held"])
        self.assertTrue(any(c["down"] is False for c in backend.calls_to("bg_mouse_button", 20)))
        self.assertFalse(backend.held_mouse[20])
        self.assertGreater(proc.snapshot()["throttled"], 0)

    def test_rapid_clicks_respect_bucket_and_are_all_balanced(self) -> None:
        proc, backend, clock, _emit, _w = _setup()
        accepted_clicks = 0
        for _ in range(300):
            before = proc.snapshot()["accepted"]
            proc.handle_event(md())
            proc.handle_event(mu())
            accepted_clicks += proc.snapshot()["accepted"] - before
            clock.advance(0.01)
        duration = 3.0
        self.assertLessEqual(accepted_clicks, proc.rate.per_second * duration + proc.rate.burst + 1)
        self.assertLess(accepted_clicks, 30)
        downs = [c for c in backend.calls_to("bg_mouse_button", 20) if c["down"]]
        ups = [c for c in backend.calls_to("bg_mouse_button", 20) if not c["down"]]
        self.assertEqual(len(downs), accepted_clicks)
        self.assertEqual(len(ups), accepted_clicks)
        self.assertFalse(backend.held_mouse[20])
        self.assertFalse(backend.held_keys[20])

    def test_wheel_respects_rate_limit_and_toggle(self) -> None:
        proc, backend, clock, _emit, _w = _setup(sync_wheel=False)
        proc.handle_event(wheel())
        self.assertFalse(backend.calls_to("bg_wheel"))
        proc, backend, clock, _emit, _w = _setup(rate="conservative")
        for _ in range(20):
            proc.handle_event(wheel(delta=120))
            clock.advance(0.02)
        calls = backend.calls_to("bg_wheel")
        self.assertTrue(calls)
        self.assertLessEqual(len(calls), 2 * (proc.rate.per_second * 0.4 + proc.rate.burst))
        self.assertTrue(all(c["delta"] == 120 for c in calls))

    def test_toggles_disable_keyboard_and_mouse(self) -> None:
        proc, backend, _clock, _emit, _w = _setup(sync_keyboard=False, sync_mouse=False)
        proc.handle_event(kd(0x41))
        proc.handle_event(ku(0x41))
        proc.handle_event(md())
        proc.handle_event(mu())
        proc.handle_event(mm(0.5, 0.5))
        self.assertEqual([c for c in backend.calls if c["method"].startswith("bg_")], [])

    def test_release_all_clears_held_key_and_mouse_buttons(self) -> None:
        proc, backend, clock, _emit, _w = _setup()
        proc.handle_event(kd(0x57))
        clock.advance(0.2)
        proc.handle_event(md("left", 0.4, 0.4))
        self.assertIn(0x57, backend.held_keys[20])
        self.assertIn("left", backend.held_mouse[20])
        proc.release_all()
        self.assertFalse(backend.held_keys[20])
        self.assertFalse(backend.held_mouse[20])
        self.assertFalse(backend.held_keys[30])
        self.assertFalse(backend.held_mouse[30])
        # 幂等：再次清理不会重复投递
        count_before = len(backend.calls)
        proc.release_all()
        self.assertEqual(len(backend.calls), count_before)

    def test_main_inactive_releases_keys(self) -> None:
        proc, backend, _clock, _emit, _w = _setup()
        proc.handle_event(kd(0x41))
        self.assertIn(0x41, backend.held_keys[20])
        proc.notify_main_inactive()
        self.assertFalse(backend.held_keys[20])
        self.assertFalse(backend.held_keys[30])

    def test_partial_target_failure_logs_once_and_still_serves_other_target(self) -> None:
        # 先创建再替换 fail 配置
        proc, backend, clock, emitter, _w = _setup()
        backend.fail["bg_key"] = {30}
        proc.handle_event(kd(0x41))
        proc.handle_event(ku(0x41))
        down_calls = [c for c in backend.calls_to("bg_key", 20) if not c["is_up"]]
        up_calls = [c for c in backend.calls_to("bg_key", 20) if c["is_up"]]
        self.assertEqual([c["vk"] for c in down_calls], [0x41])
        self.assertEqual([c["vk"] for c in up_calls], [0x41])
        self.assertEqual(len(emitter.items), 1)
        self.assertEqual(emitter.items[0][0], "warn")
        for _ in range(4):
            clock.advance(0.3)
            proc.handle_event(kd(0x42))
            proc.handle_event(ku(0x42))
        self.assertEqual(len([x for x in emitter.items if x[0] == "warn"]), 1)
        self.assertFalse(backend.held_keys[20])
        self.assertFalse(backend.held_keys[30])


class ForegroundModeTests(unittest.TestCase):
    def test_click_is_sent_only_after_clean_release(self) -> None:
        proc, backend, clock, _emit, _w = _setup(mode="foreground")
        proc.handle_event(md("left", 0.25, 0.25))
        proc.handle_event(mu("left", 0.25, 0.25))
        self.assertEqual(len(backend.calls_to("fg_click")), 2)
        self.assertEqual(backend.calls_to("fg_click")[0]["nx"], 0.25)
        self.assertEqual(proc.snapshot()["accepted"], 1)
        self.assertEqual([c for c in backend.calls if c["method"].startswith("bg_mouse")], [])
        self.assertTrue(all(not keys for keys in backend.held_mouse.values()))

    def test_drag_is_not_sent_in_foreground_mode(self) -> None:
        proc, backend, _clock, _emit, _w = _setup(mode="foreground")
        proc.handle_event(md("left", 0.1, 0.1))
        proc.handle_event(mm(0.5, 0.5))  # 远超 6 px
        proc.handle_event(mu("left", 0.5, 0.5))
        self.assertEqual(backend.calls_to("fg_click"), [])
        self.assertEqual(proc.snapshot()["unsupported_drags"], 1)
        self.assertEqual(proc.snapshot()["accepted"], 0)
        self.assertTrue(all(not keys for keys in backend.held_mouse.values()))

    def test_fg_key_down_is_buffered_and_replayed_as_one_short_tap_on_key_up(self) -> None:
        proc, backend, clock, _emit, _w = _setup(mode="foreground")
        proc.handle_event(kd(0x41))
        # 主窗里的 keydown 只进入待短按缓冲；此时绝不切换焦点或向副窗发 DOWN。
        self.assertEqual(backend.calls_to("fg_tap"), [])
        self.assertEqual(backend.calls_to("fg_key"), [])
        self.assertEqual(backend.calls_to("bg_key"), [])
        clock.advance(0.25)
        proc.handle_event(kd(0x41, repeat=True))
        self.assertEqual(backend.calls_to("fg_tap"), [])
        proc.handle_event(ku(0x41))
        calls = backend.calls_to("fg_tap", 20)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["vk"], 0x41)
        self.assertEqual(len(backend.calls_to("fg_tap")), 2)
        self.assertTrue(all(c["vk"] == 0x41 for c in backend.calls_to("fg_tap")))
        self.assertEqual(backend.calls_to("fg_key"), [])
        self.assertFalse(backend.held_keys[20])
        self.assertFalse(backend.held_keys[30])
        self.assertEqual(len(backend.calls_to("bg_key")), 0)
        self.assertEqual(proc.snapshot()["accepted"], 1)
        self.assertEqual(proc.snapshot()["target_sent"], 2)

    def test_failed_fg_tap_counts_target_failure_without_retrying(self) -> None:
        proc, backend, _clock, _emit, _w = _setup(mode="foreground")
        backend.fail["fg_tap"] = {30}
        proc.handle_event(kd(0x41))
        proc.handle_event(ku(0x41))
        self.assertEqual(len(backend.calls_to("fg_tap", 30)), 1)
        self.assertEqual(len(backend.calls_to("fg_tap")), 2)
        self.assertFalse(backend.held_keys[20])
        self.assertFalse(backend.held_keys[30])
        self.assertEqual(proc.snapshot()["target_failed"], 1)
        self.assertEqual(proc.snapshot()["target_sent"], 1)
        self.assertEqual(proc.snapshot()["accepted"], 1)

    def test_fg_long_hold_and_multi_key_combos_are_not_sent(self) -> None:
        # 长按超过 550 ms：主窗自己处理，但前台模式不向副窗重放半截按键。
        proc, backend, clock, _emit, _w = _setup(mode="foreground")
        proc.handle_event(kd(0x41))
        clock.advance(0.60)
        proc.handle_event(ku(0x41))
        self.assertEqual(backend.calls_to("fg_tap"), [])
        self.assertEqual(proc.snapshot()["unsupported_keys"], 1)
        self.assertEqual(proc.snapshot()["accepted"], 0)
        self.assertTrue(all(not keys for keys in backend.held_keys.values()))

        # 同时按住第二个键（组合/滚键）：整批取消，绝不产生不完整的同步。
        clock.advance(0.5)
        proc.handle_event(kd(0x42))
        clock.advance(0.05)
        proc.handle_event(kd(0x43))
        clock.advance(0.05)
        proc.handle_event(ku(0x42))
        proc.handle_event(ku(0x43))
        self.assertEqual(backend.calls_to("fg_tap"), [])
        self.assertEqual(proc.snapshot()["unsupported_keys"], 2)
        self.assertEqual(proc.snapshot()["accepted"], 0)

    def test_release_all_drops_pending_fg_taps_and_clicks_without_sending(self) -> None:
        proc, backend, clock, _emit, _w = _setup(mode="foreground")
        proc.handle_event(kd(0x41))
        clock.advance(0.2)
        proc.handle_event(md("left", 0.2, 0.2))
        proc.release_all()
        # 前台模式从未向副窗发出 DOWN，所以停止收尾不应该再切换焦点发任何东西。
        self.assertEqual(backend.calls, [])
        proc.handle_event(ku(0x41))
        proc.handle_event(mu("left", 0.2, 0.2))
        self.assertEqual(backend.calls, [])
        self.assertTrue(all(not keys for keys in backend.held_keys.values()))
        self.assertTrue(all(not buttons for buttons in backend.held_mouse.values()))

    def test_wheel_in_foreground_uses_fg_wheel(self) -> None:
        proc, backend, _clock, _emit, _w = _setup(mode="foreground")
        proc.handle_event(wheel(120, 0.25, 0.5))
        self.assertEqual(len(backend.calls_to("fg_wheel")), 2)
        self.assertEqual(proc.snapshot()["accepted"], 1)
        self.assertEqual(backend.calls_to("bg_wheel"), [])

    def test_focus_grace_window(self) -> None:
        proc, _backend, clock, _emit, _w = _setup(mode="foreground")
        self.assertFalse(proc.is_focus_grace_active())
        proc.handle_event(md("left", 0.1, 0.1))
        proc.handle_event(mu("left", 0.1, 0.1))
        self.assertTrue(proc.is_focus_grace_active())
        clock.advance(0.16)
        self.assertFalse(proc.is_focus_grace_active())


if __name__ == "__main__":
    unittest.main()
