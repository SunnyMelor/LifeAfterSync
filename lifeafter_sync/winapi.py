from __future__ import annotations

import ctypes
import ntpath
import os
from ctypes import wintypes

if os.name != "nt":  # pragma: no cover - 本项目目标平台是 Windows
    raise RuntimeError("本程序依赖 Windows 的 user32 / kernel32，仅支持 Windows。")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

GA_ROOT = 2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_INTEGRITY_LEVEL = 25
ERROR_INSUFFICIENT_BUFFER = 122

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_SNAPSHOT = 0x2C
VK_DELETE = 0x2E
VK_F4 = 0x73
VK_F8 = 0x77
VK_F9 = 0x78
VK_F10 = 0x79
VK_F11 = 0x7A
VK_F12 = 0x7B

MK_LBUTTON = 0x0001
MK_RBUTTON = 0x0002
MK_SHIFT = 0x0004
MK_CONTROL = 0x0008
MK_MBUTTON = 0x0010
MK_XBUTTON1 = 0x0020
MK_XBUTTON2 = 0x0040

WM_NULL = 0x0000
WM_QUIT = 0x0012
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MOUSEWHEEL = 0x020A
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
WM_MOUSEHWHEEL = 0x020E

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_MOVE_NOCOALESCE = 0x2000
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
HC_ACTION = 0
LLKHF_EXTENDED = 0x01
LLKHF_LOWER_IL_INJECTED = 0x02
LLKHF_INJECTED = 0x10
LLKHF_ALTDOWN = 0x20
LLKHF_UP = 0x80
LLMHF_INJECTED = 0x01
LLMHF_LOWER_IL_INJECTED = 0x02

WHEEL_DELTA = 120
SMTO_BLOCK = 0x0001
SMTO_ABORTIFHUNG = 0x0002
ABOVE_NORMAL_PRIORITY_CLASS = 0x00008000
PM_NOREMOVE = 0x0000
PM_REMOVE = 0x0001
GCLP_HBRBACKGROUND = -10
RDW_INVALIDATE = 0x0001
RDW_UPDATENOW = 0x0100
RDW_ALLCHILDREN = 0x0080
DWMWA_TRANSITIONS_FORCEDISABLED = 3
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19

# ---------------------------------------------------------------------------
# 结构体
# ---------------------------------------------------------------------------


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


class KEYBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


ENUMWINDOWSPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
ENUMCHILDPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class MSG(ctypes.Structure):
    """全模块统一的 MSG 结构，避免 mocklab 的旧定义覆盖 user32 原型。"""

    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]

# ---------------------------------------------------------------------------
# 函数签名
# ---------------------------------------------------------------------------

user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetForegroundWindow.argtypes = []
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsWindowEnabled.argtypes = [wintypes.HWND]
user32.IsWindowEnabled.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClientRect.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ClientToScreen.restype = wintypes.BOOL
user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ScreenToClient.restype = wintypes.BOOL
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetKeyState.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL
user32.SwitchToThisWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
user32.SwitchToThisWindow.restype = None
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HANDLE
user32.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.EnumWindows.argtypes = [ENUMWINDOWSPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.EnumChildWindows.argtypes = [wintypes.HWND, ENUMCHILDPROC, wintypes.LPARAM]
user32.EnumChildWindows.restype = wintypes.BOOL
user32.GetKeyboardState.argtypes = [ctypes.c_void_p]
user32.GetKeyboardState.restype = wintypes.BOOL
user32.SetKeyboardState.argtypes = [ctypes.c_void_p]
user32.SetKeyboardState.restype = wintypes.BOOL
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_size_t),
]
user32.SendMessageTimeoutW.restype = LRESULT
user32.GetMessageW.argtypes = [
    ctypes.POINTER(MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
]
user32.GetMessageW.restype = ctypes.c_int
user32.PeekMessageW.argtypes = [
    ctypes.POINTER(MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
    wintypes.UINT,
]
user32.PeekMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
user32.TranslateMessage.restype = wintypes.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
user32.DispatchMessageW.restype = LRESULT
user32.PostThreadMessageW.argtypes = [
    wintypes.DWORD,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
user32.PostThreadMessageW.restype = wintypes.BOOL
user32.RedrawWindow.argtypes = [
    wintypes.HWND,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.UINT,
]
user32.RedrawWindow.restype = wintypes.BOOL
user32.SetClassLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_size_t]
user32.SetClassLongPtrW.restype = ctypes.c_size_t
user32.GetClassLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetClassLongPtrW.restype = ctypes.c_size_t

gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
gdi32.CreateSolidBrush.argtypes = [wintypes.DWORD]
gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL

kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GetCurrentProcess.argtypes = []
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.SetPriorityClass.restype = wintypes.BOOL

advapi32.OpenProcessToken.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.HANDLE),
]
advapi32.OpenProcessToken.restype = wintypes.BOOL
advapi32.GetTokenInformation.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.LPVOID,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
]
advapi32.GetTokenInformation.restype = wintypes.BOOL
advapi32.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
advapi32.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
advapi32.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)

