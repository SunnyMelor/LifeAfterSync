from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass, field

from . import winapi


# ---------------------------------------------------------------------------
# 本地安全测试窗口：纯 Win32，同进程 3 个顶层窗口，不连接任何游戏/网络。
# 主窗接收真实键鼠输入，两个副窗接收本工具 PostMessage/SendInput 的投递。
# 用于无账号风险地验证窗口选择、坐标映射、限频与同步是否生效。
# ---------------------------------------------------------------------------

user32 = winapi.user32
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_OVERLAPPED = 0x00000000
WS_CAPTION = 0x00C00000
WS_SYSMENU = 0x00080000
WS_MINIMIZEBOX = 0x00020000
SS_NOPREFIX = 0x00000080

WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_SETFONT = 0x0030
WM_KEYDOWN = winapi.WM_KEYDOWN
WM_KEYUP = winapi.WM_KEYUP
WM_SYSKEYDOWN = winapi.WM_SYSKEYDOWN
WM_SYSKEYUP = winapi.WM_SYSKEYUP
WM_MOUSEMOVE = winapi.WM_MOUSEMOVE
WM_LBUTTONDOWN = winapi.WM_LBUTTONDOWN
WM_LBUTTONUP = winapi.WM_LBUTTONUP
WM_RBUTTONDOWN = winapi.WM_RBUTTONDOWN
WM_RBUTTONUP = winapi.WM_RBUTTONUP
WM_MBUTTONDOWN = winapi.WM_MBUTTONDOWN
WM_MBUTTONUP = winapi.WM_MBUTTONUP
WM_MOUSEWHEEL = winapi.WM_MOUSEWHEEL
WM_MOUSEHWHEEL = winapi.WM_MOUSEHWHEEL
WM_CTLCOLORSTATIC = 0x0138
WM_QUIT = 0x0012
PM_REMOVE = 0x0001
SPI_GETWORKAREA = 0x0030
WHITE_BRUSH = 0
TRANSPARENT = 1


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", ctypes.c_void_p),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)

user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wintypes.ATOM
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HWND,
    wintypes.HMENU,
    wintypes.HINSTANCE,
    wintypes.LPVOID,
]
user32.CreateWindowExW.restype = wintypes.HWND
user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadCursorW.restype = wintypes.HANDLE
user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadIconW.restype = wintypes.HICON
user32.AdjustWindowRectEx.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
user32.AdjustWindowRectEx.restype = wintypes.BOOL
user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, wintypes.LPVOID, wintypes.UINT]
user32.SystemParametersInfoW.restype = wintypes.BOOL
user32.SetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
user32.SetWindowTextW.restype = wintypes.BOOL
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = ctypes.c_ssize_t
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.DestroyWindow.restype = wintypes.BOOL
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int
user32.PeekMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
user32.PeekMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
user32.TranslateMessage.restype = wintypes.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
user32.DispatchMessageW.restype = ctypes.c_ssize_t
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
gdi32.CreateFontW.argtypes = [
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.LPCWSTR,
]
gdi32.CreateFontW.restype = wintypes.HFONT
gdi32.CreateSolidBrush.argtypes = [wintypes.COLORREF]
gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
gdi32.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
gdi32.SetBkMode.restype = ctypes.c_int
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL


LAB_CLASS_NAME = "SyncLabWindow"
LAB_BG_RGB = (246, 248, 252)  # R, G, B；COLORREF 为 0x00BBGGRR
_LAB_BG_COLORREF = LAB_BG_RGB[2] << 16 | LAB_BG_RGB[1] << 8 | LAB_BG_RGB[0]

_state: dict[int, "LabWindow"] = {}
_class_atom: int = 0
_class_brush: int = 0
_wndproc_ref: WNDPROC | None = None
_font_handles: dict[str, int] = {}


@dataclass
class LabWindow:
    hwnd: int
    role: str  # main / companion
    title_text: str
    title_label: int = 0
    state_label: int = 0
    counter_label: int = 0
    hint_label: int = 0
    client_w: int = 0
    client_h: int = 0
    last_point: tuple[int, int] | None = None
    last_key: str = ""
    counts: dict[str, int] = field(
        default_factory=lambda: {
            "left_down": 0,
            "left_up": 0,
            "right_down": 0,
            "right_up": 0,
            "middle_down": 0,
            "middle_up": 0,
            "move": 0,
            "wheel": 0,
            "key_down": 0,
            "key_up": 0,
        }
    )


