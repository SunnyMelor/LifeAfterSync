from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RateProfile:
    """对一个“逻辑动作”的限频配置。

    一个“新动作”是一次按键组合开始、一次点击、一次滚轮或一个拖拽采样点。
    同时按住的多个键、以及短时间窗口内相继按下的键属于同一个按键组合，只消耗
    一次令牌；按键抬起 / 鼠标抬起是配套收尾，也不消耗令牌。
    """

    key: str
    label: str
    per_second: float
    burst: int
    min_interval: float
    chord_window: float
    drag_interval: float
    max_drag_points: int

    @property
    def summary(self) -> str:
        return (
            f"{self.per_second:g} 次/秒，突发 {self.burst}，"
            f"新动作最短间隔 {round(self.min_interval * 1000)} ms，"
            f"组合窗口 {round(self.chord_window * 1000)} ms"
        )


RATE_PROFILES: dict[str, RateProfile] = {
    "conservative": RateProfile(
        key="conservative",
        label="保守 · 3 次/秒",
        per_second=3.0,
        burst=4,
        min_interval=0.035,
        chord_window=0.18,
        drag_interval=0.15,
        max_drag_points=16,
    ),
    "balanced": RateProfile(
        key="balanced",
        label="均衡 · 5 次/秒",
        per_second=5.0,
        burst=5,
        min_interval=0.03,
        chord_window=0.16,
        drag_interval=0.10,
        max_drag_points=20,
    ),
    "smooth": RateProfile(
        key="smooth",
        label="流畅 · 8 次/秒（稳态上限）",
        per_second=8.0,
        burst=6,
        min_interval=0.02,
        chord_window=0.14,
        drag_interval=0.07,
        max_drag_points=24,
    ),
}

DEFAULT_RATE = "balanced"
MAX_ACTIONS_PER_SECOND = 8.0


def get_rate_profile(key: str) -> RateProfile:
    return RATE_PROFILES.get(key, RATE_PROFILES[DEFAULT_RATE])


class TokenBucket:
    """令牌桶 + 最小动作间隔。

    设计得比较保守：
      * 速率限制的是“动作开始”（按下、点击、滚轮刻度、采样的拖拽点），
        而不是鼠标移动的原始事件流。
      * 即使桶里还有令牌，两个动作开始之间也必须满足 min_interval。
      * 时钟由调用方传入，便于确定性测试；实际使用 monotonic 时钟。
    """

    def __init__(self, rate: float, burst: int, min_interval: float, *, now: float = 0.0) -> None:
        if rate <= 0:
            raise ValueError("rate 必须大于 0")
        if burst < 1:
            raise ValueError("burst 至少为 1")
        if min_interval < 0:
            raise ValueError("min_interval 不能为负")
        self.rate = float(rate)
        self.burst = int(burst)
        self.min_interval = float(min_interval)
        self._tokens = float(burst)
        self._last_refill = float(now)
        self._last_admit: float | None = None

    @property
    def tokens(self) -> float:
        return self._tokens

    def _refill(self, now: float) -> None:
        elapsed = now - self._last_refill
        if elapsed > 0:
            self._tokens = min(float(self.burst), self._tokens + elapsed * self.rate)
        self._last_refill = now

    def try_acquire(self, now: float) -> bool:
        if now < self._last_refill:
            # 时钟回绕不应送出额外令牌。
            self._last_refill = now
        self._refill(now)
        if self._tokens + 1e-9 < 1.0:
            return False
        if self._last_admit is not None and now - self._last_admit + 1e-9 < self.min_interval:
            return False
        self._tokens = max(0.0, self._tokens - 1.0)
        self._last_admit = now
        return True