shell32.IsUserAnAdmin.argtypes = []
shell32.IsUserAnAdmin.restype = wintypes.BOOL

try:
    dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
    dwmapi.DwmGetWindowAttribute.argtypes = [
        wintypes.HWND,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
    ]
    dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
    dwmapi.DwmSetWindowAttribute.argtypes = [
        wintypes.HWND,
        wintypes.DWORD,
        wintypes.LPCVOID,
        wintypes.DWORD,
    ]
    dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
except OSError:  # pragma: no cover
    dwmapi = None


# ---------------------------------------------------------------------------
# DPI / 权限
# ---------------------------------------------------------------------------


def enable_dpi_awareness() -> None:
    """必须在创建 Tk 根窗口前调用，否则高 DPI 下坐标会被 Windows 虚拟化。"""
    try:
        fn = user32.SetProcessDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = wintypes.BOOL
        if fn(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        shcore = ctypes.WinDLL("shcore")
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.c_long
        if shcore.SetProcessDpiAwareness(2) == 0:
            return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


def get_system_dpi() -> int:
    try:
        user32.GetDpiForSystem.restype = wintypes.UINT
        dpi = int(user32.GetDpiForSystem())
        return dpi if dpi >= 72 else 96
    except Exception:
        return 96


def is_user_admin() -> bool:
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False


def get_integrity_level(pid: int) -> int | None:
    """返回目标进程的完整性级别 RID；失败返回 None。"""
    if pid <= 0:
        return None
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not process:
        return None
    token = wintypes.HANDLE()
    try:
        try:
            if not advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
                return None
            size = wintypes.DWORD()
            advapi32.GetTokenInformation(
                token, TOKEN_INTEGRITY_LEVEL, None, 0, ctypes.byref(size)
            )
            if size.value <= 0:
                return None
            buf = ctypes.create_string_buffer(size.value)
            if not advapi32.GetTokenInformation(
                token, TOKEN_INTEGRITY_LEVEL, buf, size.value, ctypes.byref(size)
            ):
                return None
            sid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]
            if not sid:
                return None
            count_ptr = advapi32.GetSidSubAuthorityCount(sid)
            if not count_ptr:
                return None
            count = int(count_ptr.contents.value)
            if count <= 0:
                return None
            rid_ptr = advapi32.GetSidSubAuthority(sid, count - 1)
            if not rid_ptr:
                return None
            return int(rid_ptr.contents.value)
        finally:
            if token.value:
                kernel32.CloseHandle(token)
    finally:
        kernel32.CloseHandle(process)


def current_integrity_level() -> int:
    rid = get_integrity_level(os.getpid())
    return int(rid) if rid is not None else 0x2000


# ---------------------------------------------------------------------------
# 窗口 / 进程
# ---------------------------------------------------------------------------


def get_foreground_window() -> int:
    return int(user32.GetForegroundWindow() or 0)


def get_root_window(hwnd: int) -> int:
    if not hwnd:
        return 0
    root = user32.GetAncestor(hwnd, GA_ROOT)
    return int(root or hwnd)


def get_window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def get_window_thread_id(hwnd: int) -> int:
    pid = wintypes.DWORD()
    return int(user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)))


def is_window(hwnd: int) -> bool:
    return bool(hwnd and user32.IsWindow(hwnd))


def is_window_visible(hwnd: int) -> bool:
    return bool(hwnd and user32.IsWindowVisible(hwnd))


def is_window_enabled(hwnd: int) -> bool:
    return bool(hwnd and user32.IsWindowEnabled(hwnd))


def is_iconic(hwnd: int) -> bool:
    return bool(hwnd and user32.IsIconic(hwnd))


def get_window_title(hwnd: int) -> str:
    if not hwnd:
        return ""
    length = int(user32.GetWindowTextLengthW(hwnd))
    buf = ctypes.create_unicode_buffer(max(8, length + 2))
    user32.GetWindowTextW(hwnd, buf, len(buf))
    return buf.value


def get_class_name(hwnd: int) -> str:
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, len(buf))
    return buf.value


