from __future__ import annotations

import ctypes
import os
import re
import subprocess
import sys
import time
import webbrowser
from datetime import datetime
from pathlib import Path
import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox
from tkinter import ttk

from . import winapi
from .config import (
    RISK_ACK_VERSION,
    THEME_CHOICES,
    THEME_LIGHT,
    AppConfig,
)
from .discovery import (
    MAX_COMPANIONS,
    WindowInfo,
    aspect_ratio_compatible,
    discover_windows,
)
from .engine import EngineConfig, SyncEngine
from .paths import (
    is_frozen,
    log_path,
    resource_path,
    resource_root,
    source_entry_path,
)
from .ratelimit import get_rate_profile

GITHUB_URL = "https://github.com/SunnyMelor/LifeAfterSync"
RISK_DWELL_SECONDS = 5.0
RENDER_KEEPALIVE_MS = 120


# shadcn 风格语义色板：中性色表面 + Happy Hues 的紫色主色/珊瑚红/绿色强调色。
# 每个键都是一个“角色”，切换主题时按角色整体替换，组件上不会残留旧主题的硬编码颜色。
LIGHT_THEME = {
    "bg": "#F4F4F5",
    "card": "#FFFFFF",
    "border": "#E4E4E7",
    "text": "#2B2C34",
    "muted": "#5C6070",
    "subtle": "#6E727D",
    "blue": "#6246EA",
    "blue_hover": "#5136D4",
    "blue_soft": "#EEEBFF",
    "accent_text": "#5F42E4",
    "green": "#167A57",
    "green_soft": "#E6F5EE",
    "amber": "#9A5B06",
    "amber_bg": "#FFF6E5",
    "amber_border": "#EBCF9B",
    "red": "#D33F49",
    "red_hover": "#B8323B",
    "red_bg": "#FDF0F0",
    "red_border": "#F1C6C9",
    "row_alt": "#FAFAFB",
    "select": "#EEEBFF",
    "log_bg": "#1B1B22",
    "log_fg": "#E6E6EB",
    "log_ok": "#71DFA5",
    "log_warn": "#F5CD7B",
    "log_err": "#FF9E9E",
    "on_primary": "#FFFFFE",
    "primary_disabled_bg": "#C8BCF5",
    "primary_disabled_fg": "#FFFFFE",
    "on_danger": "#FFFFFE",
    "danger_disabled_bg": "#E9C0C2",
    "danger_disabled_fg": "#FFFFFE",
    "secondary_bg": "#EBEBEF",
    "secondary_hover": "#DFDFE5",
    "secondary_disabled_bg": "#F0F0F2",
    "secondary_disabled_fg": "#A6A6B1",
    "warning_bg": "#F9E8C5",
    "warning_hover": "#F2D9A5",
    "warning_fg": "#684205",
    "warning_disabled_bg": "#F1EDE5",
    "warning_disabled_fg": "#ADA394",
    "ghost_hover": "#EAEAEE",
    "ghost_disabled_fg": "#C0C0C9",
    "badge_bg": "#E8E8ED",
    "amber_text": "#5E3E12",
    "log_select": "#3A5B97",
    "status_idle": "#8B9AB0",
    "status_warn": "#C4810F",
}

DARK_THEME = {
    "bg": "#16161A",
    "card": "#1E1E24",
    "border": "#2D2D37",
    "text": "#F8F8FA",
    "muted": "#9BA3B4",
    "subtle": "#868B99",
    "blue": "#7F5AF0",
    "blue_hover": "#9274F5",
    "blue_soft": "#28233F",
    "accent_text": "#B29AFF",
    "green": "#2CB67D",
    "green_soft": "#182E26",
    "amber": "#EDB964",
    "amber_bg": "#2B2417",
    "amber_border": "#594827",
    "red": "#F07178",
    "red_hover": "#FF8B91",
    "red_bg": "#2D1D20",
    "red_border": "#5C3235",
    "row_alt": "#1A1A20",
    "select": "#28233F",
    "log_bg": "#0F0F14",
    "log_fg": "#D4D4D8",
    "log_ok": "#7DDDA4",
    "log_warn": "#F3CC7E",
    "log_err": "#FF9B9B",
    "on_primary": "#FFFFFE",
    "primary_disabled_bg": "#3A3460",
    "primary_disabled_fg": "#FFFFFE",
    "on_danger": "#FFFFFE",
    "danger_disabled_bg": "#4A2C2F",
    "danger_disabled_fg": "#FFFFFE",
    "secondary_bg": "#27272E",
    "secondary_hover": "#32323B",
    "secondary_disabled_bg": "#202027",
    "secondary_disabled_fg": "#5F6470",
    "warning_bg": "#3A2F1C",
    "warning_hover": "#483B23",
    "warning_fg": "#F1CD8D",
    "warning_disabled_bg": "#2B2620",
    "warning_disabled_fg": "#8D806C",
    "ghost_hover": "#282830",
    "ghost_disabled_fg": "#484B56",
    "badge_bg": "#262630",
    "amber_text": "#D3B482",
    "log_select": "#324B7A",
    "status_idle": "#6F7A8D",
    "status_warn": "#E0A233",
}

THEMES: dict[str, dict[str, str]] = {"light": LIGHT_THEME, "dark": DARK_THEME}
# 运行期始终原地更新这一份语义色板，现有代码里的 C["..."] 都会读到当前主题。
C: dict[str, str] = dict(LIGHT_THEME)

THEME_COLOR_OPTIONS = (
    "background",
    "foreground",
    "activebackground",
    "activeforeground",
    "disabledforeground",
    "highlightbackground",
    "highlightcolor",
    "selectcolor",
    "insertbackground",
    "selectbackground",
    "inactiveselectbackground",
    "readonlybackground",
    "troughcolor",
)


def select_all_companion_hwnds(
    windows: list[WindowInfo],
    main_hwnd: int | None,
    current_hwnds: set[int],
    limit: int = MAX_COMPANIONS,
) -> tuple[set[int], int, int]:
    """返回（新的副窗集合, 新勾选数量, 因上限未勾选数量）。

    只选择已经确认且当前可选择的候选窗口；排除主窗口和未确认/最小化的窗口。
    已有副窗保留，只补齐剩余名额。
    """
    eligible = [
        w for w in windows if w.verified and w.selectable and w.hwnd != main_hwnd
    ]
    eligible_ids = {w.hwnd for w in eligible}
    selected = set(current_hwnds) & eligible_ids
    added = 0
    safe_limit = max(0, int(limit))
    for window in eligible:
        if window.hwnd in selected:
            continue
        if len(selected) >= safe_limit:
            break
        selected.add(window.hwnd)
        added += 1
    return selected, added, len(eligible_ids - selected)


class SyncApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.cfg = AppConfig.load()
        self.theme_name = self.cfg.theme if self.cfg.theme in THEMES else THEME_LIGHT
        C.clear()
        C.update(THEMES[self.theme_name])
        self.dpi = winapi.get_system_dpi()
        self._scale = max(1.0, min(1.35, self.dpi / 96.0))
        try:
            self.tk.call("tk", "scaling", self.dpi / 72.0)
        except tk.TclError:
            pass

        self._setup_fonts()
        self._init_state()
        self.title("明日之后 · 多开同步器")
        self.configure(bg=C["bg"])
        try:
            icon = resource_path("assets", "app.ico")
            if icon.exists():
                self.iconbitmap(str(icon))
        except tk.TclError:
            pass
        self._build_ui()
        self._restore_geometry()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Map>", self._on_main_window_map)
        self.after(40, self._initial_refresh)
        self._tick_job = self.after(80, self._tick)
        self.after(0, self._install_render_guard)
        self.after(200, self._render_keepalive)
        self.after(80, self._maybe_show_risk_gate)

    # ------------------------------------------------------------------ 基础设施
    def S(self, value: float) -> int:
        return int(round(float(value) * self._scale))

    def _setup_fonts(self) -> None:
        families = set(tkfont.families(self))
        if "Microsoft YaHei UI" in families:
            family = "Microsoft YaHei UI"
        elif "Microsoft YaHei" in families:
            family = "Microsoft YaHei"
        else:
            family = "Segoe UI"
        self.font_family = family
        self.fonts = {
            "hero": tkfont.Font(self, family=family, size=20, weight="bold"),
            "sub": tkfont.Font(self, family=family, size=9),
            "section": tkfont.Font(self, family=family, size=12, weight="bold"),
            "body": tkfont.Font(self, family=family, size=10),
            "body_bold": tkfont.Font(self, family=family, size=10, weight="bold"),
            "small": tkfont.Font(self, family=family, size=9),
            "small_bold": tkfont.Font(self, family=family, size=9, weight="bold"),
            "tiny": tkfont.Font(self, family=family, size=8),
            "stat": tkfont.Font(self, family=family, size=16, weight="bold"),
            "button": tkfont.Font(self, family=family, size=10, weight="bold"),
            "log": tkfont.Font(self, family=family, size=9),
        }

    def _init_state(self) -> None:
        self.windows: list[WindowInfo] = []
        self.window_by_hwnd: dict[int, WindowInfo] = {}
        self.main_hwnd: int | None = None
        self.comp_hwnds: set[int] = set()
        self._manual_confirmed: set[tuple[int, int]] = set()
        self._win_sig: tuple | None = None
        self._comp_vars: dict[int, tk.BooleanVar] = {}
        self._row_widgets: dict[int, dict[str, tk.Widget]] = {}
        self._row_wheel_widgets: list[tk.Widget] = []
        self._engine: SyncEngine | None = None
        self._locked = False
        self._has_been_active = False
        self._inactive_notified = False
        self._validation_message = ""
        self._prev_f8 = False
        self._prev_f9 = False
        self._closing = False
        self._log_file_error_reported = False
        self._option_controls: list[tk.Widget] = []
        self._accepted_display = 0
        self._throttled_display = 0
        self._permission_logged = False
        self._initial_logged = False
        self._last_candidate_count = -1
        self._log_lines = 0
        self._last_status_key: tuple | None = None
        self._stat_cache: dict[str, str] = {}
        self._risk_gate_active = False
        self._risk_dialog: tk.Toplevel | None = None
        self._risk_accept_btn: tk.Button | None = None
        self._risk_count_label: tk.Label | None = None
        self._risk_deadline = 0.0
        self._risk_countdown_job: str | None = None
        self._render_guard_hwnd = 0
        self._render_keepalive_job: str | None = None
        self._tick_job: str | None = None
        self._settings_dialog: tk.Toplevel | None = None
        self._log_dialog: tk.Toplevel | None = None
        self._help_dialog: tk.Toplevel | None = None
        self._github_hovered = False
        self._github_photo_cache: dict[tuple[str, bool], tk.PhotoImage] = {}

    def _card(
        self,
        parent: tk.Widget,
        *,
        bg: str | None = None,
        border: str | None = None,
    ) -> tk.Frame:
        # 默认值必须在调用时解析；若写成 def _card(..., bg=C["card"])，它会在模块导入时
        # 绑定到浅色主题，切换主题后再新建的弹窗卡片就会残留浅色底。
        bg = C["card"] if bg is None else bg
        border = C["border"] if border is None else border
        return tk.Frame(
            parent,
            bg=bg,
            highlightbackground=border,
            highlightcolor=border,
            highlightthickness=1,
            bd=0,
        )

    def _button_palette(self, kind: str) -> dict[str, str]:
        palettes = {
            "primary": {
                "bg": C["blue"],
                "hover": C["blue_hover"],
                "fg": C["on_primary"],
                "disabled_bg": C["primary_disabled_bg"],
                "disabled_fg": C["primary_disabled_fg"],
            },
            "danger": {
                "bg": C["red"],
                "hover": C["red_hover"],
                "fg": C["on_danger"],
                "disabled_bg": C["danger_disabled_bg"],
                "disabled_fg": C["danger_disabled_fg"],
            },
            "secondary": {
                "bg": C["secondary_bg"],
                "hover": C["secondary_hover"],
                "fg": C["text"],
                "disabled_bg": C["secondary_disabled_bg"],
                "disabled_fg": C["secondary_disabled_fg"],
            },
            "warning": {
                "bg": C["warning_bg"],
                "hover": C["warning_hover"],
                "fg": C["warning_fg"],
                "disabled_bg": C["warning_disabled_bg"],
                "disabled_fg": C["warning_disabled_fg"],
            },
            "ghost": {
                "bg": C["card"],
                "hover": C["ghost_hover"],
                "fg": C["muted"],
                "disabled_bg": C["card"],
                "disabled_fg": C["ghost_disabled_fg"],
            },
        }
        return dict(palettes.get(kind, palettes["secondary"]))

    def _button(
        self,
        parent: tk.Widget,
        text: str,
        command,
        *,
        kind: str = "secondary",
        small: bool = False,
        padx: int | None = None,
        pady: int | None = None,
    ) -> tk.Button:
        palette = self._button_palette(kind)
        button = tk.Button(
            parent,
            text=text,
            command=command,
            font=self.fonts["small_bold"] if small else self.fonts["button"],
            bg=palette["bg"],
            fg=palette["fg"],
            activebackground=palette["hover"],
            activeforeground=palette["fg"],
            disabledforeground=palette["disabled_fg"],
            relief="flat",
            bd=0,
            highlightthickness=0,
            cursor="hand2",
            padx=self.S(padx if padx is not None else (10 if small else 18)),
            pady=self.S(pady if pady is not None else (4 if small else 8)),
        )
        button._sync_palette = palette  # type: ignore[attr-defined]
        button._sync_kind = kind  # type: ignore[attr-defined]
        button.bind("<Enter>", lambda _e, b=button: self._button_hover(b, True))
        button.bind("<Leave>", lambda _e, b=button: self._button_hover(b, False))
        return button

    @staticmethod
    def _button_hover(button: tk.Button, entered: bool) -> None:
        if str(button.cget("state")) == "disabled":
            return
        palette = button._sync_palette  # type: ignore[attr-defined]
        button.configure(bg=palette["hover"] if entered else palette["bg"])

    @staticmethod
    def _set_button_enabled(button: tk.Button, enabled: bool) -> None:
        palette = button._sync_palette  # type: ignore[attr-defined]
        if enabled:
            button.configure(
                state="normal",
                bg=palette["bg"],
                fg=palette["fg"],
                cursor="hand2",
            )
        else:
            button.configure(
                state="disabled",
                bg=palette["disabled_bg"],
                fg=palette["disabled_fg"],
                cursor="arrow",
            )

    def _option_radio(self, parent: tk.Widget, text: str, variable: tk.Variable, value: str, command) -> tk.Radiobutton:
        return tk.Radiobutton(
            parent,
            text=text,
            variable=variable,
            value=value,
            command=command,
            font=self.fonts["body"],
            bg=C["card"],
            fg=C["text"],
            activebackground=C["card"],
            activeforeground=C["text"],
            selectcolor=C["select"],
            disabledforeground=C["subtle"],
            highlightthickness=0,
            bd=0,
            padx=self.S(3),
            pady=self.S(1),
            cursor="hand2",
        )

    def _option_check(self, parent: tk.Widget, text: str, variable: tk.Variable, command) -> tk.Checkbutton:
        return tk.Checkbutton(
            parent,
            text=text,
            variable=variable,
            command=command,
            font=self.fonts["body"],
            bg=C["card"],
            fg=C["text"],
            activebackground=C["card"],
            activeforeground=C["text"],
            selectcolor=C["select"],
            disabledforeground=C["subtle"],
            highlightthickness=0,
            bd=0,
            padx=self.S(3),
            pady=self.S(1),
            cursor="hand2",
        )

    # ------------------------------------------------------------------ 界面搭建
    def _build_ui(self) -> None:
        self.mode_var = tk.StringVar(value=self.cfg.mode)
        self.rate_var = tk.StringVar(value=self.cfg.rate)
        self.sync_keyboard_var = tk.BooleanVar(value=self.cfg.sync_keyboard)
        self.sync_mouse_var = tk.BooleanVar(value=self.cfg.sync_mouse)
        self.sync_wheel_var = tk.BooleanVar(value=self.cfg.sync_wheel)
        self.main_var = tk.StringVar(value="")
        self._init_ttk_styles()

        container = tk.Frame(self, bg=C["bg"])
        container.pack(fill="both", expand=True, padx=self.S(22), pady=self.S(15))

        self._build_header(container)
        self._build_status(container)
        self._build_bottom(container)
        windows_card = self._build_windows_card(container)
        windows_card.pack(fill="both", expand=True, pady=(self.S(10), 0))
        self._build_log_dialog()
        self._apply_config_to_variables()

    def _init_ttk_styles(self) -> None:
        self._ttk_style = ttk.Style(self)
        try:
            self._ttk_style.theme_use("clam")
        except tk.TclError:
            pass
        self._apply_ttk_styles()

    def _apply_ttk_styles(self) -> None:
        """clam 主题支持自定义颜色，替换 Windows 原生白色滚动条以适配深色模式。"""
        style = getattr(self, "_ttk_style", None)
        if style is None:
            return
        style.configure(
            "Sync.Vertical.TScrollbar",
            troughcolor=C["bg"],
            background=C["secondary_bg"],
            bordercolor=C["bg"],
            lightcolor=C["secondary_bg"],
            darkcolor=C["secondary_bg"],
            arrowcolor=C["muted"],
            gripcount=0,
            arrowsize=self.S(10),
        )
        style.map(
            "Sync.Vertical.TScrollbar",
            background=[("active", C["secondary_hover"]), ("pressed", C["secondary_hover"])],
            arrowcolor=[("active", C["text"])],
        )
        style.configure(
            "SyncLog.Vertical.TScrollbar",
            troughcolor=C["log_bg"],
            background=C["log_select"],
            bordercolor=C["log_bg"],
            lightcolor=C["log_select"],
            darkcolor=C["log_select"],
            arrowcolor=C["log_fg"],
            gripcount=0,
            arrowsize=self.S(10),
        )
        style.map(
            "SyncLog.Vertical.TScrollbar",
            background=[("active", C["blue"]), ("pressed", C["blue"])],
            arrowcolor=[("active", C["text"])],
        )

    def _build_header(self, parent: tk.Frame) -> None:
        header = tk.Frame(parent, bg=C["bg"])
        header.pack(fill="x")
        left = tk.Frame(header, bg=C["bg"])
        left.pack(side="left", fill="x", expand=True)
        tk.Label(
            left,
            text="明日之后 · 多开同步器",
            font=self.fonts["hero"],
            bg=C["bg"],
            fg=C["text"],
        ).pack(anchor="w")
        tk.Label(
            left,
            text="本机键鼠输入同步 · 先选择窗口，再开始同步",
            font=self.fonts["sub"],
            bg=C["bg"],
            fg=C["muted"],
        ).pack(anchor="w", pady=(self.S(1), 0))

        right = tk.Frame(header, bg=C["bg"])
        right.pack(side="right", anchor="n")
        self.theme_btn = self._button(
            right,
            "",
            self._toggle_theme,
            kind="ghost",
            small=True,
            padx=self.S(10),
            pady=self.S(5),
        )
        self.theme_btn.grid(row=0, column=0, sticky="e", padx=(0, self.S(6)))
        self.permission_badge = tk.Label(
            right,
            text="检查权限…",
            font=self.fonts["small_bold"],
            bg=C["badge_bg"],
            fg=C["muted"],
            padx=self.S(10),
            pady=self.S(5),
        )
        self.permission_badge.grid(row=0, column=2, sticky="e")
        self.admin_btn = self._button(
            right,
            "以管理员身份重启",
            self._restart_as_admin,
            kind="warning",
            small=True,
            padx=self.S(10),
            pady=self.S(5),
        )
        self.admin_btn.grid(row=0, column=1, sticky="e", padx=(0, self.S(8)))
        self.admin_btn.grid_remove()
        self._update_theme_button()

    def _build_status(self, parent: tk.Frame) -> None:
        card = self._card(parent)
        card.pack(fill="x", pady=(self.S(12), self.S(11)))
        inner = tk.Frame(card, bg=C["card"])
        inner.pack(fill="x", padx=self.S(18), pady=(self.S(13), self.S(8)))
        inner.grid_columnconfigure(0, weight=1)

        left = tk.Frame(inner, bg=C["card"])
        left.grid(row=0, column=0, sticky="w")
        self.status_dot = tk.Canvas(
            left,
            width=self.S(22),
            height=self.S(22),
            bg=C["card"],
            highlightthickness=0,
        )
        self.status_dot.pack(side="left", anchor="n", padx=(0, self.S(10)), pady=self.S(2))
        self._dot_item = self.status_dot.create_oval(
            self.S(5), self.S(5), self.S(17), self.S(17), fill=C["subtle"], outline=""
        )
        text_frame = tk.Frame(left, bg=C["card"])
        text_frame.pack(side="left", fill="x")
        self.status_title = tk.Label(
            text_frame,
            text="待机",
            font=self.fonts["section"],
            bg=C["card"],
            fg=C["text"],
            anchor="w",
        )
        self.status_title.pack(anchor="w")
        self.status_detail = tk.Label(
            text_frame,
            text="选择主窗口和至少一个副窗口，再点击“开始同步”。",
            font=self.fonts["small"],
            bg=C["card"],
            fg=C["muted"],
            anchor="w",
            justify="left",
            wraplength=self.S(500),
        )
        self.status_detail.pack(anchor="w", pady=(self.S(2), 0))

        stats = tk.Frame(inner, bg=C["card"])
        stats.grid(row=0, column=1, sticky="e", padx=(self.S(12), 0))
        self.stat_value_labels: dict[str, tk.Label] = {}
        for key, caption in (
            ("accepted", "已同步动作"),
            ("throttled", "限频丢弃"),
            ("companions", "副窗口"),
        ):
            block = tk.Frame(stats, bg=C["card"])
            block.pack(side="left", padx=(self.S(18), 0))
            value_label = tk.Label(
                block,
                text="0",
                font=self.fonts["stat"],
                bg=C["card"],
                fg=C["text"],
            )
            value_label.pack(anchor="e")
            tk.Label(
                block,
                text=caption,
                font=self.fonts["tiny"],
                bg=C["card"],
                fg=C["muted"],
            ).pack(anchor="e")
            self.stat_value_labels[key] = value_label

    def _build_windows_card(self, parent: tk.Frame) -> tk.Frame:
        card = self._card(parent)
        header = tk.Frame(card, bg=C["card"])
        header.pack(fill="x", padx=self.S(16), pady=(self.S(11), 0))
        tk.Label(
            header,
            text="选择窗口",
            font=self.fonts["section"],
            bg=C["card"],
            fg=C["text"],
        ).pack(side="left")
        self.window_count_label = tk.Label(
            header,
            text="",
            font=self.fonts["small"],
            bg=C["card"],
            fg=C["muted"],
        )
        self.window_count_label.pack(side="left", padx=(self.S(10), 0))
        self.refresh_btn = self._button(
            header, "刷新", self._manual_refresh, small=True, padx=self.S(9), pady=self.S(4)
        )
        self.refresh_btn.pack(side="right")
        self.lab_btn = self._button(
            header, "安全测试窗口", self._launch_lab, small=True, padx=self.S(9), pady=self.S(4)
        )
        self.lab_btn.pack(side="right", padx=(0, self.S(6)))
        self.select_all_btn = self._button(
            header,
            "全选副窗",
            self._select_all_companions,
            small=True,
            padx=self.S(11),
            pady=self.S(4),
        )
        self.select_all_btn.pack(side="right", padx=(0, self.S(6)))

        tk.Label(
            card,
            text=f"点每行的“主”选 1 个主窗口，点“副”勾选；也可点“全选副窗”一次勾选其余已确认窗口（最多 {MAX_COMPANIONS} 个）。",
            font=self.fonts["small"],
            bg=C["card"],
            fg=C["muted"],
            justify="left",
            anchor="w",
            wraplength=self.S(760),
        ).pack(fill="x", padx=self.S(16), pady=(self.S(3), self.S(6)))

        footer = tk.Frame(card, bg=C["card"])
        footer.pack(side="bottom", fill="x", padx=self.S(16), pady=(self.S(3), self.S(9)))
        self.selection_summary = tk.Label(
            footer,
            text="已选：主窗 0 个 · 副窗 0 个",
            font=self.fonts["small_bold"],
            bg=C["card"],
            fg=C["accent_text"],
            anchor="w",
        )
        self.selection_summary.pack(side="left")
        tk.Label(
            footer,
            text="宽高比需一致 · 最小化窗口请先还原 · 状态变化后点“刷新”",
            font=self.fonts["tiny"],
            bg=C["card"],
            fg=C["subtle"],
            anchor="e",
        ).pack(side="right")

        list_frame = tk.Frame(card, bg=C["card"])
        list_frame.pack(fill="both", expand=True, padx=self.S(8), pady=(0, self.S(2)))
        self.win_canvas = tk.Canvas(
            list_frame,
            bg=C["card"],
            highlightthickness=0,
            bd=0,
            height=self.S(330),
        )
        self.win_canvas.pack(side="left", fill="both", expand=True)
        self.win_scrollbar = ttk.Scrollbar(
            list_frame,
            orient="vertical",
            command=self.win_canvas.yview,
            style="Sync.Vertical.TScrollbar",
        )
        self.win_scrollbar.pack(side="right", fill="y")
        self.win_canvas.configure(yscrollcommand=self.win_scrollbar.set)
        self.win_inner = tk.Frame(self.win_canvas, bg=C["card"])
        self._win_window_id = self.win_canvas.create_window(
            (0, 0), window=self.win_inner, anchor="nw"
        )
        self.win_inner.bind(
            "<Configure>",
            lambda _e: self.win_canvas.configure(scrollregion=self.win_canvas.bbox("all")),
        )
        self.win_canvas.bind(
            "<Configure>",
            lambda e: self.win_canvas.itemconfigure(self._win_window_id, width=e.width),
        )
        self.win_canvas.bind("<MouseWheel>", self._on_window_list_wheel)

        return card

    def _build_bottom(self, parent: tk.Frame) -> None:
        bottom = tk.Frame(parent, bg=C["bg"])
        bottom.pack(side="bottom", fill="x", pady=(self.S(10), 0))
        left = tk.Frame(bottom, bg=C["bg"])
        left.pack(side="left", fill="x", expand=True)
        tools = tk.Frame(left, bg=C["bg"])
        tools.pack(anchor="w")
        self.settings_btn = self._button(
            tools,
            "同步设置…",
            self._show_settings_dialog,
            small=True,
            padx=self.S(12),
            pady=self.S(6),
        )
        self.settings_btn.pack(side="left")
        self.log_btn = self._button(
            tools,
            "运行日志…",
            self._show_log_dialog,
            small=True,
            padx=self.S(12),
            pady=self.S(6),
        )
        self.log_btn.pack(side="left", padx=(self.S(6), 0))
        self.help_btn = self._button(
            tools,
            "使用说明与风险提示…",
            self._show_help_dialog,
            small=True,
            padx=self.S(12),
            pady=self.S(6),
        )
        self.help_btn.pack(side="left", padx=(self.S(6), 0))
        self.settings_summary = tk.Label(
            left,
            text="",
            font=self.fonts["small"],
            bg=C["bg"],
            fg=C["muted"],
            anchor="w",
        )
        self.settings_summary.pack(anchor="w", pady=(self.S(7), 0))
        tk.Label(
            left,
            text="多账号同步可能违反游戏规则 · 使用前请阅读“使用说明与风险提示”",
            font=self.fonts["tiny"],
            bg=C["bg"],
            fg=C["subtle"],
            anchor="w",
        ).pack(anchor="w", pady=(self.S(2), 0))
        github_icon = self._github_icon_image(self.theme_name, False)
        self.github_link = tk.Label(
            left,
            text="GitHub",
            image=github_icon,
            compound="left",
            font=self.fonts["small"],
            bg=C["bg"],
            fg=C["muted"],
            cursor="hand2",
            anchor="w",
            bd=0,
            highlightthickness=0,
        )
        self.github_link.pack(anchor="w", pady=(self.S(4), 0))
        self.github_link.bind("<Button-1>", self._open_github)
        self.github_link.bind("<Enter>", lambda _e: self._set_github_hover(True))
        self.github_link.bind("<Leave>", lambda _e: self._set_github_hover(False))

        actions = tk.Frame(bottom, bg=C["bg"])
        actions.pack(side="right", anchor="s")
        self.start_btn = self._button(
            actions,
            "开始同步  Ctrl+Alt+F8",
            lambda: self._start_sync(source="button"),
            kind="primary",
            padx=self.S(16),
            pady=self.S(8),
        )
        self.start_btn.pack(side="right")
        self.stop_btn = self._button(
            actions,
            "停止  Ctrl+Alt+F9",
            self._emergency_stop,
            kind="danger",
            padx=self.S(15),
            pady=self.S(8),
        )
        self.stop_btn.pack(side="right", padx=(0, self.S(8)))
        self._set_button_enabled(self.stop_btn, False)

    def _open_github(self, _event=None) -> str:
        try:
            webbrowser.open(GITHUB_URL)
        except Exception:
            pass
        return "break"

    def _github_icon_image(self, theme: str, hovered: bool) -> tk.PhotoImage | None:
        key = (theme, hovered)
        cached = self._github_photo_cache.get(key)
        if cached is not None:
            return cached
        suffix = "-hover" if hovered else ""
        path = resource_path("assets", f"github-mark-{theme}{suffix}.png")
        try:
            image = tk.PhotoImage(master=self, file=str(path))
        except (tk.TclError, OSError):
            return None
        self._github_photo_cache[key] = image
        return image

    def _set_github_hover(self, hovered: bool) -> None:
        self._github_hovered = hovered
        if not hasattr(self, "github_link"):
            return
        try:
            image = self._github_icon_image(self.theme_name, hovered)
            if image is not None:
                self.github_link.configure(image=image)
            self.github_link.configure(fg=C["accent_text"] if hovered else C["muted"])
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ 日夜双主题（shadcn 语义色板）
    def _update_theme_button(self) -> None:
        if not hasattr(self, "theme_btn"):
            return
        text = "浅色模式" if self.theme_name == "dark" else "深色模式"
        self.theme_btn.configure(text=text)

    def _toggle_theme(self) -> None:
        if getattr(self, "_risk_gate_active", False):
            return
        self._set_theme("light" if self.theme_name == "dark" else "dark")

    def _iter_widget_tree(self):
        """深度优先遍历根窗口及所有 Toplevel/子控件（含隐藏的弹窗）。"""
        stack: list[tk.Widget] = [self]
        while stack:
            widget = stack.pop()
            yield widget
            try:
                stack.extend(widget.winfo_children())
            except tk.TclError:
                pass

    def _apply_theme_to_widgets(self, old: dict[str, str]) -> None:
        """把旧色板的颜色按“角色”映射到新色板，覆盖所有主窗与弹窗控件。"""
        old_roles = {value.upper(): role for role, value in old.items()}
        for widget in list(self._iter_widget_tree()):
            for option in THEME_COLOR_OPTIONS:
                try:
                    value = str(widget.cget(option))
                except tk.TclError:
                    continue
                role = old_roles.get(value.upper())
                if role is None:
                    continue
                try:
                    widget.configure(**{option: C[role]})
                except tk.TclError:
                    pass
            if isinstance(widget, tk.Canvas):
                for item in widget.find_all():
                    for option in ("fill", "outline"):
                        try:
                            value = str(widget.itemcget(item, option))
                        except tk.TclError:
                            continue
                        role = old_roles.get(value.upper())
                        if role is not None:
                            try:
                                widget.itemconfigure(item, **{option: C[role]})
                            except tk.TclError:
                                pass
            kind = getattr(widget, "_sync_kind", None)
            if kind is not None:
                palette = self._button_palette(kind)
                widget._sync_palette = palette  # type: ignore[attr-defined]
                try:
                    if str(widget.cget("state")) == "disabled":
                        widget.configure(bg=palette["disabled_bg"], fg=palette["disabled_fg"])
                    else:
                        widget.configure(bg=palette["bg"], fg=palette["fg"])
                except tk.TclError:
                    pass

    def _apply_log_tag_colors(self) -> None:
        if not hasattr(self, "log_text"):
            return
        try:
            self.log_text.tag_configure("info", foreground=C["log_fg"])
            self.log_text.tag_configure("ok", foreground=C["log_ok"])
            self.log_text.tag_configure("warn", foreground=C["log_warn"])
            self.log_text.tag_configure("error", foreground=C["log_err"])
        except tk.TclError:
            pass

    def _set_theme(self, theme: str, *, persist: bool = True) -> None:
        theme = theme if theme in THEMES else THEME_LIGHT
        old = dict(C)
        new = THEMES[theme]
        self.theme_name = theme
        self.cfg.theme = theme
        if old != new:
            C.clear()
            C.update(new)
            self._apply_theme_to_widgets(old)
            self._apply_log_tag_colors()
            self._apply_ttk_styles()
            self._last_status_key = None
            self._set_github_hover(self._github_hovered)
            self._update_theme_button()
            if hasattr(self, "_option_controls"):
                self._refresh_option_hints()
            for widget in list(self._iter_widget_tree()):
                if isinstance(widget, (tk.Tk, tk.Toplevel)):
                    try:
                        if widget.winfo_exists():
                            self._harden_window_painting(widget)
                    except tk.TclError:
                        pass
            if self._engine is not None:
                self._tick_engine_status()
            else:
                self._update_idle_status()
        if persist:
            self._save_config(quiet=True)

    # ------------------------------------------------------------------ 渲染保活（防切出切回黑框）
    def _harden_window_painting(self, widget) -> int:
        """给窗口类设置浅色擦除画刷并关闭 DWM 过渡，返回根 HWND。"""
        try:
            widget.update_idletasks()
            hwnd = int(widget.wm_frame(), 16)
            if not hwnd:
                return 0
            bg = self.cget("bg")
            red, green, blue = (int(bg[i : i + 2], 16) for i in (1, 3, 5))
            winapi.set_window_class_background(hwnd, red, green, blue)
            winapi.disable_dwm_transitions(hwnd)
            winapi.set_window_dark_mode(hwnd, self.theme_name == "dark")
            return hwnd
        except Exception:
            return 0

    def _install_render_guard(self) -> None:
        if self._closing:
            return
        self._render_guard_hwnd = self._harden_window_painting(self)

    def _on_main_window_map(self, event=None) -> None:
        if event is not None and event.widget is not self:
            return
        if self._closing:
            return
        try:
            self.after_idle(self._repaint_main_after_restore)
        except tk.TclError:
            pass

    def _repaint_main_after_restore(self) -> None:
        if self._closing:
            return
        try:
            if self.state() == "iconic" or not self.winfo_viewable():
                return
        except tk.TclError:
            return
        hwnd = self._render_guard_hwnd or self._harden_window_painting(self)
        if hwnd:
            winapi.redraw_window_now(hwnd)

    def _render_keepalive(self) -> None:
        """主窗口在后台/被遮挡时仍持续强制重绘，保持 DWM 表面始终有完整内容。

        只在主窗口可见、未最小化、且前台不是本程序自己的窗口时运行；每 120 ms
        一次，仅调用 RedrawWindow，不枚举窗口、不重建列表、不写日志。最小化时
        跳过（系统不会绘制最小化窗口）；还原时由 <Map> 立即触发一次全量重绘。
        """
        self._render_keepalive_job = None
        if self._closing:
            return
        try:
            hwnd = self._render_guard_hwnd or self._harden_window_painting(self)
            if hwnd and self.state() != "iconic" and self.winfo_viewable():
                fg = winapi.foreground_root_window()
                own = {hwnd}
                for dialog in (
                    self._settings_dialog,
                    self._log_dialog,
                    self._help_dialog,
                    self._risk_dialog,
                ):
                    if dialog is None:
                        continue
                    try:
                        if dialog.winfo_exists() and dialog.winfo_viewable():
                            own.add(int(dialog.wm_frame(), 16))
                    except tk.TclError:
                        pass
                if fg and fg not in own:
                    winapi.redraw_window_now(hwnd)
        except Exception:
            pass
        if not self._closing:
            try:
                self._render_keepalive_job = self.after(RENDER_KEEPALIVE_MS, self._render_keepalive)
            except tk.TclError:
                pass

    # ------------------------------------------------------------------ 首次启动风险确认
    def _maybe_show_risk_gate(self) -> None:
        if self._closing or self._risk_gate_active:
            return
        if self.cfg.risk_ack_version >= RISK_ACK_VERSION:
            return
        self._risk_gate_active = True
        try:
            if self._engine is not None:
                self._stop_sync("首次使用需先阅读风险提示", level="info")
        except Exception:
            pass
        dialog = tk.Toplevel(self)
        dialog.withdraw()
        dialog.title("使用前请阅读：风险与使用边界")
        dialog.configure(bg=C["bg"])
        dialog.transient(self)
        dialog.resizable(False, False)
        try:
            icon = resource_path("assets", "app.ico")
            if icon.exists():
                dialog.iconbitmap(str(icon))
        except tk.TclError:
            pass
        dialog.protocol("WM_DELETE_WINDOW", self._decline_risk_gate)
        dialog.bind("<Escape>", lambda _e: "break")
        self._risk_dialog = dialog

        body = tk.Frame(dialog, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=self.S(24), pady=self.S(18))
        tk.Label(
            body,
            text="使用前请阅读风险提示",
            font=self.fonts["hero"],
            bg=C["bg"],
            fg=C["text"],
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            body,
            text="这是本机键鼠输入同步工具：只把你手动输入的操作投递到所选副窗口，不参与游戏进程。",
            font=self.fonts["sub"],
            bg=C["bg"],
            fg=C["muted"],
            anchor="w",
            justify="left",
            wraplength=self.S(660),
        ).pack(anchor="w", pady=(self.S(3), self.S(10)))

        risk_card = self._card(body, bg=C["amber_bg"], border=C["amber_border"])
        risk_card.pack(fill="x")
        risk_inner = tk.Frame(risk_card, bg=C["amber_bg"])
        risk_inner.pack(fill="x", padx=self.S(16), pady=self.S(12))
        tk.Label(
            risk_inner,
            text="风险提示：可能违反游戏规则，账号可能被限制或封禁",
            font=self.fonts["body_bold"],
            bg=C["amber_bg"],
            fg=C["amber"],
            anchor="w",
            justify="left",
            wraplength=self.S(640),
        ).pack(anchor="w")
        risk_lines = [
            "多账号同步操作可能违反《明日之后》或平台规则，账号可能被限制、封禁。本工具不保证“防封”，也不对封号或任何损失作出保证。",
            "只使用你本人有权使用的账号，并请先评估自己能否承受风险；高价值账号、竞技、交易、组队等敏感场景请勿使用。",
            "第三方同步工具仍可能被游戏视为异常输入。如需多账号做相同操作，优先使用游戏或模拟器官方自带的同步器。",
        ]
        for text in risk_lines:
            row = tk.Frame(risk_inner, bg=C["amber_bg"])
            row.pack(fill="x", pady=(self.S(5), 0))
            tk.Label(
                row, text="•", font=self.fonts["body_bold"], bg=C["amber_bg"], fg=C["amber"]
            ).pack(side="left", anchor="n", padx=(0, self.S(6)))
            tk.Label(
                row,
                text=text,
                font=self.fonts["body"],
                bg=C["amber_bg"],
                fg=C["amber_text"],
                justify="left",
                anchor="w",
                wraplength=self.S(628),
            ).pack(side="left", fill="x", expand=True)

        rules_card = self._card(body)
        rules_card.pack(fill="x", pady=(self.S(10), 0))
        rules_inner = tk.Frame(rules_card, bg=C["card"])
        rules_inner.pack(fill="x", padx=self.S(16), pady=self.S(11))
        tk.Label(
            rules_inner,
            text="本工具做什么、不做什么",
            font=self.fonts["body_bold"],
            bg=C["card"],
            fg=C["text"],
            anchor="w",
        ).pack(anchor="w")
        rule_lines = [
            "只做：读取窗口元数据、低级键鼠监听、Windows 窗口消息 / SendInput 投递、配置和日志的本地读写。",
            "不做：读游戏内存、注入 DLL、修改游戏文件、抓包改包、驱动级输入、自动挂机或脚本化操作；不提供反检测、不绕过反作弊。",
            "不保证：不保证不被判定异常、不被封号，也不保证在每个游戏版本或战斗中有效。限频是为了稳定，不是伪装真人。",
            "你可以关闭本窗口退出程序，不使用本工具。",
        ]
        for text in rule_lines:
            tk.Label(
                rules_inner,
                text="• " + text,
                font=self.fonts["small"],
                bg=C["card"],
                fg=C["muted"],
                justify="left",
                anchor="w",
                wraplength=self.S(640),
            ).pack(fill="x", anchor="w", pady=(self.S(4), 0))

        footer = tk.Frame(body, bg=C["bg"])
        footer.pack(fill="x", side="bottom", pady=(self.S(12), 0))
        self._risk_count_label = tk.Label(
            body,
            text="请仔细阅读以上提示，5 秒后可以继续…",
            font=self.fonts["small_bold"],
            bg=C["bg"],
            fg=C["accent_text"],
            anchor="w",
        )
        self._risk_count_label.pack(fill="x", side="bottom", anchor="w", pady=(self.S(8), 0))
        self._risk_accept_btn = self._button(
            footer,
            "我已阅读并同意，继续使用",
            self._accept_risk_gate,
            kind="primary",
            padx=self.S(18),
            pady=self.S(8),
        )
        self._risk_accept_btn.pack(side="right")
        self._set_button_enabled(self._risk_accept_btn, False)
        self._button(
            footer,
            "不同意，退出程序",
            self._decline_risk_gate,
            small=True,
            padx=self.S(12),
            pady=self.S(8),
        ).pack(side="right", padx=(0, self.S(8)))

        try:
            self.attributes("-disabled", True)
        except tk.TclError:
            pass
        self._show_dialog(dialog, 720, 650)
        self._harden_window_painting(dialog)
        dialog.grab_set()
        try:
            dialog.focus_force()
            dialog.lift()
        except tk.TclError:
            pass
        self._risk_deadline = time.monotonic() + RISK_DWELL_SECONDS
        self._risk_countdown_job = self.after(100, self._update_risk_countdown)

    def _update_risk_countdown(self) -> None:
        self._risk_countdown_job = None
        if not self._risk_gate_active:
            return
        dialog = self._risk_dialog
        if dialog is None:
            return
        try:
            if not dialog.winfo_exists():
                return
        except tk.TclError:
            return
        remaining = self._risk_deadline - time.monotonic()
        if remaining > 0:
            seconds = int(remaining) + 1
            if self._risk_count_label is not None:
                self._risk_count_label.configure(
                    text=f"请仔细阅读以上风险与边界提示，{seconds} 秒后可以继续…"
                )
            try:
                self._risk_countdown_job = self.after(100, self._update_risk_countdown)
            except tk.TclError:
                pass
            return
        if self._risk_count_label is not None:
            self._risk_count_label.configure(
                text="已满 5 秒：点击“我已阅读并同意”继续，或关闭窗口退出。"
            )
        if self._risk_accept_btn is not None:
            self._set_button_enabled(self._risk_accept_btn, True)
            self._risk_accept_btn.configure(text="我已阅读并同意，继续使用")

    def _close_risk_dialog(self) -> None:
        self._risk_gate_active = False
        if self._risk_countdown_job is not None:
            try:
                self.after_cancel(self._risk_countdown_job)
            except tk.TclError:
                pass
            self._risk_countdown_job = None
        dialog = self._risk_dialog
        self._risk_dialog = None
        self._risk_accept_btn = None
        self._risk_count_label = None
        if dialog is not None:
            try:
                dialog.grab_release()
            except tk.TclError:
                pass
            try:
                dialog.destroy()
            except tk.TclError:
                pass
        try:
            self.attributes("-disabled", False)
        except tk.TclError:
            pass

    def _accept_risk_gate(self) -> None:
        if not self._risk_gate_active:
            return
        if time.monotonic() < self._risk_deadline:
            # 5 秒阅读停留时间未到，不接受任何脚本/键盘绕过。
            return
        self.cfg.risk_ack_version = RISK_ACK_VERSION
        self._close_risk_dialog()
        self._save_config(quiet=True)
        self._log("已确认首次使用风险提示，继续使用。", "info")
        try:
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass

    def _decline_risk_gate(self) -> None:
        if not self._risk_gate_active:
            return
        self._risk_gate_active = False
        if self._risk_countdown_job is not None:
            try:
                self.after_cancel(self._risk_countdown_job)
            except tk.TclError:
                pass
            self._risk_countdown_job = None
        self._on_close()

    # ------------------------------------------------------------------ 弹窗
    def _make_dialog(self, title: str) -> tk.Toplevel:
        dialog = tk.Toplevel(self)
        dialog.withdraw()
        dialog.title(title)
        dialog.configure(bg=C["bg"])
        dialog.transient(self)
        try:
            icon = resource_path("assets", "app.ico")
            if icon.exists():
                dialog.iconbitmap(str(icon))
        except tk.TclError:
            pass
        dialog.protocol("WM_DELETE_WINDOW", lambda d=dialog: self._hide_dialog(d))
        dialog.bind("<Escape>", lambda _e, d=dialog: self._hide_dialog(d))
        return dialog

    def _hide_dialog(self, dialog: tk.Toplevel) -> None:
        try:
            dialog.withdraw()
            self.focus_set()
        except tk.TclError:
            pass

    def _show_dialog(self, dialog: tk.Toplevel, width: int, height: int) -> None:
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        width = min(self.S(width), max(self.S(320), screen_w - self.S(60)))
        height = min(self.S(height), max(self.S(260), screen_h - self.S(100)))
        try:
            rx, ry = self.winfo_rootx(), self.winfo_rooty()
            rw, rh = self.winfo_width(), self.winfo_height()
        except tk.TclError:
            rx, ry, rw, rh = 0, 0, screen_w, screen_h
        x = rx + max(0, (rw - width) // 2)
        y = ry + max(0, (rh - height) // 2)
        x = max(self.S(10), min(x, screen_w - width - self.S(10)))
        y = max(self.S(10), min(y, screen_h - height - self.S(60)))
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        dialog.deiconify()
        self._harden_window_painting(dialog)
        dialog.lift()
        try:
            dialog.focus_set()
        except tk.TclError:
            pass

    def _update_settings_summary(self) -> None:
        if not hasattr(self, "settings_summary"):
            return
        mode = "前台轮转（实验性）" if self.mode_var.get() == "foreground" else "后台消息"
        rate = get_rate_profile(self.rate_var.get())
        content: list[str] = []
        if self.sync_keyboard_var.get():
            content.append("键盘")
        if self.sync_mouse_var.get():
            content.append("鼠标")
        if self.sync_wheel_var.get():
            content.append("滚轮")
        content_text = " / ".join(content) if content else "全部关闭"
        self.settings_summary.configure(
            text=f"当前设置：{mode} · {rate.label.split(' · ')[0]} {rate.per_second:g} 次/秒 · {content_text}"
        )

    def _apply_option_control_states(self) -> None:
        state = "disabled" if self._locked else "normal"
        for control in getattr(self, "_option_controls", []):
            try:
                control.configure(state=state)
            except tk.TclError:
                pass

    def _build_log_dialog(self) -> None:
        dialog = self._make_dialog("运行日志")
        self._log_dialog = dialog
        dialog.minsize(self.S(640), self.S(380))
        body = tk.Frame(dialog, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=self.S(18), pady=self.S(14))
        header = tk.Frame(body, bg=C["bg"])
        header.pack(fill="x")
        heading = tk.Frame(header, bg=C["bg"])
        heading.pack(side="left", fill="x", expand=True)
        tk.Label(
            heading,
            text="运行日志",
            font=self.fonts["section"],
            bg=C["bg"],
            fg=C["text"],
        ).pack(anchor="w")
        tk.Label(
            heading,
            text="只显示计数与错误摘要，不记录具体按键、坐标或游戏内容。",
            font=self.fonts["small"],
            bg=C["bg"],
            fg=C["muted"],
        ).pack(anchor="w", pady=(self.S(2), 0))
        self.clear_log_btn = self._button(
            header,
            "清空显示",
            self._clear_log,
            kind="ghost",
            small=True,
            padx=self.S(10),
            pady=self.S(6),
        )
        self.clear_log_btn.pack(side="right")

        text_frame = tk.Frame(body, bg=C["log_bg"])
        text_frame.pack(fill="both", expand=True, pady=(self.S(9), self.S(8)))
        self.log_text = tk.Text(
            text_frame,
            bg=C["log_bg"],
            fg=C["log_fg"],
            insertbackground=C["log_fg"],
            selectbackground=C["log_select"],
            font=self.fonts["log"],
            relief="flat",
            bd=0,
            highlightthickness=0,
            wrap="word",
            padx=self.S(10),
            pady=self.S(8),
            height=20,
            width=80,
            state="disabled",
        )
        self.log_text.pack(side="left", fill="both", expand=True)
        self.log_scrollbar = ttk.Scrollbar(
            text_frame,
            orient="vertical",
            command=self.log_text.yview,
            style="SyncLog.Vertical.TScrollbar",
        )
        self.log_scrollbar.pack(side="right", fill="y")
        self.log_text.configure(yscrollcommand=self.log_scrollbar.set)
        self.log_text.tag_configure("info", foreground=C["log_fg"])
        self.log_text.tag_configure("ok", foreground=C["log_ok"])
        self.log_text.tag_configure("warn", foreground=C["log_warn"])
        self.log_text.tag_configure("error", foreground=C["log_err"])

        footer = tk.Frame(body, bg=C["bg"])
        footer.pack(fill="x")
        tk.Label(
            footer,
            text=f"日志文件：{log_path()}",
            font=self.fonts["tiny"],
            bg=C["bg"],
            fg=C["subtle"],
            anchor="w",
        ).pack(side="left")
        self.close_log_btn = self._button(
            footer,
            "关闭",
            lambda: self._hide_dialog(dialog),
            small=True,
            padx=self.S(14),
            pady=self.S(6),
        )
        self.close_log_btn.pack(side="right")

    def _build_settings_dialog(self) -> None:
        dialog = self._make_dialog("同步设置")
        self._settings_dialog = dialog
        dialog.minsize(self.S(600), self.S(470))
        body = tk.Frame(dialog, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=self.S(20), pady=self.S(15))
        tk.Label(
            body,
            text="同步设置",
            font=self.fonts["section"],
            bg=C["bg"],
            fg=C["text"],
        ).pack(anchor="w")
        tk.Label(
            body,
            text="修改后自动保存；同步进行中时选项会锁定。",
            font=self.fonts["small"],
            bg=C["bg"],
            fg=C["muted"],
        ).pack(anchor="w", pady=(self.S(2), 0))

        mode_card = self._card(body)
        mode_card.pack(fill="x", pady=(self.S(12), 0))
        mode_inner = tk.Frame(mode_card, bg=C["card"])
        mode_inner.pack(fill="x", padx=self.S(16), pady=self.S(11))
        tk.Label(
            mode_inner,
            text="投递方式",
            font=self.fonts["body_bold"],
            bg=C["card"],
            fg=C["text"],
        ).pack(anchor="w")
        mode_opts = tk.Frame(mode_inner, bg=C["card"])
        mode_opts.pack(fill="x", pady=(self.S(4), 0))
        self.mode_bg_rb = self._option_radio(
            mode_opts, "后台消息（推荐）", self.mode_var, "background", self._on_mode_change
        )
        self.mode_bg_rb.pack(anchor="w")
        self.mode_fg_rb = self._option_radio(
            mode_opts, "前台轮转（实验性）", self.mode_var, "foreground", self._on_mode_change
        )
        self.mode_fg_rb.pack(anchor="w", pady=(self.S(2), 0))
        self.mode_hint = tk.Label(
            mode_inner,
            text="",
            font=self.fonts["small"],
            bg=C["card"],
            fg=C["muted"],
            justify="left",
            anchor="w",
            wraplength=self.S(610),
        )
        self.mode_hint.pack(fill="x", pady=(self.S(5), 0))

        rate_card = self._card(body)
        rate_card.pack(fill="x", pady=(self.S(8), 0))
        rate_inner = tk.Frame(rate_card, bg=C["card"])
        rate_inner.pack(fill="x", padx=self.S(16), pady=self.S(11))
        tk.Label(
            rate_inner,
            text="频率上限",
            font=self.fonts["body_bold"],
            bg=C["card"],
            fg=C["text"],
        ).pack(anchor="w")
        rate_opts = tk.Frame(rate_inner, bg=C["card"])
        rate_opts.pack(fill="x", pady=(self.S(5), 0))
        self.rate_radios: dict[str, tk.Radiobutton] = {}
        for key, label in (
            ("conservative", "保守 3 次/秒"),
            ("balanced", "均衡 5 次/秒"),
            ("smooth", "流畅 8 次/秒"),
        ):
            rb = self._option_radio(
                rate_opts, label, self.rate_var, key, self._on_rate_change
            )
            rb.pack(side="left", padx=(0, self.S(8)))
            self.rate_radios[key] = rb
        self.rate_hint = tk.Label(
            rate_inner,
            text="",
            font=self.fonts["small"],
            bg=C["card"],
            fg=C["muted"],
            justify="left",
            anchor="w",
            wraplength=self.S(610),
        )
        self.rate_hint.pack(fill="x", pady=(self.S(5), 0))

        action_card = self._card(body)
        action_card.pack(fill="x", pady=(self.S(8), 0))
        action_inner = tk.Frame(action_card, bg=C["card"])
        action_inner.pack(fill="x", padx=self.S(16), pady=self.S(11))
        tk.Label(
            action_inner,
            text="同步内容",
            font=self.fonts["body_bold"],
            bg=C["card"],
            fg=C["text"],
        ).pack(anchor="w")
        action_opts = tk.Frame(action_inner, bg=C["card"])
        action_opts.pack(fill="x", pady=(self.S(4), 0))
        self.keyboard_cb = self._option_check(
            action_opts, "键盘", self.sync_keyboard_var, self._on_setting_change
        )
        self.keyboard_cb.pack(side="left")
        self.mouse_cb = self._option_check(
            action_opts, "鼠标点击 / 拖动", self.sync_mouse_var, self._on_setting_change
        )
        self.mouse_cb.pack(side="left", padx=(self.S(6), 0))
        self.wheel_cb = self._option_check(
            action_opts, "滚轮", self.sync_wheel_var, self._on_setting_change
        )
        self.wheel_cb.pack(side="left", padx=(self.S(6), 0))

        self._option_controls = [
            self.mode_bg_rb,
            self.mode_fg_rb,
            *self.rate_radios.values(),
            self.keyboard_cb,
            self.mouse_cb,
            self.wheel_cb,
        ]
        self._refresh_option_hints()
        self._apply_option_control_states()

        footer = tk.Frame(body, bg=C["bg"])
        footer.pack(fill="x", pady=(self.S(12), 0))
        tk.Label(
            footer,
            text="设置会自动保存",
            font=self.fonts["tiny"],
            bg=C["bg"],
            fg=C["subtle"],
        ).pack(side="left")
        self.close_settings_btn = self._button(
            footer,
            "关闭设置",
            lambda: self._hide_dialog(dialog),
            small=True,
            padx=self.S(14),
            pady=self.S(6),
        )
        self.close_settings_btn.pack(side="right")

    def _show_settings_dialog(self) -> None:
        if self._settings_dialog is None or not self._settings_dialog.winfo_exists():
            self._build_settings_dialog()
        else:
            self._refresh_option_hints()
            self._apply_option_control_states()
        self._show_dialog(self._settings_dialog, 720, 600)

    def _show_log_dialog(self) -> None:
        if self._log_dialog is None or not self._log_dialog.winfo_exists():
            self._build_log_dialog()
        self._show_dialog(self._log_dialog, 860, 560)
        try:
            self.log_text.see("end")
        except tk.TclError:
            pass

    def _build_help_dialog(self) -> None:
        dialog = self._make_dialog("使用说明与风险提示")
        self._help_dialog = dialog
        dialog.minsize(self.S(620), self.S(480))
        body = tk.Frame(dialog, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=self.S(20), pady=self.S(15))
        tk.Label(
            body,
            text="使用说明与风险提示",
            font=self.fonts["section"],
            bg=C["bg"],
            fg=C["text"],
        ).pack(anchor="w")
        tk.Label(
            body,
            text="先选窗口，再开始同步。下面是完整说明与注意事项。",
            font=self.fonts["small"],
            bg=C["bg"],
            fg=C["muted"],
        ).pack(anchor="w", pady=(self.S(2), 0))

        risk_card = self._card(body, bg=C["amber_bg"], border=C["amber_border"])
        risk_card.pack(fill="x", pady=(self.S(10), 0))
        risk_inner = tk.Frame(risk_card, bg=C["amber_bg"])
        risk_inner.pack(fill="x", padx=self.S(14), pady=self.S(10))
        tk.Label(
            risk_inner,
            text="使用边界与风险",
            font=self.fonts["body_bold"],
            bg=C["amber_bg"],
            fg=C["amber"],
        ).pack(anchor="w")
        risk_bullets = [
            "只投递 Windows 键鼠消息 / SendInput；不读内存、不注入、不联网，也不绕过或规避反作弊。",
            "同步多账号可能违反游戏规则，存在封号风险，本工具不保证“防封”。只用有权账号，避开竞技、交易、组队等敏感场景。",
            "限频是为了稳定和降低异常影响，不是伪装真人。优先考虑模拟器自带同步器。",
        ]
        for text in risk_bullets:
            row = tk.Frame(risk_inner, bg=C["amber_bg"])
            row.pack(fill="x", pady=(self.S(4), 0))
            tk.Label(
                row, text="•", font=self.fonts["body_bold"], bg=C["amber_bg"], fg=C["amber"]
            ).pack(side="left", anchor="n", padx=(0, self.S(5)))
            tk.Label(
                row,
                text=text,
                font=self.fonts["small"],
                bg=C["amber_bg"],
                fg=C["amber_text"],
                justify="left",
                anchor="w",
                wraplength=self.S(600),
            ).pack(side="left", fill="x", expand=True)

        usage_card = self._card(body)
        usage_card.pack(fill="x", pady=(self.S(8), 0))
        usage_inner = tk.Frame(usage_card, bg=C["card"])
        usage_inner.pack(fill="x", padx=self.S(14), pady=self.S(10))
        tk.Label(
            usage_inner,
            text="怎么用",
            font=self.fonts["body_bold"],
            bg=C["card"],
            fg=C["text"],
        ).pack(anchor="w")
        steps = [
            "1. 还原全部游戏窗口，在“选择窗口”点“刷新”。",
            f"2. 每行点“主”选 1 个主窗口；点“副”勾选副窗口，或点“全选副窗”一次勾选其余已确认窗口（最多 {MAX_COMPANIONS} 个，宽高比需一致）。",
            "3. 点“同步设置…”选择投递方式、频率和同步内容。",
            "4. 点“开始同步”后切回主窗口，在游戏画面内操作。",
            "5. Ctrl+Alt+F8 暂停/继续；Ctrl+Alt+F9 紧急停止。",
        ]
        for text in steps:
            tk.Label(
                usage_inner,
                text=text,
                font=self.fonts["small"],
                bg=C["card"],
                fg=C["text"],
                justify="left",
                anchor="w",
                wraplength=self.S(610),
            ).pack(fill="x", pady=(self.S(3), 0))

        limits_card = self._card(body)
        limits_card.pack(fill="x", pady=(self.S(8), 0))
        limits_inner = tk.Frame(limits_card, bg=C["card"])
        limits_inner.pack(fill="x", padx=self.S(14), pady=self.S(10))
        tk.Label(
            limits_inner,
            text="行为与限制",
            font=self.fonts["body_bold"],
            bg=C["card"],
            fg=C["text"],
        ).pack(anchor="w")
        limits = [
            "操作只在主窗口画面内生效；空闲鼠标移动不同步；不记录键鼠内容。",
            "窗口列表不自动刷新：新开、关闭或还原窗口后，请点“刷新”。",
            "前台轮转只支持干净单击、短按和滚轮；后台模式不转发自动重复，修饰键组合仅对读取线程 GetKeyState 的客户端有效。",
        ]
        for text in limits:
            tk.Label(
                limits_inner,
                text="• " + text,
                font=self.fonts["small"],
                bg=C["card"],
                fg=C["muted"],
                justify="left",
                anchor="w",
                wraplength=self.S(610),
            ).pack(fill="x", pady=(self.S(3), 0))

        footer = tk.Frame(body, bg=C["bg"])
        footer.pack(fill="x", pady=(self.S(10), 0))
        tk.Label(
            footer,
            text="多账号同步有封号风险 · 不保证防封",
            font=self.fonts["tiny"],
            bg=C["bg"],
            fg=C["subtle"],
        ).pack(side="left")
        self.close_help_btn = self._button(
            footer,
            "我已了解",
            lambda: self._hide_dialog(dialog),
            kind="primary",
            small=True,
            padx=self.S(14),
            pady=self.S(6),
        )
        self.close_help_btn.pack(side="right")

    def _show_help_dialog(self) -> None:
        if self._help_dialog is None or not self._help_dialog.winfo_exists():
            self._build_help_dialog()
        self._show_dialog(self._help_dialog, 720, 680)

    # ------------------------------------------------------------------ 窗口/配置
    def _restore_geometry(self) -> None:
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        min_w, min_h = self.S(880), self.S(620)
        self.minsize(min_w, min_h)
        geometry = self.cfg.geometry
        match = re.match(r"^(\d+)x(\d+)([+-]\d+)([+-]\d+)$", geometry or "")
        if match:
            w, h, x, y = map(int, match.groups())
            w = max(w, min_w)
            h = max(h, min_h)
            # 若上次在已断开的副屏，收回主屏。
            if x > sw - self.S(160) or y > sh - self.S(120) or x + w < self.S(160) or y + h < self.S(80):
                x = max(0, (sw - w) // 2)
                y = max(0, (sh - h) // 2 - self.S(10))
            self.geometry(f"{w}x{h}+{x}+{y}")
            return
        w, h = self.S(960), self.S(700)
        if h > sh - self.S(40):
            h = max(min_h, sh - self.S(50))
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2 - self.S(10))
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _apply_config_to_variables(self) -> None:
        # 在 _build_ui 里变量已经按 cfg 初始化；这里只同步提示文字。
        self._refresh_option_hints()
        self._update_selection_stats()
        self._update_permission_badge()

    def _current_geometry(self) -> str:
        try:
            geometry = self.winfo_geometry()
        except tk.TclError:
            return self.cfg.geometry
        match = re.match(r"^(\d+)x(\d+)([+-]\d+)([+-]\d+)$", geometry)
        if not match:
            return self.cfg.geometry
        w, h, x, y = match.groups()
        return f"{w}x{h}{x}{y}"

    def _save_config(self, *, quiet: bool = True) -> None:
        if not hasattr(self, "mode_var"):
            return
        try:
            mode = self.mode_var.get()
            rate = self.rate_var.get()
            cfg = AppConfig(
                mode=mode if mode in ("background", "foreground") else "background",
                rate=rate if rate in ("conservative", "balanced", "smooth") else "balanced",
                sync_keyboard=bool(self.sync_keyboard_var.get()),
                sync_mouse=bool(self.sync_mouse_var.get()),
                sync_wheel=bool(self.sync_wheel_var.get()),
                geometry=self._current_geometry(),
                risk_ack_version=self.cfg.risk_ack_version,
                theme=self.theme_name,
            ).normalized()
            self.cfg = cfg
            cfg.save()
        except Exception as exc:
            if not quiet:
                self._log(f"保存设置失败：{exc}", "warn")

    def _refresh_option_hints(self) -> None:
        self._update_settings_summary()
        if not hasattr(self, "mode_hint"):
            return
        if self.mode_var.get() == "foreground":
            self.mode_hint.configure(
                text=(
                    "实验性兼容方案：短暂把每个副窗口切到前台，再切回主窗口。只支持干净单击、"
                    "短按（≤0.55 秒）和滚轮；不支持拖拽、按住移动、组合键/自动重复。"
                    "操作后请等约 0.5 秒再继续输入，主窗失焦会自动停止。"
                ),
                fg=C["amber"],
            )
        else:
            self.mode_hint.configure(
                text="向副窗口渲染区域投递 Windows 键鼠消息，不抢焦点；同时按下的多键自动成组，不再互相抢令牌。部分使用原始输入的客户端可能忽略消息。",
                fg=C["muted"],
            )
        rate = get_rate_profile(self.rate_var.get())
        self.rate_hint.configure(
            text=(
                f"当前：{rate.label} · 同时/快速续按的键自动成组、不抢令牌；"
                f"新动作最短 {round(rate.min_interval * 1000)} ms，突发 {rate.burst}。\n"
                f"自动重复不同步 · 全局稳态上限 8 次/秒 · 拖拽每 {round(rate.drag_interval * 1000)} ms 采样、"
                f"单次最多 {rate.max_drag_points} 点。"
            )
        )

    # ------------------------------------------------------------------ 日志
    def _append_file_log(self, level: str, message: str, timestamp: str) -> None:
        try:
            path = log_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                if path.exists() and path.stat().st_size > 1_000_000:
                    os.replace(path, path.with_name("sync.log.1"))
            except OSError:
                pass
            with path.open("a", encoding="utf-8") as file:
                file.write(f"{timestamp} [{level}] {message}\n")
        except OSError:
            if not self._log_file_error_reported:
                self._log_file_error_reported = True

    def _log(self, message: str, level: str = "info") -> None:
        tag = "ok" if level in ("success", "ok") else level if level in ("warn", "error") else "info"
        now = datetime.now()
        clock = now.strftime("%H:%M:%S")
        prefix = f"{clock}  "
        try:
            self.log_text.configure(state="normal")
            self.log_text.insert("end", prefix, tag)
            self.log_text.insert("end", message + "\n", tag)
            lines = int(self.log_text.index("end-1c").split(".")[0])
            if lines > 420:
                self.log_text.delete("1.0", f"{lines - 320}.0")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        except (tk.TclError, AttributeError):
            pass
        self._append_file_log(level, message, now.strftime("%Y-%m-%d %H:%M:%S"))

    def _clear_log(self) -> None:
        try:
            self.log_text.configure(state="normal")
            self.log_text.delete("1.0", "end")
            self.log_text.configure(state="disabled")
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ 状态卡片
    def _set_status(self, title: str, detail: str, color: str, *, detail_color: str | None = None) -> None:
        palette_key = (title, detail, color, detail_color or C["muted"])
        if palette_key == self._last_status_key:
            return
        self._last_status_key = palette_key
        self.status_title.configure(text=title)
        self.status_detail.configure(text=detail, fg=detail_color or C["muted"])
        self.status_dot.itemconfigure(self._dot_item, fill=color)

    def _update_selection_stats(self) -> None:
        if not hasattr(self, "stat_value_labels"):
            return
        values = {
            "companions": str(len(self.comp_hwnds)),
            "accepted": str(self._accepted_display),
            "throttled": str(self._throttled_display),
        }
        for key, value in values.items():
            if self._stat_cache.get(key) == value:
                continue
            self._stat_cache[key] = value
            self.stat_value_labels[key].configure(text=value)
        if hasattr(self, "selection_summary"):
            main_count = 1 if self.main_hwnd is not None else 0
            self.selection_summary.configure(
                text=f"已选：主窗 {main_count} 个 · 副窗 {len(self.comp_hwnds)}/{MAX_COMPANIONS}"
            )

    def _idle_detail(self) -> str:
        if self._validation_message:
            return self._validation_message
        if self.main_hwnd is None and not self.comp_hwnds:
            return "选择主窗口和至少一个副窗口，再点击“开始同步”。"
        if self.main_hwnd is None:
            return "还差一步：请选择主窗口（点该窗口行的“主”单选框）。"
        if not self.comp_hwnds:
            return "还差一步：请勾选至少一个副窗口（窗口行的“副”复选框）。"
        return "准备就绪：点“开始同步”或按 Ctrl+Alt+F8；开始后切回主窗口操作。"

    def _update_idle_status(self) -> None:
        if self._engine is not None:
            return
        if self._validation_message:
            self._set_status("无法开始", self._validation_message, C["red"], detail_color=C["red"])
        else:
            self._set_status("待机", self._idle_detail(), C["status_idle"])
        self._update_selection_stats()

    # ------------------------------------------------------------------ 窗口列表
    def _initial_refresh(self) -> None:
        try:
            self._log("程序已启动 · 仅在本机进行窗口输入同步，不读取内存、不联网。", "info")
            self._log(f"日志目录：{log_path().parent}", "info")
            if self.cfg.mode == "foreground":
                self._log("提示：当前设置为前台轮转模式（实验性），开始时不会弹出确认框。", "warn")
            self._refresh_windows(force=True, reason="initial")
            self._update_idle_status()
            self._initial_logged = True
        except Exception as exc:
            self._log(f"初始化窗口列表失败：{type(exc).__name__}: {exc}", "error")

    def _compute_windows(self) -> list[WindowInfo]:
        found = discover_windows()
        result: list[WindowInfo] = []
        for window in found:
            if not window.verified and (window.hwnd, window.pid) in self._manual_confirmed:
                window = window.with_manual_confirmation()
            result.append(window)
        return result

    def _refresh_windows(self, *, force: bool = False, reason: str = "manual") -> None:
        if self._engine is not None and self._engine.running:
            return
        try:
            windows = self._compute_windows()
        except Exception as exc:
            self._log(f"刷新窗口列表失败：{type(exc).__name__}: {exc}", "warn")
            return
        sig = tuple(
            sorted(
                (
                    w.hwnd,
                    w.pid,
                    w.verified,
                    w.selectable,
                    w.minimized,
                    w.client_w,
                    w.client_h,
                )
                for w in windows
            )
        )
        if not force and sig == self._win_sig:
            return

        self.windows = windows
        self.window_by_hwnd = {w.hwnd: w for w in windows}
        self._win_sig = sig
        self._prune_selection()
        if self.main_hwnd is not None:
            self.main_var.set(str(self.main_hwnd))
        else:
            self.main_var.set("")
        self._rebuild_window_rows()
        self._update_window_count_label()
        self._update_permission_badge()
        self._update_idle_status()

        count = len(windows)
        pending = sum(1 for w in windows if not w.verified)
        if reason == "initial":
            if count:
                self._log(
                    f"发现 {count} 个候选窗口，其中 {count - pending} 个已自动确认，{pending} 个待人工确认。",
                    "info",
                )
            else:
                self._log("暂未发现《明日之后》相关窗口。请先启动游戏并点“刷新”，或点右上角“安全测试窗口”试用。", "warn")
        elif reason == "manual":
            self._log(f"窗口列表已刷新：{count} 个候选，{pending} 个待确认。", "info")
        elif count != self._last_candidate_count:
            self._log(f"检测到窗口变化：当前共 {count} 个候选窗口。", "info")
        self._last_candidate_count = count

    def _prune_selection(self) -> None:
        if self.main_hwnd is not None:
            w = self.window_by_hwnd.get(self.main_hwnd)
            if w is None or not w.verified or not w.selectable:
                self.main_hwnd = None
        valid_companions: set[int] = set()
        for hwnd in self.comp_hwnds:
            w = self.window_by_hwnd.get(hwnd)
            if w is not None and w.verified and w.selectable and hwnd != self.main_hwnd:
                valid_companions.add(hwnd)
        self.comp_hwnds = valid_companions

    def _update_window_count_label(self) -> None:
        count = len(self.windows)
        pending = sum(1 for w in self.windows if not w.verified)
        if count == 0:
            text = "没有候选窗口"
        elif pending:
            text = f"共 {count} 个候选 · {pending} 个待确认"
        else:
            text = f"共 {count} 个候选 · 全部已确认"
        self.window_count_label.configure(text=text)

    def _bind_wheel(self, widget: tk.Widget) -> None:
        widget.bind("<MouseWheel>", self._on_window_list_wheel)
        self._row_wheel_widgets.append(widget)

    def _on_window_list_wheel(self, event) -> str:
        try:
            if self.win_canvas.yview() == (0.0, 1.0):
                return "break"
            steps = int(-event.delta / 120) if event.delta else 0
            if steps:
                self.win_canvas.yview_scroll(steps, "units")
        except tk.TclError:
            pass
        return "break"

    def _rebuild_window_rows(self) -> None:
        previous_view = self.win_canvas.yview()
        for child in self.win_inner.winfo_children():
            child.destroy()
        self._comp_vars.clear()
        self._row_widgets.clear()
        self._row_wheel_widgets.clear()

        if not self.windows:
            empty = tk.Frame(self.win_inner, bg=C["card"])
            empty.pack(fill="both", expand=True, pady=self.S(30))
            tk.Label(
                empty,
                text="没有找到《明日之后》相关窗口",
                font=self.fonts["body_bold"],
                bg=C["card"],
                fg=C["text"],
            ).pack()
            tk.Label(
                empty,
                text="请先打开游戏并点“刷新”；也可以点右上角“安全测试窗口”，用测试主窗/副窗试用。",
                font=self.fonts["small"],
                bg=C["card"],
                fg=C["muted"],
                justify="center",
                wraplength=self.S(600),
            ).pack(pady=(self.S(4), 0))
            self._bind_wheel(empty)
            for c in empty.winfo_children():
                self._bind_wheel(c)
            self.win_canvas.yview_moveto(0.0)
            self.win_inner.update_idletasks()
            self.win_canvas.configure(scrollregion=self.win_canvas.bbox("all"))
            return

        for index, window in enumerate(self.windows):
            self._build_window_row(window, index)

        self._sync_row_states()
        self.win_inner.update_idletasks()
        self.win_canvas.configure(scrollregion=self.win_canvas.bbox("all"))
        if previous_view and previous_view[0] > 0:
            self.win_canvas.yview_moveto(min(previous_view[0], 1.0))

    def _build_window_row(self, window: WindowInfo, index: int) -> None:
        row_bg = C["row_alt"] if index % 2 else C["card"]
        row = tk.Frame(self.win_inner, bg=row_bg)
        row.pack(fill="x", padx=self.S(3), pady=self.S(2))
        row.grid_columnconfigure(2, weight=1)

        can_select = window.verified and window.selectable and not self._locked
        main_rb = tk.Radiobutton(
            row,
            text="主",
            variable=self.main_var,
            value=str(window.hwnd),
            command=self._on_main_change,
            font=self.fonts["small_bold"],
            bg=row_bg,
            fg=C["text"],
            activebackground=row_bg,
            activeforeground=C["text"],
            selectcolor=C["select"],
            disabledforeground=C["subtle"],
            highlightthickness=0,
            bd=0,
            padx=self.S(2),
            pady=self.S(4),
            cursor="hand2" if can_select else "arrow",
        )
        main_rb.grid(row=0, column=0, sticky="w", padx=(self.S(5), 0))

        comp_var = tk.BooleanVar(value=window.hwnd in self.comp_hwnds)
        self._comp_vars[window.hwnd] = comp_var
        comp_cb = tk.Checkbutton(
            row,
            text="副",
            variable=comp_var,
            command=lambda hwnd=window.hwnd: self._on_comp_toggle(hwnd),
            font=self.fonts["small_bold"],
            bg=row_bg,
            fg=C["text"],
            activebackground=row_bg,
            activeforeground=C["text"],
            selectcolor=C["select"],
            disabledforeground=C["subtle"],
            highlightthickness=0,
            bd=0,
            padx=self.S(2),
            pady=self.S(4),
            cursor="hand2" if can_select else "arrow",
        )
        comp_cb.grid(row=0, column=1, sticky="w", padx=(self.S(1), self.S(5)))

        labels = tk.Frame(row, bg=row_bg)
        labels.grid(row=0, column=2, sticky="ew", pady=self.S(4))
        title_label = tk.Label(
            labels,
            text=window.title,
            font=self.fonts["body"],
            bg=row_bg,
            fg=C["text"],
            anchor="w",
            justify="left",
            wraplength=self.S(520),
        )
        title_label.pack(fill="x", anchor="w")
        if window.minimized:
            badge_fg = C["subtle"]
        elif window.kind == "mocklab":
            badge_fg = C["accent_text"]
        elif window.verified and window.verification == "manual":
            badge_fg = C["accent_text"]
        elif window.verified:
            badge_fg = C["green"]
        else:
            badge_fg = C["amber"]
        detail_label = tk.Label(
            labels,
            text=f"{window.badge_text}  ·  {window.size_text}",
            font=self.fonts["tiny"],
            bg=row_bg,
            fg=badge_fg,
            anchor="w",
            justify="left",
            wraplength=self.S(540),
        )
        detail_label.pack(fill="x", anchor="w", pady=(self.S(1), 0))

        action_widgets: list[tk.Widget] = []
        if not window.verified:
            confirm_btn = self._button(
                row,
                "人工确认为《明日之后》",
                lambda hwnd=window.hwnd: self._confirm_window(hwnd),
                kind="warning",
                small=True,
                padx=self.S(8),
                pady=self.S(4),
            )
            confirm_btn.grid(row=0, column=3, sticky="e", padx=(self.S(4), self.S(6)))
            action_widgets.append(confirm_btn)
        elif window.verification == "manual":
            revoke_btn = self._button(
                row,
                "撤销确认",
                lambda hwnd=window.hwnd: self._revoke_confirmation(hwnd),
                kind="ghost",
                small=True,
                padx=self.S(6),
                pady=self.S(4),
            )
            revoke_btn.grid(row=0, column=3, sticky="e", padx=(self.S(4), self.S(6)))
            action_widgets.append(revoke_btn)
        elif window.minimized:
            tk.Label(
                row, text="请先还原", font=self.fonts["tiny"], bg=row_bg, fg=C["subtle"]
            ).grid(row=0, column=3, sticky="e", padx=(self.S(4), self.S(8)))

        self._row_widgets[window.hwnd] = {"row": row, "main": main_rb, "comp": comp_cb}
        for widget in [row, main_rb, comp_cb, labels, title_label, detail_label, *action_widgets]:
            self._bind_wheel(widget)

    def _sync_row_states(self) -> None:
        """根据确认状态/主副选择/数量上限/会话锁定刷新行内控件状态。"""
        if not hasattr(self, "_row_widgets"):
            return
        comp_count = len(self.comp_hwnds)
        locked = self._locked
        for hwnd, widgets in self._row_widgets.items():
            window = self.window_by_hwnd.get(hwnd)
            if window is None:
                continue
            base_ok = window.verified and window.selectable and not locked
            main_rb = widgets["main"]
            comp_cb = widgets["comp"]
            main_rb.configure(state="normal" if base_ok else "disabled")
            comp_ok = base_ok and hwnd != self.main_hwnd and (
                hwnd in self.comp_hwnds or comp_count < MAX_COMPANIONS
            )
            comp_cb.configure(state="normal" if comp_ok else "disabled")
            var = self._comp_vars.get(hwnd)
            if var is not None:
                wanted = hwnd in self.comp_hwnds
                if bool(var.get()) != wanted:
                    var.set(wanted)
        # 如果主窗已不在可选集合，清空单选变量。
        if self.main_hwnd is not None and self.main_hwnd not in self.window_by_hwnd:
            self.main_var.set("")

    def _on_main_change(self) -> None:
        raw = self.main_var.get()
        try:
            hwnd = int(raw) if raw else None
        except ValueError:
            hwnd = None
        if hwnd is not None:
            w = self.window_by_hwnd.get(hwnd)
            if w is None or not w.verified or not w.selectable:
                return
            self.main_hwnd = hwnd
            if hwnd in self.comp_hwnds:
                self.comp_hwnds.discard(hwnd)
        else:
            self.main_hwnd = None
        self._validation_message = ""
        self._sync_row_states()
        self._update_selection_stats()
        self._update_permission_badge()
        self._update_idle_status()

    def _on_comp_toggle(self, hwnd: int) -> None:
        var = self._comp_vars.get(hwnd)
        if var is None:
            return
        w = self.window_by_hwnd.get(hwnd)
        if var.get():
            if (
                w is None
                or not w.verified
                or not w.selectable
                or hwnd == self.main_hwnd
                or len(self.comp_hwnds) >= MAX_COMPANIONS
            ):
                var.set(False)
                if len(self.comp_hwnds) >= MAX_COMPANIONS and w is not None and w.selectable:
                    self._log(f"最多只能选择 {MAX_COMPANIONS} 个副窗口。", "warn")
            else:
                self.comp_hwnds.add(hwnd)
        else:
            self.comp_hwnds.discard(hwnd)
        self._validation_message = ""
        self._sync_row_states()
        self._update_selection_stats()
        self._update_permission_badge()
        self._update_idle_status()

    def _confirm_window(self, hwnd: int) -> None:
        if self._locked:
            return
        w = self.window_by_hwnd.get(hwnd)
        if w is None or w.verified:
            return
        self._manual_confirmed.add((w.hwnd, w.pid))
        self._validation_message = ""
        self._log(f"人工确认窗口：{w.title}（仅本次运行有效，且请确认该窗口画面确为《明日之后》）。", "warn")
        self._refresh_windows(force=True, reason="confirm")

    def _revoke_confirmation(self, hwnd: int) -> None:
        if self._locked:
            return
        w = self.window_by_hwnd.get(hwnd)
        if w is None:
            return
        self._manual_confirmed.discard((w.hwnd, w.pid))
        self._validation_message = ""
        self._log(f"已撤销人工确认：{w.title}", "info")
        self._refresh_windows(force=True, reason="confirm")

    def _select_all_companions(self) -> None:
        if self._locked:
            return
        selected, added, skipped = select_all_companion_hwnds(
            self.windows,
            self.main_hwnd,
            self.comp_hwnds,
            MAX_COMPANIONS,
        )
        self.comp_hwnds = selected
        self._validation_message = ""
        self._sync_row_states()
        self._update_selection_stats()
        self._update_permission_badge()
        self._update_idle_status()
        if added:
            message = (
                f"已全选副窗口：新勾选 {added} 个，当前副窗 "
                f"{len(self.comp_hwnds)}/{MAX_COMPANIONS}。"
            )
            if skipped:
                message += f"另有 {skipped} 个已识别窗口因达到上限未勾选。"
            self._log(message, "warn" if skipped else "success")
        if skipped:
            messagebox.showwarning(
                "副窗已达上限",
                f"已勾选 {len(self.comp_hwnds)} 个副窗口，达到上限 {MAX_COMPANIONS} 个。\n"
                f"还有 {skipped} 个已识别窗口未勾选；可取消部分副窗后再点“全选副窗”。",
                parent=self,
            )
        elif not self.comp_hwnds:
            messagebox.showinfo(
                "全选副窗",
                "当前没有可勾选的已识别窗口。\n请先还原游戏窗口并点“刷新”；模拟器窗口如有需要请先人工确认。",
                parent=self,
            )
        elif not added:
            messagebox.showinfo(
                "全选副窗",
                "所有可选的已识别窗口都已经勾选为副窗口（主窗口除外）。",
                parent=self,
            )

    def _manual_refresh(self) -> None:
        self._refresh_windows(force=True, reason="manual")

    # ------------------------------------------------------------------ 权限/管理员
    def _update_permission_badge(self) -> None:
        current = winapi.current_integrity_level()
        selected: list[WindowInfo] = []
        for hwnd in ([self.main_hwnd] if self.main_hwnd is not None else []) + list(self.comp_hwnds):
            w = self.window_by_hwnd.get(hwnd)
            if w is not None:
                selected.append(w)
        candidates = selected if selected else self.windows
        needs_admin = any((w.integrity or 0) > current for w in candidates)
        if current >= 0x3000:
            text, bg, fg = "管理员权限", C["green_soft"], C["green"]
        elif needs_admin:
            text, bg, fg = "需管理员权限", C["amber_bg"], C["amber"]
        else:
            text, bg, fg = "普通权限", C["badge_bg"], C["muted"]
        self.permission_badge.configure(text=text, bg=bg, fg=fg)
        if needs_admin and current < 0x3000:
            self.admin_btn.grid()
            if not self._permission_logged:
                self._permission_logged = True
                self._log(
                    "检测到目标窗口以更高权限运行。若投递无效，请点击右上角“以管理员身份重启”，并在 Windows UAC 提示中确认。",
                    "warn",
                )
        else:
            self.admin_btn.grid_remove()

    def _restart_as_admin(self) -> None:
        try:
            self._save_config()
            if self._engine is not None:
                self._stop_sync("准备以管理员身份重启", level="info")
            if is_frozen():
                executable = sys.executable
                params = ""
            else:
                exe_path = Path(sys.executable)
                pythonw = exe_path.with_name("pythonw.exe")
                executable = str(pythonw if pythonw.exists() else exe_path)
                params = subprocess.list2cmdline([str(source_entry_path())])
            cwd = str(resource_root())
            shell32 = ctypes.WinDLL("shell32", use_last_error=True)
            shell32.ShellExecuteW.argtypes = [
                winapi.wintypes.HWND,
                winapi.wintypes.LPCWSTR,
                winapi.wintypes.LPCWSTR,
                winapi.wintypes.LPCWSTR,
                winapi.wintypes.LPCWSTR,
                ctypes.c_int,
            ]
            shell32.ShellExecuteW.restype = ctypes.c_void_p
            result = shell32.ShellExecuteW(None, "runas", executable, params, cwd, 1)
            code = int(result or 0)
            if code <= 32:
                self._log(
                    f"未能启动管理员实例（UAC 可能被取消，ShellExecuteW 返回 {code}）；当前实例继续运行。",
                    "warn",
                )
                return
        except Exception as exc:
            self._log(f"以管理员身份重启失败：{type(exc).__name__}: {exc}", "warn")
            return
        self._closing = True
        self._save_config(quiet=True)
        try:
            self.destroy()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ 启动/停止同步
    def _read_engine_config(self) -> EngineConfig:
        return EngineConfig(
            mode=self.mode_var.get(),
            rate_key=self.rate_var.get(),
            sync_keyboard=bool(self.sync_keyboard_var.get()),
            sync_mouse=bool(self.sync_mouse_var.get()),
            sync_wheel=bool(self.sync_wheel_var.get()),
        )

    def _set_session_locked(self, locked: bool) -> None:
        self._locked = locked
        self._sync_row_states()
        self._apply_option_control_states()
        for btn in (self.refresh_btn, self.lab_btn, self.select_all_btn):
            self._set_button_enabled(btn, not locked)
        self._set_button_enabled(self.start_btn, not locked)
        self._set_button_enabled(self.stop_btn, locked)

    def _start_sync(self, *, source: str = "button") -> None:
        if self._closing:
            return
        if self._risk_gate_active:
            return
        if self._engine is not None and self._engine.running:
            return
        if self._engine is not None:
            self._stop_sync("清理上一次会话", level="info")
        if source == "button":
            # 只在用户明确点击“开始同步”（此时同步器在前台）前刷新一次候选列表；
            # 切出/切回或后台运行期间不再自动重建列表，避免切回瞬间的黑块。
            self._refresh_windows(force=True, reason="prestart")

        main = self.window_by_hwnd.get(self.main_hwnd) if self.main_hwnd is not None else None
        companions = [
            self.window_by_hwnd[h] for h in self.comp_hwnds if h in self.window_by_hwnd
        ]
        error = ""
        if main is None:
            error = "请先选择主窗口：点击该窗口行的“主”单选框。"
        elif not main.verified or not main.selectable:
            error = "主窗口未确认、已最小化或不可用。请刷新窗口后重新选择。"
        elif not companions:
            error = "请至少勾选一个副窗口：在窗口行勾选“副”。"
        elif len(companions) > MAX_COMPANIONS:
            error = f"最多选择 {MAX_COMPANIONS} 个副窗口。"
        elif any(not w.verified or not w.selectable for w in companions):
            error = "有副窗口未确认、已最小化或不可用，请刷新窗口后重选。"
        elif len({main.hwnd, *[w.hwnd for w in companions]}) != len(companions) + 1:
            error = "主窗口和副窗口不能重复。"
        if not error:
            for w in [main, *companions]:
                if (
                    not winapi.is_window(w.hwnd)
                    or winapi.get_window_pid(w.hwnd) != w.pid
                    or winapi.is_iconic(w.hwnd)
                ):
                    error = "有窗口已关闭或最小化。请点“刷新”后重新确认窗口选择。"
                    break
        if not error:
            mismatched = [w for w in companions if not aspect_ratio_compatible(main, w)]
            if mismatched:
                names = "；".join(f"{w.title}（{w.size_text}）" for w in mismatched[:2])
                error = (
                    f"窗口宽高比不一致：主窗 {main.size_text}，{names}。"
                    "请把所有窗口设为相同宽高比（推荐同为 16:9），避免点击坐标偏移。"
                )
        if error:
            self._validation_message = error
            self._log(f"无法开始同步：{error}", "warn")
            self._update_idle_status()
            if source == "button":
                messagebox.showwarning("无法开始同步", error, parent=self)
            return

        try:
            engine_config = self._read_engine_config()
            self._save_config(quiet=True)
        except Exception as exc:
            error = f"同步设置无效：{exc}"
            self._validation_message = error
            self._update_idle_status()
            self._log(error, "warn")
            if source == "button":
                messagebox.showwarning("无法开始同步", error, parent=self)
            return

        try:
            engine = SyncEngine(main, companions, engine_config)
            engine.start()
        except Exception as exc:
            self._log(f"无法启动同步监听：{type(exc).__name__}: {exc}", "error")
            if source == "button":
                messagebox.showerror(
                    "无法启动同步",
                    f"安装低级键鼠监听或启动后台线程失败：\n{type(exc).__name__}: {exc}",
                    parent=self,
                )
            return

        self._engine = engine
        self._validation_message = ""
        self._has_been_active = winapi.foreground_root_window() == main.hwnd
        self._inactive_notified = False
        self._accepted_display = 0
        self._throttled_display = 0
        self._set_session_locked(True)
        self._update_selection_stats()
        self._log(
            f"同步已开始：主窗《{main.title}》；副窗 {len(companions)} 个；"
            f"{engine_config.mode_label}；{engine_config.rate.label}。",
            "success",
        )
        for w in companions:
            self._log(f"  副窗：{w.title}（{w.size_text}）", "info")
        if engine_config.mode == "foreground":
            self._log(
                "前台模式已开启：只支持干净单击 / 短按（≤0.55 秒）/ 滚轮；拖拽、按住、组合键和自动重复不会发送，操作间隔建议 ≥0.5 秒。",
                "warn",
            )
        self._tick_engine_status()

    def _stop_sync(self, reason: str, *, level: str = "info") -> None:
        engine = self._engine
        if engine is None:
            return
        self._engine = None
        try:
            engine.stop(reason=reason)
        except Exception as exc:
            self._log(f"停止同步时出现异常：{type(exc).__name__}: {exc}", "warn")
        for msg_level, text in engine.drain_messages():
            self._log(text, msg_level)
        if engine.worker_error:
            level = "error"
            self._log(f"同步线程异常：{engine.worker_error}", "error")
        self._has_been_active = False
        self._inactive_notified = False
        self._set_session_locked(False)
        self._validation_message = ""
        self._log(f"同步已停止：{reason}", level)
        self._update_idle_status()

    def _toggle_sync(self, *, source: str) -> None:
        if self._engine is not None and self._engine.running:
            self._stop_sync("已暂停（Ctrl+Alt+F8 或按钮）", level="info")
        elif self._engine is not None:
            self._stop_sync("同步线程已结束", level="warn")
        else:
            self._start_sync(source=source)

    def _emergency_stop(self) -> None:
        if self._engine is not None:
            self._stop_sync("紧急停止（Ctrl+Alt+F9 或按钮）", level="warn")

    # ------------------------------------------------------------------ 选项回调
    def _on_mode_change(self) -> None:
        new_mode = self.mode_var.get()
        if new_mode == "foreground" and self.cfg.mode != "foreground":
            ok = messagebox.askyesno(
                "启用前台轮转模式？",
                "前台轮转是实验性的兼容方案：\n\n"
                "• 每次有效操作会短暂抢占焦点，逐个切到副窗口，再切回主窗口。\n"
                "• 只支持干净单击、滚轮和不超过约 0.5 秒的按键短按；不支持拖拽、按住移动、组合键和按键自动重复。\n"
                "• 操作后请等约 0.5 秒再继续输入；焦点切换期间快速连点/连按可能落到副窗口，游戏也可能短暂卡顿或延迟。\n"
                "• 它仍属于系统级输入注入，不保证不会被游戏判定为异常，也没有绕过反作弊。\n\n"
                "确定启用前台轮转模式吗？",
                parent=self._settings_dialog if self._settings_dialog is not None else self,
            )
            if not ok:
                self.mode_var.set("background")
                self._refresh_option_hints()
                return
        self._validation_message = ""
        self._refresh_option_hints()
        self._save_config(quiet=True)
        self._update_idle_status()

    def _on_rate_change(self) -> None:
        self._validation_message = ""
        self._refresh_option_hints()
        self._save_config(quiet=True)
        self._update_idle_status()

    def _on_setting_change(self) -> None:
        self._validation_message = ""
        self._refresh_option_hints()
        self._save_config(quiet=True)
        self._update_idle_status()

    # ------------------------------------------------------------------ 运行轮询
    def _poll_hotkeys(self) -> None:
        if self._risk_gate_active:
            return
        ctrl = winapi.is_key_down(winapi.VK_CONTROL)
        alt = winapi.is_key_down(winapi.VK_MENU)
        f8 = bool(ctrl and alt and winapi.is_key_down(winapi.VK_F8))
        f9 = bool(ctrl and alt and winapi.is_key_down(winapi.VK_F9))
        try:
            if f8 and not self._prev_f8:
                self._toggle_sync(source="hotkey")
            if f9 and not self._prev_f9:
                self._emergency_stop()
        finally:
            self._prev_f8 = f8
            self._prev_f9 = f9

    def _tick_engine_status(self) -> None:
        engine = self._engine
        if engine is None:
            return
        if not engine.running:
            error = engine.worker_error
            self._stop_sync(
                "同步线程已自行结束" + (f"：{error}" if error else ""),
                level="error" if error else "warn",
            )
            return
        main = engine.main
        if (
            not winapi.is_window(main.hwnd)
            or winapi.get_window_pid(main.hwnd) != main.pid
            or not winapi.is_window(main.surface_hwnd)
            or winapi.get_window_pid(main.surface_hwnd) != main.pid
        ):
            self._stop_sync("主窗口已关闭或句柄已失效，自动停止同步。", level="warn")
            return
        if not winapi.is_iconic(main.surface_hwnd):
            width, height = winapi.get_client_size(main.surface_hwnd)
            if width <= 0 or height <= 0:
                self._stop_sync("主窗口渲染区域已失效，自动停止同步。", level="warn")
                return

        active = winapi.foreground_root_window() == main.hwnd
        if active:
            self._inactive_notified = False
            self._has_been_active = True
        elif not engine.is_focus_grace_active():
            if engine.config.mode == "foreground" and self._has_been_active:
                self._stop_sync(
                    "前台轮转模式下主窗口已失焦，自动停止同步（避免继续抢占焦点）。",
                    level="warn",
                )
                return
            if not self._inactive_notified:
                engine.reset_capture_state()
                engine.notify_main_inactive()
                self._inactive_notified = True

        snapshot = engine.snapshot()
        self._accepted_display = int(snapshot.get("accepted", 0))
        self._throttled_display = int(snapshot.get("throttled", 0))
        self._update_selection_stats()
        rate = engine.config.rate
        if active:
            if snapshot.get("target_failed", 0) > 0 and snapshot.get("target_sent", 0) == 0:
                self._set_status(
                    "投递受阻",
                    "已捕获主窗口操作，但副窗口没有接受任何投递。请查看日志；可尝试以管理员身份重启，或改用前台轮转模式。",
                    C["red"],
                    detail_color=C["red"],
                )
            else:
                self._set_status(
                    "同步中",
                    f"正在把主窗口操作投递到 {len(engine.companions)} 个副窗口 · {engine.config.mode_label} · 上限 {rate.per_second:g} 次/秒。",
                    C["green"],
                )
        elif self._has_been_active:
            self._set_status(
                "已暂停 · 等待主窗口",
                "主窗口失焦时不会继续投递键盘。切回主窗口并在游戏画面内操作即可继续。",
                C["status_warn"],
            )
        else:
            detail = "请切回主窗口并在游戏画面内操作。"
            if engine.config.mode == "foreground":
                detail += "前台模式下主窗口首次获得焦点后若再失焦，会自动停止。"
            self._set_status(
                "已就绪 · 等待主窗口",
                detail,
                C["status_warn"],
            )

    def _drain_engine_messages(self) -> None:
        engine = self._engine
        if engine is None:
            return
        for level, text in engine.drain_messages():
            self._log(text, level)

    def _tick(self) -> None:
        if self._closing:
            return
        try:
            self._poll_hotkeys()
            self._drain_engine_messages()
            if self._engine is not None:
                self._tick_engine_status()
                self._drain_engine_messages()
        except Exception as exc:
            self._log(f"界面定时任务异常：{type(exc).__name__}: {exc}", "error")
        if not self._closing:
            self._tick_job = self.after(80, self._tick)

    # ------------------------------------------------------------------ 安全测试窗口
    def _launch_lab(self) -> None:
        try:
            if is_frozen():
                command = [sys.executable, "--mock-lab"]
            else:
                exe = Path(sys.executable)
                pythonw = exe.with_name("pythonw.exe")
                launcher = str(pythonw if pythonw.exists() else exe)
                command = [launcher, str(source_entry_path()), "--mock-lab"]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen(
                command,
                cwd=str(resource_root()),
                creationflags=flags,
                close_fds=True,
            )
            self._log(
                "已打开安全测试窗口：把“主窗”选为主窗口，把副窗 A/B 勾为副窗口，再开始同步；"
                "在测试主窗内点击/输入可验证投递。",
                "info",
            )
            self.after(700, lambda: self._refresh_windows(force=False, reason="auto"))
        except Exception as exc:
            self._log(f"打开安全测试窗口失败：{type(exc).__name__}: {exc}", "warn")

    # ------------------------------------------------------------------ 关闭
    def _on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        for job in (self._risk_countdown_job, self._render_keepalive_job, self._tick_job):
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
        self._risk_countdown_job = None
        self._render_keepalive_job = None
        self._tick_job = None
        try:
            self._save_config(quiet=True)
            engine = self._engine
            self._engine = None
            if engine is not None:
                engine.stop(reason="关闭程序")
        except Exception:
            pass
        try:
            self.destroy()
        except tk.TclError:
            pass


def run_app() -> int:
    winapi.raise_process_priority()
    app = SyncApp()
    app.mainloop()
    return 0
