from __future__ import annotations

import os
from dataclasses import dataclass, replace

from . import winapi


GAME_MARKERS = ("明日之后", "明日之後", "lifeafter", "com.netease.mrzh")

# 这些进程里即使窗口标题出现了“明日之后”（例如聊天、网页、文档），也不应被
# 当作游戏窗口。本程序自己的 Tk 窗口还会通过 PID 排除。
NON_GAME_HOST_PROCESSES = {
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "brave.exe",
    "opera.exe",
    "iexplore.exe",
    "explorer.exe",
    "code.exe",
    "devenv.exe",
    "windowsterminal.exe",
    "powershell.exe",
    "pwsh.exe",
    "cmd.exe",
    "conhost.exe",
    "notepad.exe",
    "notepad++.exe",
    "winword.exe",
    "excel.exe",
    "powerpnt.exe",
    "acrord32.exe",
    "deepseek harness.exe",
    "wechat.exe",
    "weixin.exe",
    "qq.exe",
    "tim.exe",
    "dingtalk.exe",
    "feishu.exe",
    "telegram.exe",
    "discord.exe",
    "taskmgr.exe",
    "systemsettings.exe",
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "shellexperiencehost.exe",
}

NON_GAME_HOST_CLASSES = {
    "Chrome_WidgetWin_1",
    "Chrome_WidgetWin_0",
    "MozillaWindowClass",
    "CabinetWClass",
    "Shell_TrayWnd",
    "Progman",
    "WorkerW",
    "Notepad",
    "ConsoleWindowClass",
}

EMULATOR_LABELS = {
    "lifeafter_pc": "明日之后 PC 客户端",
    "ldplayer": "雷电模拟器",
    "mumu": "MuMu 模拟器",
    "nox": "夜神模拟器",
    "memu": "逍遥模拟器",
    "bluestacks": "BlueStacks",
    "mocklab": "安全测试窗口",
}

_KIND_ORDER = {
    "lifeafter_pc": 0,
    "ldplayer": 1,
    "mumu": 2,
    "nox": 3,
    "memu": 4,
    "bluestacks": 5,
    "window": 6,
    "mocklab": 7,
}

MIN_SURFACE_WIDTH = 160
MIN_SURFACE_HEIGHT = 90
MAX_ASPECT_TOLERANCE = 0.01
# 用户最多同时同步的副窗数。v1.4 起从 4 提高到 12；每个副窗仍按同样的顺序
# 逐条 PostMessage，单窗口的稳态动作频率上限不变。
MAX_COMPANIONS = 12


@dataclass(frozen=True)
class Classification:
    kind: str
    source: str
    verified: bool
    verification: str  # process / title / manual / unverified / lab


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    surface_hwnd: int
    pid: int
    title: str
    class_name: str
    process_name: str
    kind: str
    source: str
    verified: bool
    verification: str
    client_w: int
    client_h: int
    origin_x: int
    origin_y: int
    minimized: bool
    surface_class: str = ""
    surface_title: str = ""
    integrity: int | None = None

    @property
    def aspect(self) -> float:
        if self.client_w <= 0 or self.client_h <= 0:
            return 0.0
        return self.client_w / self.client_h

    @property
    def selectable(self) -> bool:
        return (
            not self.minimized
            and self.client_w >= MIN_SURFACE_WIDTH
            and self.client_h >= MIN_SURFACE_HEIGHT
        )

    @property
    def size_text(self) -> str:
        if self.minimized or self.client_w <= 0 or self.client_h <= 0:
            return "已最小化"
        return f"{self.client_w}×{self.client_h}"

    @property
    def badge_text(self) -> str:
        if self.kind == "mocklab":
            return "安全测试窗口 · 不含游戏"
        if not self.verified:
            return "待人工确认 · 标题未含游戏名"
        if self.verification == "manual":
            return "人工确认 · 仅本次运行有效"
        if self.verification == "process":
            return "自动识别 · 客户端进程"
        if self.verification == "title":
            return "自动识别 · 游戏标题"
        if self.verification == "lab":
            return "自动识别 · 测试窗口"
        return "已确认"

    def with_manual_confirmation(self) -> "WindowInfo":
        return replace(
            self,
            verified=True,
            verification="manual",
            source=f"{self.source} · 人工确认",
        )

    @property
    def fingerprint(self) -> tuple:
        return (
            self.hwnd,
            self.pid,
            self.title,
            self.client_w,
            self.client_h,
            self.verified,
            self.minimized,
        )