def get_client_size(hwnd: int) -> tuple[int, int]:
    if not hwnd:
        return 0, 0
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return 0, 0
    return max(0, int(rect.right - rect.left)), max(0, int(rect.bottom - rect.top))


def get_window_rect(hwnd: int) -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    if not hwnd or not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return 0, 0, 0, 0
    return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)


def get_client_origin(hwnd: int) -> tuple[int, int]:
    point = wintypes.POINT(0, 0)
    if not hwnd or not user32.ClientToScreen(hwnd, ctypes.byref(point)):
        return 0, 0
    return int(point.x), int(point.y)


def client_to_screen(hwnd: int, x: int, y: int) -> tuple[int, int]:
    point = wintypes.POINT(int(x), int(y))
    if not hwnd or not user32.ClientToScreen(hwnd, ctypes.byref(point)):
        return 0, 0
    return int(point.x), int(point.y)


def screen_to_client(hwnd: int, x: int, y: int) -> tuple[int, int, bool]:
    point = wintypes.POINT(int(x), int(y))
    if not hwnd or not user32.ScreenToClient(hwnd, ctypes.byref(point)):
        return 0, 0, False
    return int(point.x), int(point.y), True


def screen_window_from_point(x: int, y: int) -> int:
    return int(user32.WindowFromPoint(wintypes.POINT(int(x), int(y))) or 0)


def root_window_at(x: int, y: int) -> int:
    return get_root_window(screen_window_from_point(x, y))


def is_window_cloaked(hwnd: int) -> bool:
    if not dwmapi or not hwnd:
        return False
    cloaked = wintypes.DWORD(0)
    result = dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return result == 0 and cloaked.value != 0


def enum_top_windows() -> list[int]:
    handles: list[int] = []

    @ENUMWINDOWSPROC
    def _callback(hwnd, _lparam):
        handles.append(int(hwnd or 0))
        return True

    user32.EnumWindows(_callback, 0)
    return handles


def enum_child_windows(hwnd: int) -> list[int]:
    handles: list[int] = []

    @ENUMCHILDPROC
    def _callback(child, _lparam):
        handles.append(int(child or 0))
        return True

    user32.EnumChildWindows(hwnd, _callback, 0)
    return handles


def get_process_name(pid: int) -> str:
    if pid <= 0:
        return ""
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not process:
        return ""
    try:
        size = wintypes.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(process, 0, buf, ctypes.byref(size)):
            return ""
        return ntpath.basename(buf.value)
    finally:
        kernel32.CloseHandle(process)


def get_process_path(pid: int) -> str:
    if pid <= 0:
        return ""
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not process:
        return ""
    try:
        size = wintypes.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(process, 0, buf, ctypes.byref(size)):
            return ""
        return buf.value
    finally:
        kernel32.CloseHandle(process)


def foreground_root_window() -> int:
    return get_root_window(get_foreground_window())


# ---------------------------------------------------------------------------
# 输入状态 / 消息打包
# ---------------------------------------------------------------------------


def is_key_down(vk: int) -> bool:
    return bool(int(user32.GetAsyncKeyState(int(vk))) & 0x8000)


def mouse_mods_state() -> int:
    mods = 0
    if is_key_down(VK_SHIFT):
        mods |= MK_SHIFT
    if is_key_down(VK_CONTROL):
        mods |= MK_CONTROL
    return mods


def get_cursor_position() -> tuple[int, int]:
    point = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(point)):
        return 0, 0
    return int(point.x), int(point.y)


def set_cursor_position(x: int, y: int) -> bool:
    return bool(user32.SetCursorPos(int(x), int(y)))


def get_virtual_screen() -> tuple[int, int, int, int]:
    return (
        int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN)),
        int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN)),
        int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)),
        int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)),
    )


def pack_lparam_xy(x: int, y: int) -> int:
    """把两个有符号 16 位坐标装进 LPARAM。客户端坐标与屏幕坐标都可能为负。"""
    return (int(x) & 0xFFFF) | ((int(y) & 0xFFFF) << 16)


def unpack_signed_16(value: int) -> int:
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def unpack_lparam_xy(lparam: int) -> tuple[int, int]:
    return unpack_signed_16(lparam & 0xFFFF), unpack_signed_16((lparam >> 16) & 0xFFFF)


def pack_mouse_wheel_wparam(mods: int, delta: int) -> int:
    return (int(mods) & 0xFFFF) | ((int(delta) & 0xFFFF) << 16)


def signed_mouse_wheel_delta(wparam: int) -> int:
    return unpack_signed_16((int(wparam) >> 16) & 0xFFFF)


