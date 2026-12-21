from __future__ import annotations

import unittest

from lifeafter_sync.ratelimit import (
    MAX_ACTIONS_PER_SECOND,
    RATE_PROFILES,
    TokenBucket,
    get_rate_profile,
)


class TokenBucketTests(unittest.TestCase):
    def test_burst_and_min_interval(self) -> None:
        bucket = TokenBucket(rate=5.0, burst=2, min_interval=0.12, now=0.0)
        # 初识有 burst=2 个令牌，但最短间隔仍然限制同一瞬间的连续动作。
        self.assertTrue(bucket.try_acquire(0.0))
        self.assertFalse(bucket.try_acquire(0.0))
        self.assertFalse(bucket.try_acquire(0.05))
        self.assertTrue(bucket.try_acquire(0.12))
        self.assertFalse(bucket.try_acquire(0.13))

    def test_sustained_rate_never_exceeds_profile(self) -> None:
        profile = get_rate_profile("balanced")
        bucket = TokenBucket(profile.per_second, profile.burst, profile.min_interval, now=0.0)
        admitted: list[float] = []
        now = 0.0
        for _ in range(1000):
            now = round(now + 0.01, 6)
            if bucket.try_acquire(now):
                admitted.append(now)
        duration = admitted[-1] - admitted[0]
        # 初始 burst 之外，平均速率不得超过配置值（留出数值误差）。
        self.assertLessEqual(len(admitted), profile.per_second * duration + profile.burst + 0.01)
        for a, b in zip(admitted, admitted[1:]):
            self.assertGreaterEqual(b - a + 1e-9, profile.min_interval)

    def test_clock_rollback_grants_no_extra_tokens(self) -> None:
        bucket = TokenBucket(10.0, 2, 0.05, now=100.0)
        self.assertTrue(bucket.try_acquire(100.0))
        self.assertFalse(bucket.try_acquire(1.0))  # 回调后的时间不增加令牌
        self.assertFalse(bucket.try_acquire(1.0))
        # 上次放行时刻仍是 100.0；时钟回绕期间不能靠最短间隔再次放行。
        self.assertFalse(bucket.try_acquire(100.04))
        self.assertTrue(bucket.try_acquire(100.06))

    def test_profiles_are_capped(self) -> None:
        self.assertEqual(set(RATE_PROFILES), {"conservative", "balanced", "smooth"})
        for profile in RATE_PROFILES.values():
            self.assertLessEqual(profile.per_second, MAX_ACTIONS_PER_SECOND)
            self.assertGreaterEqual(profile.min_interval, 0.02)
            self.assertLessEqual(profile.burst, 6)
            self.assertGreaterEqual(profile.chord_window, 0.10)
            self.assertGreater(profile.chord_window, profile.min_interval)
            self.assertGreaterEqual(profile.max_drag_points, 1)
        self.assertEqual(get_rate_profile("not-a-profile").key, "balanced")


if __name__ == "__main__":
    unittest.main()