def _emulator_from_text(title_l: str, class_l: str, process_l: str) -> tuple[str, str] | None:
    if (
        process_l.startswith(("dnplayer", "ldplayer", "ld9"))
        or "雷电模拟器" in title_l
        or "ldplayer" in title_l
        or class_l == "ldplayermainframe"
    ):
        return "ldplayer", EMULATOR_LABELS["ldplayer"]
    if (
        process_l.startswith(("mumu", "nemu"))
        or "mumu模拟器" in title_l
        or "mumu安卓设备" in title_l
        or "mumuplayer" in title_l
        or "mumu" in class_l
        or "nemuwin" in class_l
    ):
        return "mumu", EMULATOR_LABELS["mumu"]
    if process_l.startswith("nox") or "noxplayer" in title_l or "夜神模拟器" in title_l:
        return "nox", EMULATOR_LABELS["nox"]
    if process_l.startswith("memu") or "逍遥模拟器" in title_l:
        return "memu", EMULATOR_LABELS["memu"]
    if process_l.startswith("hd-player") or "bluestacks" in title_l or "蓝叠" in title_l:
        return "bluestacks", EMULATOR_LABELS["bluestacks"]
    return None


def classify_window(title: str, class_name: str, process_name: str) -> Classification | None:
    """仅凭窗口元数据对窗口做保守分类；不读取游戏画面、内存或网络。

    自动确认的路径：
      * lifeafter.exe / G66Win32Window：官方 PC 客户端；
      * 安全测试窗口类 SyncLabWindow；
      * 非浏览器/办公/聊天宿主窗口，且标题含“明日之后 / 明日之後 / LifeAfter”；
      * 模拟器窗口且标题已包含游戏名。
    只有“模拟器进程/标题但外层标题没有游戏名”的情况需要人工确认一次。
    """
    title_l = (title or "").casefold()
    class_l = (class_name or "").casefold()
    process_l = (process_name or "").casefold()

    if class_name == "SyncLabWindow":
        return Classification("mocklab", "安全测试窗口", True, "lab")
    if class_l in {c.casefold() for c in NON_GAME_HOST_CLASSES}:
        return None
    if process_l in NON_GAME_HOST_PROCESSES:
        return None

    if process_l == "lifeafter.exe" or class_name == "G66Win32Window":
        return Classification("lifeafter_pc", "明日之后 PC 客户端", True, "process")

    title_hit = any(marker in title_l for marker in GAME_MARKERS)
    emulator = _emulator_from_text(title_l, class_l, process_l)

    if title_hit:
        if emulator:
            return Classification(
                emulator[0], f"{emulator[1]} · 标题识别", True, "title"
            )
        return Classification("window", "窗口标题", True, "title")

    if emulator:
        # 雷电/MuMu 的外层窗口名经常只是“雷电模拟器-1”“MuMu模拟器12”。
        # 这种情况不猜测：由用户在界面里确认为《明日之后》，且只对本次运行有效。
        return Classification(emulator[0], emulator[1], False, "unverified")
    return None