def post_message(hwnd: int, msg: int, wparam: int, lparam: int) -> bool:
    if not hwnd:
        return False
    return bool(user32.PostMessageW(hwnd, int(msg), int(wparam), int(lparam)))


def make_mouse_input(dx: int, dy: int, mouse_data: int, flags: int) -> INPUT:
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.mi = MOUSEINPUT(int(dx), int(dy), int(mouse_data & 0xFFFFFFFF), int(flags), 0, 0)
    return inp


def make_key_input(vk: int, scan: int, flags: int) -> INPUT:
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.ki = KEYBDINPUT(int(vk & 0xFFFF), int(scan & 0xFFFF), int(flags), 0, 0)
    return inp


def send_inputs(inputs: list[INPUT]) -> int:
    if not inputs:
        return 0
    arr = (INPUT * len(inputs))(*inputs)
    return int(user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT)))


def get_hook_module_handle() -> int:
    return int(kernel32.GetModuleHandleW(None) or 0)


def current_thread_id() -> int:
    return int(kernel32.GetCurrentThreadId())


def raise_process_priority() -> bool:
    """让本进程略高于普通优先级，降低多开/录制占满 CPU 时界面重绘被饿死的概率。"""
    try:
        return bool(
            kernel32.SetPriorityClass(
                kernel32.GetCurrentProcess(), ABOVE_NORMAL_PRIORITY_CLASS
            )
        )
    except Exception:
        return False


_CLASS_BRUSH_CACHE: dict[int, int] = {}


def set_window_class_background(hwnd: int, red: int, green: int, blue: int) -> bool:
    """把 TkTopLevel 窗口类的擦除背景设为浅色，避免系统还原时先擦成黑底。

    Tk 注册的顶层窗口类 hbrBackground 是空的；窗口最小化/还原或从遮挡中恢复时，
    Windows 在 Tk 重绘前会先擦出黑色底。类画刷按进程缓存，进程结束时由系统回收。
    """
    try:
        rgb = (int(red) & 255) | ((int(green) & 255) << 8) | ((int(blue) & 255) << 16)
        brush = _CLASS_BRUSH_CACHE.get(rgb)
        if not brush:
            handle = gdi32.CreateSolidBrush(rgb)
            if isinstance(handle, int):
                brush = int(handle)
            else:
                brush = int(getattr(handle, "value", 0) or 0)
            if not brush:
                return False
            _CLASS_BRUSH_CACHE[rgb] = brush
        user32.SetClassLongPtrW(int(hwnd), GCLP_HBRBACKGROUND, brush)
        # SetClassLongPtrW 的返回值是旧画刷句柄（原来为 0 也代表成功），
        # 因此必须用 GetClassLongPtrW 校验新画刷是否真的写入窗口类。
        return get_window_class_background(hwnd) == brush
    except Exception:
        return False


def get_window_class_background(hwnd: int) -> int:
    try:
        return int(user32.GetClassLongPtrW(int(hwnd), GCLP_HBRBACKGROUND) or 0)
    except Exception:
        return 0


def disable_dwm_transitions(hwnd: int) -> bool:
    """关闭该窗口的 DWM 最小化/还原过渡动画，避免动画期间显示黑色占位帧。"""
    if dwmapi is None or not hwnd:
        return False
    try:
        value = wintypes.BOOL(True)
        hr = dwmapi.DwmSetWindowAttribute(
            int(hwnd),
            DWMWA_TRANSITIONS_FORCEDISABLED,
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
        return int(hr) == 0
    except Exception:
        return False


def set_window_dark_mode(hwnd: int, dark: bool) -> bool:
    """按主题切换窗口标题栏的深/浅色。旧版 Windows 10 使用属性 19。"""
    if not dwmapi or not hwnd:
        return False
    try:
        value = wintypes.BOOL(bool(dark))
        for attribute in (
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            DWMWA_USE_IMMERSIVE_DARK_MODE_OLD,
        ):
            hr = dwmapi.DwmSetWindowAttribute(
                int(hwnd), attribute, ctypes.byref(value), ctypes.sizeof(value)
            )
            if int(hr) == 0:
                return True
        return False
    except Exception:
        return False


def redraw_window_now(hwnd: int) -> bool:
    """同步重绘整个窗口（含所有子区域），即使它当前被其它窗口遮挡。"""
    if not hwnd:
        return False
    try:
        flags = RDW_INVALIDATE | RDW_UPDATENOW | RDW_ALLCHILDREN
        return bool(user32.RedrawWindow(int(hwnd), None, None, flags))
    except Exception:
        return False