def _key_name(vk: int) -> str:
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk)
    names = {
        0x08: "Backspace",
        0x09: "Tab",
        0x0D: "Enter",
        0x10: "Shift",
        0x11: "Ctrl",
        0x12: "Alt",
        0x1B: "Esc",
        0x20: "Space",
        0x25: "Left",
        0x26: "Up",
        0x27: "Right",
        0x28: "Down",
        0x2E: "Delete",
    }
    if vk in names:
        return names[vk]
    if 0x70 <= vk <= 0x7B:
        return f"F{vk - 0x6F}"
    return f"VK {vk:02X}"


def _ensure_class() -> None:
    global _class_atom, _class_brush, _wndproc_ref
    if _class_atom:
        return
    _class_brush = int(gdi32.CreateSolidBrush(_LAB_BG_COLORREF) or 0)
    _wndproc_ref = WNDPROC(_lab_wndproc)
    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
    wc.style = 0x0003  # CS_VREDRAW | CS_HREDRAW
    wc.lpfnWndProc = ctypes.cast(_wndproc_ref, ctypes.c_void_p).value
    wc.hInstance = winapi.get_hook_module_handle()
    wc.hCursor = int(user32.LoadCursorW(None, ctypes.c_void_p(32512)) or 0)
    wc.hIcon = int(user32.LoadIconW(None, ctypes.c_void_p(32512)) or 0)
    wc.hbrBackground = _class_brush
    wc.lpszClassName = LAB_CLASS_NAME
    atom = int(user32.RegisterClassExW(ctypes.byref(wc)) or 0)
    if not atom:
        # ERROR_CLASS_ALREADY_EXISTS (1410) 可以忽略。
        if ctypes.get_last_error() != 1410:
            raise OSError(f"RegisterClassExW 失败：{ctypes.get_last_error()}")
        atom = 1
    _class_atom = atom


def _ensure_fonts() -> dict[str, int]:
    if _font_handles:
        return _font_handles
    face = "Microsoft YaHei UI"

    def _make(height: int, weight: int) -> int:
        return int(
            gdi32.CreateFontW(
                height, 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, 5, 0, face
            )
            or 0
        )

    _font_handles["title"] = _make(-22, 700)
    _font_handles["body"] = _make(-16, 400)
    _font_handles["small"] = _make(-13, 400)
    return _font_handles


def _new_label(parent: int, text: str, x: int, y: int, w: int, h: int, font_key: str) -> int:
    fonts = _ensure_fonts()
    child = user32.CreateWindowExW(
        0,
        "STATIC",
        text,
        WS_CHILD | WS_VISIBLE | SS_NOPREFIX,
        x,
        y,
        w,
        h,
        parent,
        0,
        winapi.get_hook_module_handle(),
        None,
    )
    hwnd = int(child or 0)
    if hwnd and fonts.get(font_key):
        user32.SendMessageW(hwnd, WM_SETFONT, fonts[font_key], 1)
    return hwnd


def _refresh_labels(lab: LabWindow) -> None:
    if not user32.IsWindow(lab.hwnd):
        return
    c = lab.counts
    point = (
        f"({lab.last_point[0]}, {lab.last_point[1]})"
        if lab.last_point is not None
        else "—"
    )
    key_text = lab.last_key or "—"
    counters = (
        f"左键 按下 {c['left_down']} / 抬起 {c['left_up']}    移动 {c['move']}\n"
        f"右键 {c['right_down']}    中键 {c['middle_down']}    滚轮 {c['wheel']}    按键 {c['key_down']}/{c['key_up']}\n"
        f"最近位置：{point}    最近按键：{key_text}"
    )
    if lab.counter_label:
        user32.SetWindowTextW(lab.counter_label, counters)


def _set_state(lab: LabWindow, text: str) -> None:
    if lab.state_label and user32.IsWindow(lab.state_label):
        user32.SetWindowTextW(lab.state_label, text)