def _surface_score(kind: str, class_l: str, title_l: str, area: int) -> int:
    area_score = min(999, area // 10_000)
    if kind == "ldplayer":
        if class_l == "renderwindow" or title_l == "therender":
            return 10_000 + area_score
        if class_l == "subwin" or title_l == "sub":
            return 2_000 + area_score
    elif kind == "mumu":
        if title_l == "mumuplayer" and class_l == "nemuwin":
            return 12_000 + area_score
        if title_l == "mumuplayer":
            return 11_000 + area_score
        if "nemuwin" in class_l or "nemuwin" in title_l:
            return 10_000 + area_score
        if class_l in {"mumuplayer", "nemuwin"}:
            return 9_000 + area_score
    return -1


def resolve_surface(top_hwnd: int, kind: str) -> int:
    """选择真正接收输入的子窗口。

    雷电：优先 RenderWindow / TheRender 渲染子窗口。
    MuMu：优先标题为 MuMuPlayer 的 nemuwin 子窗口。
    其它窗口（官方 PC 客户端、测试窗口）：使用顶层窗口本身。
    找不到已知子窗口时退回顶层窗口，保持程序可用而不是直接失败。
    """
    if kind not in {"ldplayer", "mumu"}:
        return top_hwnd

    best_hwnd = top_hwnd
    best_score = -1
    for child in winapi.enum_child_windows(top_hwnd):
        try:
            width, height = winapi.get_client_size(child)
            if width < 80 or height < 80:
                continue
            class_l = winapi.get_class_name(child).casefold()
            title_l = winapi.get_window_title(child).casefold()
            score = _surface_score(kind, class_l, title_l, width * height)
            if score > best_score:
                best_score = score
                best_hwnd = child
        except Exception:
            continue
    return best_hwnd


def discover_windows(exclude_pid: int | None = None) -> list[WindowInfo]:
    """发现并分类当前桌面上的相关顶层窗口（排除最小化无表面与宿主程序）。"""
    if exclude_pid is None:
        exclude_pid = os.getpid()

    result: list[WindowInfo] = []
    seen: set[int] = set()
    for hwnd in winapi.enum_top_windows():
        try:
            if hwnd in seen or not winapi.is_window_visible(hwnd):
                continue
            if winapi.is_window_cloaked(hwnd):
                continue
            title = winapi.get_window_title(hwnd)
            if not title:
                continue
            pid = winapi.get_window_pid(hwnd)
            if pid <= 0 or (exclude_pid is not None and pid == exclude_pid):
                continue
            class_name = winapi.get_class_name(hwnd)
            process_name = winapi.get_process_name(pid)
            classification = classify_window(title, class_name, process_name)
            if classification is None:
                continue

            minimized = winapi.is_iconic(hwnd)
            surface_hwnd = (
                hwnd if minimized else resolve_surface(hwnd, classification.kind)
            )
            client_w, client_h = winapi.get_client_size(surface_hwnd)
            origin_x, origin_y = winapi.get_client_origin(surface_hwnd)
            surface_class = winapi.get_class_name(surface_hwnd)
            surface_title = winapi.get_window_title(surface_hwnd)

            seen.add(hwnd)
            result.append(
                WindowInfo(
                    hwnd=int(hwnd),
                    surface_hwnd=int(surface_hwnd),
                    pid=int(pid),
                    title=title,
                    class_name=class_name,
                    process_name=process_name,
                    kind=classification.kind,
                    source=classification.source,
                    verified=classification.verified,
                    verification=classification.verification,
                    client_w=int(client_w),
                    client_h=int(client_h),
                    origin_x=int(origin_x),
                    origin_y=int(origin_y),
                    minimized=bool(minimized),
                    surface_class=surface_class,
                    surface_title=surface_title,
                    integrity=winapi.get_integrity_level(pid),
                )
            )
        except Exception:
            # 单个窗口在枚举过程中消失不应中断整个刷新。
            continue

    def _sort_key(w: WindowInfo) -> tuple:
        return (
            _KIND_ORDER.get(w.kind, 99),
            1 if w.minimized else 0,
            w.origin_y // 80 if w.origin_y > -30000 else 99999,
            w.origin_x if w.origin_x > -30000 else 99999,
            w.title.casefold(),
            w.pid,
        )

    result.sort(key=_sort_key)
    return result


def aspect_ratio_compatible(main: WindowInfo, companion: WindowInfo) -> bool:
    if main.aspect <= 0 or companion.aspect <= 0:
        return False
    relative_diff = abs(main.aspect - companion.aspect) / main.aspect
    return relative_diff <= MAX_ASPECT_TOLERANCE


def normalize_point(x: int, y: int, width: int, height: int) -> tuple[float, float]:
    """客户端像素 → 0..1 中心归一化坐标。

    用像素中心 (x + 0.5) / width，在两边尺寸相同时可以无损还原原像素。
    """
    if width <= 0 or height <= 0:
        raise ValueError("窗口尺寸无效")
    x = min(max(int(x), 0), width - 1)
    y = min(max(int(y), 0), height - 1)
    return (x + 0.5) / width, (y + 0.5) / height


def map_to_client(nx: float, ny: float, width: int, height: int) -> tuple[int, int]:
    if width <= 0 or height <= 0:
        raise ValueError("窗口尺寸无效")
    x = int(min(max(nx, 0.0), 0.999999) * width)
    y = int(min(max(ny, 0.0), 0.999999) * height)
    return min(max(x, 0), width - 1), min(max(y, 0), height - 1)
