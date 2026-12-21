from __future__ import annotations

import ctypes
import threading
from collections.abc import Callable

from . import winapi
from .discovery import WindowInfo, normalize_point
from .events import InputEvent


def _mouse_messages() -> tuple[dict[int, str], dict[int, str]]:
    down = {
        winapi.WM_LBUTTONDOWN: "left",
        winapi.WM_RBUTTONDOWN: "right",
        winapi.WM_MBUTTONDOWN: "middle",
        winapi.WM_XBUTTONDOWN: "x",
    }
    up = {
        winapi.WM_LBUTTONUP: "left",
        winapi.WM_RBUTTONUP: "right",
        winapi.WM_MBUTTONUP: "middle",
        winapi.WM_XBUTTONUP: "x",
    }
    return down, up


_MOUSE_DOWN, _MOUSE_UP = _mouse_messages()


class InputCapture:
    """安装在线程消息循环所在的线程里（本程序是 Tk 主线程）的低级键鼠监听。

    监听器只读取事件并调用 on_event；从不吞掉系统事件，返回值始终进入
    CallNextHookEx。只有落在主窗口渲染表面上的输入才会被转换为同步事件：
      * 键盘/滚轮：主窗口必须是当前前台根窗口；
      * 鼠标按下：按下点最上层的根窗口必须是主窗口（允许首次点未激活的主窗口）；
      * 拖拽移动/抬起：只在此前按下点已经在主窗口内时继续记录，并限制坐标；
      * 空闲鼠标移动：完全不记录，避免镜像光标和制造高频事件。
    注入的输入（LLKHF_INJECTED / LLMHF_INJECTED）默认一律忽略，防止同步器
    收到自己通过 SendInput 发出的输入而递归。
    """

    def __init__(
        self,
        main: WindowInfo,
        on_event: Callable[[InputEvent], None],
        *,
        allow_injected: bool = False,
        suppress_injected: Callable[[], bool] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self.main_hwnd = int(main.hwnd)
        self.surface_hwnd = int(main.surface_hwnd)
        self.pid = int(main.pid)
        self.on_event = on_event
        self.allow_injected = bool(allow_injected)
        self.suppress_injected = suppress_injected
        self.on_error = on_error

        self._kbd_hook: int | None = None
        self._mouse_hook: int | None = None
        self._kbd_proc_ref = None
        self._mouse_proc_ref = None
        self._installed = False
        self._keys_down: set[int] = set()
        self._blocked_keys: set[int] = set()
        self._buttons_down: set[str] = set()
        self.capture_errors = 0
        self.last_capture_error = ""

    # ------------------------------------------------------------------ 生命周期
    @property
    def installed(self) -> bool:
        return self._installed

    def install(self) -> None:
        if self._installed:
            return
        # 注意：引用必须保存在实例上，防止 ctypes 回调在安装返回后被回收。
        # 名字不能和 _keyboard_callback / _mouse_callback 方法重名，否则会遮蔽方法。
        self._kbd_proc_ref = winapi.HOOKPROC(self._keyboard_callback)
        self._mouse_proc_ref = winapi.HOOKPROC(self._mouse_callback)
        module = winapi.get_hook_module_handle()
        ctypes.set_last_error(0)
        kbd = winapi.user32.SetWindowsHookExW(
            winapi.WH_KEYBOARD_LL, self._kbd_proc_ref, module, 0
        )
        if not kbd:
            self._kbd_proc_ref = None
            self._mouse_proc_ref = None
            raise OSError(
                f"安装键盘监听失败（WinError {ctypes.get_last_error()}）"
            )
        self._kbd_hook = int(kbd)
        ctypes.set_last_error(0)
        mouse = winapi.user32.SetWindowsHookExW(
            winapi.WH_MOUSE_LL, self._mouse_proc_ref, module, 0
        )
        if not mouse:
            winapi.user32.UnhookWindowsHookEx(self._kbd_hook)
            self._kbd_hook = None
            self._kbd_proc_ref = None
            self._mouse_proc_ref = None
            raise OSError(
                f"安装鼠标监听失败（WinError {ctypes.get_last_error()}）"
            )
        self._mouse_hook = int(mouse)
        self._installed = True
        self.reset_state()

    def uninstall(self) -> None:
        if self._kbd_hook:
            winapi.user32.UnhookWindowsHookEx(self._kbd_hook)
        if self._mouse_hook:
            winapi.user32.UnhookWindowsHookEx(self._mouse_hook)
        self._kbd_hook = None
        self._mouse_hook = None
        self._kbd_proc_ref = None
        self._mouse_proc_ref = None
        self._installed = False
        self.reset_state()

    def reset_state(self) -> None:
        """清空捕获端的“当前按下”状态。

        主窗失焦后，低层钩子看不到释放事件是常见情况；清空后，下次重新按下
        会被当作新的一次按下。引擎端的 held 状态由引擎自己的 release_all 清理。
        """
        self._keys_down.clear()
        self._blocked_keys.clear()
        self._buttons_down.clear()

    # ------------------------------------------------------------------ 回调
    def _record_error(self, exc: BaseException) -> None:
        self.capture_errors += 1
        self.last_capture_error = f"{type(exc).__name__}: {exc}"
        if self.on_error:
            try:
                self.on_error(self.last_capture_error)
            except Exception:
                pass

    def _injected_is_ignored(self, flags: int, *, keyboard: bool) -> bool:
        if keyboard:
            injected = bool(
                flags & (winapi.LLKHF_INJECTED | winapi.LLKHF_LOWER_IL_INJECTED)
            )
        else:
            injected = bool(
                flags & (winapi.LLMHF_INJECTED | winapi.LLMHF_LOWER_IL_INJECTED)
            )
        if not injected:
            return False
        if not self.allow_injected:
            return True
        try:
            return bool(self.suppress_injected and self.suppress_injected())
        except Exception:
            return True

    def _keyboard_callback(self, n_code: int, w_param: int, l_param: int) -> int:
        if n_code == winapi.HC_ACTION and self._installed:
            try:
                self._handle_keyboard(int(w_param), int(l_param))
            except Exception as exc:
                self._record_error(exc)
        return int(
            winapi.user32.CallNextHookEx(0, int(n_code), int(w_param), int(l_param))
        )

    def _mouse_callback(self, n_code: int, w_param: int, l_param: int) -> int:
        if n_code == winapi.HC_ACTION and self._installed:
            try:
                self._handle_mouse(int(w_param), int(l_param))
            except Exception as exc:
                self._record_error(exc)
        return int(
            winapi.user32.CallNextHookEx(0, int(n_code), int(w_param), int(l_param))
        )

    # ------------------------------------------------------------------ 键盘
    def _is_system_shortcut(self, vk: int, flags: int, keys_down: set[int]) -> bool:
        alt = bool(flags & winapi.LLKHF_ALTDOWN) or any(
            k in keys_down
            for k in (winapi.VK_MENU, winapi.VK_LMENU, winapi.VK_RMENU)
        )
        ctrl = any(
            k in keys_down
            for k in (winapi.VK_CONTROL, winapi.VK_LCONTROL, winapi.VK_RCONTROL)
        )
        if vk in (winapi.VK_LWIN, winapi.VK_RWIN, winapi.VK_SNAPSHOT):
            return True
        # 任何 Win 组合键（Win+R、Win+E 等）都会切走系统焦点，组合中的后续
        # 字母键也不应被同步到副窗。
        if winapi.VK_LWIN in keys_down or winapi.VK_RWIN in keys_down:
            return True
        if vk == winapi.VK_TAB and alt:
            return True
        if vk == winapi.VK_ESCAPE and (alt or ctrl):
            return True
        if vk == winapi.VK_F4 and alt:
            return True
        if vk == winapi.VK_SPACE and alt:
            return True
        if vk == winapi.VK_DELETE and ctrl and alt:
            return True
        if vk in (winapi.VK_F8, winapi.VK_F9) and ctrl and alt:
            return True
        return False

    def _handle_keyboard(self, w_param: int, l_param: int) -> None:
        info = ctypes.cast(l_param, ctypes.POINTER(winapi.KEYBDLLHOOKSTRUCT)).contents
        flags = int(info.flags)
        if self._injected_is_ignored(flags, keyboard=True):
            return

        # 主窗口不在前台时，不记录键盘。这时其他程序里的释放事件也会顺手清掉
        # 捕获端的 down 状态，避免下次回到主窗后被误判为“自动重复”。
        if winapi.foreground_root_window() != self.main_hwnd:
            self._keys_down.clear()
            self._blocked_keys.clear()
            return

        vk = int(info.vkCode)
        is_up = w_param in (winapi.WM_KEYUP, winapi.WM_SYSKEYUP) or bool(
            flags & winapi.LLKHF_UP
        )
        if is_up:
            if vk not in self._keys_down:
                return
            self._keys_down.discard(vk)
            if vk in self._blocked_keys:
                self._blocked_keys.discard(vk)
                return
            self.on_event(
                InputEvent(
                    kind="key_up",
                    vk=vk,
                    scan=int(info.scanCode),
                    extended=bool(flags & winapi.LLKHF_EXTENDED),
                    alt_down=bool(flags & winapi.LLKHF_ALTDOWN),
                )
            )
            return

        if vk in self._keys_down:
            # 操作系统的键盘自动重复不再转发到副窗：按住状态由首次 DOWN 和最后
            # UP 维持即可。这样不会让重复事件挤占令牌，也不会让组合键互相冲突。
            return
        self._keys_down.add(vk)
        if self._is_system_shortcut(vk, flags, self._keys_down):
            self._blocked_keys.add(vk)
            return

        self.on_event(
            InputEvent(
                kind="key_down",
                vk=vk,
                scan=int(info.scanCode),
                extended=bool(flags & winapi.LLKHF_EXTENDED),
                repeat=False,
                alt_down=bool(flags & winapi.LLKHF_ALTDOWN),
            )
        )

    # ------------------------------------------------------------------ 鼠标
    def _surface_point(self, screen_x: int, screen_y: int) -> tuple[float, float, bool, int, int]:
        width, height = winapi.get_client_size(self.surface_hwnd)
        if width <= 0 or height <= 0:
            return 0.0, 0.0, False, 0, 0
        local_x, local_y, ok = winapi.screen_to_client(
            self.surface_hwnd, screen_x, screen_y
        )
        inside = bool(ok and 0 <= local_x < width and 0 <= local_y < height)
        nx, ny = normalize_point(local_x, local_y, width, height)
        return nx, ny, inside, width, height

    @staticmethod
    def _button_name(msg: int, mouse_data: int) -> str:
        if msg in (winapi.WM_XBUTTONDOWN, winapi.WM_XBUTTONUP):
            xbutton = (int(mouse_data) >> 16) & 0xFFFF
            return "x2" if xbutton == 2 else "x1"
        if msg in (winapi.WM_LBUTTONDOWN, winapi.WM_LBUTTONUP):
            return "left"
        if msg in (winapi.WM_RBUTTONDOWN, winapi.WM_RBUTTONUP):
            return "right"
        if msg in (winapi.WM_MBUTTONDOWN, winapi.WM_MBUTTONUP):
            return "middle"
        return ""

    def _handle_mouse(self, w_param: int, l_param: int) -> None:
        info = ctypes.cast(l_param, ctypes.POINTER(winapi.MSLLHOOKSTRUCT)).contents
        flags = int(info.flags)
        if self._injected_is_ignored(flags, keyboard=False):
            return
        msg = int(w_param)
        # 空闲鼠标移动是全系统最高频的钩子事件。没有拖拽按钮按下时在读取坐标、
        # 查询修饰键之前就直接返回，避免在 UI 线程进行无用的 ctypes 调用。
        if msg == winapi.WM_MOUSEMOVE and not self._buttons_down:
            return
        pt = info.pt
        sx, sy = int(pt.x), int(pt.y)
        mods = winapi.mouse_mods_state()

        if msg == winapi.WM_MOUSEMOVE:
            nx, ny, _inside, _w, _h = self._surface_point(sx, sy)
            if _w <= 0 or _h <= 0:
                return
            self.on_event(
                InputEvent(kind="mouse_move", nx=nx, ny=ny, mods=mods)
            )
            return

        if msg in _MOUSE_DOWN:
            button = self._button_name(msg, int(info.mouseData))
            if not button or button in self._buttons_down:
                return
            nx, ny, inside, _w, _h = self._surface_point(sx, sy)
            if not inside:
                return
            # WindowFromPoint 返回最上层窗口；即使主窗被其他窗口遮住，点击遮住处
            # 也不会被算到主窗上。根窗口判断让模拟器的渲染子窗口也正确命中。
            if winapi.root_window_at(sx, sy) != self.main_hwnd:
                return
            self._buttons_down.add(button)
            self.on_event(
                InputEvent(
                    kind="mouse_down",
                    nx=nx,
                    ny=ny,
                    button=button,
                    mods=mods,
                )
            )
            return

        if msg in _MOUSE_UP:
            button = self._button_name(msg, int(info.mouseData))
            if not button or button not in self._buttons_down:
                return
            self._buttons_down.discard(button)
            nx, ny, _inside, width, height = self._surface_point(sx, sy)
            if width <= 0 or height <= 0:
                return
            self.on_event(
                InputEvent(
                    kind="mouse_up",
                    nx=nx,
                    ny=ny,
                    button=button,
                    mods=mods,
                )
            )
            return

        if msg in (winapi.WM_MOUSEWHEEL, winapi.WM_MOUSEHWHEEL):
            if winapi.foreground_root_window() != self.main_hwnd:
                return
            nx, ny, inside, _w, _h = self._surface_point(sx, sy)
            if not inside:
                return
            delta = winapi.unpack_signed_16((int(info.mouseData) >> 16) & 0xFFFF)
            if delta == 0:
                return
            self.on_event(
                InputEvent(
                    kind="wheel",
                    nx=nx,
                    ny=ny,
                    delta=delta,
                    horizontal=(msg == winapi.WM_MOUSEHWHEEL),
                    mods=mods,
                )
            )

class ThreadedCapture:
    """把 InputCapture 安装到独立线程，并在该线程运行 Win32 消息循环。

    低级键鼠钩子由“安装它的线程”的消息队列驱动。以前钩子装在 Tk 主线程，每次
    系统鼠标移动都会在 Tk 主线程里执行 Python 回调；多开/录制占满 CPU 时，Tk 的
    WM_PAINT 会被这些回调连续打断，窗口从遮挡或最小化恢复时便露出黑底。这里把
    钩子和它的消息泵放到单独线程，Tk 主线程只负责界面渲染与消息。
    """

    def __init__(self, capture: InputCapture, *, startup_timeout: float = 8.0) -> None:
        self._capture = capture
        self._startup_timeout = float(startup_timeout)
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._stopped = threading.Event()
        self._thread_id = 0
        self._install_error: BaseException | None = None
        self._run_error = ""
        self._life_lock = threading.Lock()

    @property
    def installed(self) -> bool:
        thread = self._thread
        return bool(thread is not None and thread.is_alive() and not self._stopped.is_set())

    @property
    def thread_id(self) -> int:
        return self._thread_id

    @property
    def last_error(self) -> str:
        return self._run_error

    def install(self) -> None:
        with self._life_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._ready.clear()
            self._stopped.clear()
            self._install_error = None
            self._run_error = ""
            self._thread_id = 0
            thread = threading.Thread(
                target=self._run,
                name="LifeAfterSyncCapture",
                daemon=True,
            )
            self._thread = thread
            thread.start()
        if not self._ready.wait(self._startup_timeout):
            self._stopped.set()
            self._post_quit()
            thread.join(timeout=1.0)
            self._thread = None
            raise OSError("输入捕获线程启动超时")
        error = self._install_error
        if error is not None:
            self._install_error = None
            thread.join(timeout=1.0)
            self._thread = None
            raise error

    def _post_quit(self) -> None:
        tid = self._thread_id
        if not tid:
            return
        try:
            winapi.user32.PostThreadMessageW(tid, winapi.WM_QUIT, 0, 0)
        except Exception:
            pass

    def _run(self) -> None:
        msg = winapi.MSG()
        try:
            # 先建立线程消息队列并保存线程 id，这样卸载线程可以用 PostThreadMessage
            # 发送 WM_QUIT 唤醒下面的 GetMessageW。
            winapi.user32.PeekMessageW(
                ctypes.byref(msg), None, 0, 0, winapi.PM_NOREMOVE
            )
            self._thread_id = winapi.current_thread_id()
            self._capture.install()
        except BaseException as exc:  # 安装失败要原样抛回调用线程
            self._install_error = exc
            self._ready.set()
            return
        self._ready.set()
        try:
            while not self._stopped.is_set():
                result = winapi.user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if result <= 0:
                    break
                winapi.user32.TranslateMessage(ctypes.byref(msg))
                winapi.user32.DispatchMessageW(ctypes.byref(msg))
        except BaseException as exc:
            self._run_error = f"{type(exc).__name__}: {exc}"
            on_error = getattr(self._capture, "on_error", None)
            if callable(on_error):
                try:
                    on_error(self._run_error)
                except Exception:
                    pass
        finally:
            try:
                self._capture.uninstall()
            except Exception:
                pass
            self._stopped.set()

    def uninstall(self) -> None:
        with self._life_lock:
            thread = self._thread
            if thread is None:
                return
            self._stopped.set()
            self._post_quit()
        thread.join(timeout=3.0)
        if thread.is_alive():
            # 极端情况下再尝试一次直接卸载并唤醒线程。
            try:
                self._capture.uninstall()
            except Exception:
                pass
            self._post_quit()
            thread.join(timeout=1.5)
        with self._life_lock:
            if self._thread is thread:
                self._thread = None

    def reset_state(self) -> None:
        self._capture.reset_state()