def _update_from_message(lab: LabWindow, msg: int, w_param: int, l_param: int) -> bool:
    c = lab.counts
    if msg in (WM_LBUTTONDOWN, WM_LBUTTONUP, WM_RBUTTONDOWN, WM_RBUTTONUP, WM_MBUTTONDOWN, WM_MBUTTONUP):
        x, y = winapi.unpack_lparam_xy(l_param)
        lab.last_point = (x, y)
        if msg == WM_LBUTTONDOWN:
            c["left_down"] += 1
            _set_state(lab, f"左键按下 @ ({x}, {y})")
        elif msg == WM_LBUTTONUP:
            c["left_up"] += 1
            _set_state(lab, f"左键抬起 @ ({x}, {y})")
        elif msg == WM_RBUTTONDOWN:
            c["right_down"] += 1
            _set_state(lab, f"右键按下 @ ({x}, {y})")
        elif msg == WM_RBUTTONUP:
            c["right_up"] += 1
            _set_state(lab, f"右键抬起 @ ({x}, {y})")
        elif msg == WM_MBUTTONDOWN:
            c["middle_down"] += 1
            _set_state(lab, f"中键按下 @ ({x}, {y})")
        elif msg == WM_MBUTTONUP:
            c["middle_up"] += 1
            _set_state(lab, f"中键抬起 @ ({x}, {y})")
        _refresh_labels(lab)
        return True
    if msg == WM_MOUSEMOVE:
        x, y = winapi.unpack_lparam_xy(l_param)
        c["move"] += 1
        lab.last_point = (x, y)
        _set_state(lab, f"鼠标移动 @ ({x}, {y})")
        _refresh_labels(lab)
        return True
    if msg in (WM_MOUSEWHEEL, WM_MOUSEHWHEEL):
        delta = winapi.signed_mouse_wheel_delta(w_param)
        c["wheel"] += 1
        _set_state(
            lab,
            f"{'横向' if msg == WM_MOUSEHWHEEL else '纵向'}滚轮 {delta:+d}",
        )
        _refresh_labels(lab)
        return True
    if msg in (WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP):
        vk = int(w_param) & 0xFFFF
        name = _key_name(vk)
        lab.last_key = f"{name} (VK {vk:02X})"
        if msg in (WM_KEYDOWN, WM_SYSKEYDOWN):
            c["key_down"] += 1
            _set_state(lab, f"按键按下：{name}")
        else:
            c["key_up"] += 1
            _set_state(lab, f"按键抬起：{name}")
        _refresh_labels(lab)
        return True
    return False


def _lab_wndproc(hwnd: int, msg: int, w_param: int, l_param: int) -> int:
    try:
        lab = _state.get(int(hwnd or 0))
        if lab is not None:
            if msg == WM_CTLCOLORSTATIC:
                gdi32.SetBkMode(int(w_param or 0), TRANSPARENT)
                return int(_class_brush)
            if _update_from_message(lab, int(msg), int(w_param), int(l_param)):
                return 0
            if msg == WM_CLOSE:
                user32.DestroyWindow(int(hwnd))
                return 0
            if msg == WM_DESTROY:
                _state.pop(int(hwnd), None)
                if not _state:
                    user32.PostQuitMessage(0)
                return 0
        return int(user32.DefWindowProcW(int(hwnd), int(msg), int(w_param), int(l_param)))
    except Exception:
        # 回调里绝不能让 Python 异常穿过 ctypes 边界。
        return int(user32.DefWindowProcW(int(hwnd), int(msg), int(w_param), int(l_param)))


def create_lab_windows(
    *,
    num_companions: int = 2,
    client_width: int | None = None,
    origin: tuple[int, int] | None = None,
) -> list[LabWindow]:
    """创建 1 个主测试窗 + N 个副测试窗；返回的 LabWindow 可用于读计数。"""
    _ensure_class()
    _ensure_fonts()
    num_companions = max(1, min(4, int(num_companions)))
    window_count = 1 + num_companions

    work = wintypes.RECT()
    user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(work), 0)
    if origin is None:
        work_w = max(900, int(work.right - work.left))
        work_h = max(500, int(work.bottom - work.top))
        gap = 18
        if client_width is None:
            client_width = min(480, max(300, (work_w - gap * (window_count + 1)) // window_count))
        client_w = int(client_width)
        client_h = max(200, round(client_w * 9 / 16))
        style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX | WS_VISIBLE
        rect = wintypes.RECT(0, 0, client_w, client_h)
        user32.AdjustWindowRectEx(ctypes.byref(rect), style, False, 0)
        outer_w, outer_h = rect.right - rect.left, rect.bottom - rect.top
        total_w = outer_w * window_count + gap * (window_count - 1)
        x0 = int(work.left) + max(0, (work_w - total_w) // 2)
        y0 = int(work.top) + max(16, (work_h - outer_h) // 2 - 50)
    else:
        style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX | WS_VISIBLE
        client_w = int(client_width or 480)
        client_h = max(200, round(client_w * 9 / 16))
        rect = wintypes.RECT(0, 0, client_w, client_h)
        user32.AdjustWindowRectEx(ctypes.byref(rect), style, False, 0)
        outer_w, outer_h = rect.right - rect.left, rect.bottom - rect.top
        x0, y0 = int(origin[0]), int(origin[1])
        gap = 18

    windows: list[LabWindow] = []
    for index in range(window_count):
        is_main = index == 0
        if is_main:
            role = "main"
            title_text = "【安全测试】明日之后 · 主窗"
            heading = "安全测试窗口 · 主窗（不是游戏）"
            state_text = "在窗口内单击、拖动、滚轮或输入字母；操作应出现在副窗。"
        else:
            role = "companion"
            suffix = chr(ord("A") + index - 1)
            title_text = f"【安全测试】明日之后 · 副窗 {suffix}"
            heading = f"安全测试窗口 · 副窗 {suffix}（接收端）"
            state_text = "等待主窗操作同步到这里…"

        hwnd = int(
            user32.CreateWindowExW(
                0,
                LAB_CLASS_NAME,
                title_text,
                style,
                x0 + index * (outer_w + gap),
                y0,
                outer_w,
                outer_h,
                0,
                0,
                winapi.get_hook_module_handle(),
                None,
            )
            or 0
        )
        if not hwnd:
            raise OSError(f"创建安全测试窗口失败：{ctypes.get_last_error()}")

        lab = LabWindow(
            hwnd=hwnd,
            role=role,
            title_text=title_text,
            client_w=client_w,
            client_h=client_h,
        )
        _state[hwnd] = lab
        pad = 22
        usable = client_w - pad * 2
        lab.title_label = _new_label(hwnd, heading, pad, 18, usable, 32, "title")
        lab.state_label = _new_label(hwnd, state_text, pad, 58, usable, 26, "body")
        lab.counter_label = _new_label(hwnd, "", pad, 98, usable, 86, "body")
        lab.hint_label = _new_label(
            hwnd,
            "仅用于验证输入同步 · 不会连接游戏或网络 · 关闭窗口即可退出",
            pad,
            client_h - 38,
            usable,
            22,
            "small",
        )
        _refresh_labels(lab)
        windows.append(lab)
    return windows


def pump_messages(duration: float | None = None, *, max_messages: int = 2000) -> int:
    """在调用者线程手动泵 Win32 消息；测试和演示窗口共用。"""
    msg = MSG()
    count = 0
    deadline = (time.monotonic() + duration) if duration is not None else None
    while True:
        while count < max_messages and user32.PeekMessageW(
            ctypes.byref(msg), 0, 0, 0, PM_REMOVE
        ):
            if msg.message != WM_QUIT:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            count += 1
        if deadline is None or time.monotonic() >= deadline:
            break
        time.sleep(0.002)
    return count


def destroy_lab_windows(windows: list[LabWindow]) -> None:
    for lab in list(windows):
        if lab.hwnd and winapi.is_window(lab.hwnd):
            user32.DestroyWindow(lab.hwnd)
    pump_messages(0.02)
    # 清掉可能残留的 WM_QUIT，不影响同一进程后续创建窗口。
    msg = MSG()
    user32.PeekMessageW(ctypes.byref(msg), 0, 0, 0, PM_REMOVE)


def run_lab() -> int:
    windows = create_lab_windows()
    _ = windows
    msg = MSG()
    while True:
        result = user32.GetMessageW(ctypes.byref(msg), 0, 0, 0)
        if result <= 0:
            break
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
    return 0


if __name__ == "__main__":  # pragma: no cover
    winapi.enable_dpi_awareness()
    sys.exit(run_lab())
