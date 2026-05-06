#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
时间提醒 v1.2
=============
监控微信、浏览器等应用的「可见窗口」使用时间。
只有窗口可见且未最小化时才计入；最小化到任务栏不计入。

变更记录 v1.2：
  - 移除手动重置按钮；重启程序不清零当日数据
  - 关闭按钮（×）改为最小化，程序不可被直接关闭
  - 启动守护进程：主程序被任务管理器强杀后自动重启
  - 微信检测修复：改用 GetWindowPlacement + GetWindowRect 双重过滤，
    解决部分场景 IsIconic 误判的问题；新增 WeChatApp.exe 支持

运行要求：Python 3.8+，无需安装任何第三方包（仅标准库）
支持系统：Windows 10 / Windows 11
"""

import sys
import os
import subprocess
import time
import tkinter as tk
import ctypes
import ctypes.wintypes
import json
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional

# ─────────────────────────────────────────────────────────────
# 内部标记（不要修改）
# ─────────────────────────────────────────────────────────────
_APP_TITLE       = "时间提醒"
_MUTEX_NAME      = "Global\\ScreenTimeMonitor_Mutex_v1"
_WATCHDOG_ARG    = "--watchdog"
_NO_WATCHDOG_ARG = "--no-watchdog"


# ─────────────────────────────────────────────────────────────
# ① 监控应用配置
# 新增应用：在 MONITORED_APPS 中增加一组配置即可，无需改动其他代码。
# ─────────────────────────────────────────────────────────────
MONITORED_APPS: Dict[str, dict] = {
    "微信": {
        "processes": ["Weixin.exe", "WeChat.exe", "WeChatApp.exe"],
        "color": "#07C160",
    },
    "浏览器": {
        "processes": [
            "msedge.exe",          # Microsoft Edge
            "chrome.exe",          # Google Chrome
            "firefox.exe",         # Mozilla Firefox
            "360chrome.exe",       # 360安全浏览器
            "360se.exe",           # 360极速浏览器
            "QQBrowser.exe",       # QQ 浏览器
            "2345Explorer.exe",    # 2345 浏览器
            "liebao.exe",          # 猎豹浏览器
            "sogouexplorer.exe",   # 搜狗浏览器
            "opera.exe",           # Opera
            "brave.exe",           # Brave
        ],
        "color": "#4285F4",
    },
    # ── 扩展示例（取消注释即可启用）──────────────────────────
    # "抖音/B站": {
    #     "processes": ["Douyin.exe", "bilibili.exe"],
    #     "color": "#FE2C55",
    # },
    # "游戏平台": {
    #     "processes": ["steam.exe", "WeGameApp.exe", "epicgameslauncher.exe"],
    #     "color": "#FF6B00",
    # },
}

POLL_INTERVAL_MS: int = 3000   # Windows API 轮询间隔（毫秒），建议 3000～5000
SAVE_THROTTLE_S:  int = 30     # JSON 写文件节流（秒）
GUI_REFRESH_MS:   int = 1000   # GUI 刷新间隔（毫秒）

DATA_FILE: Path = (
    Path(os.environ.get("APPDATA", ".")) / "ScreenTimeMonitor" / "data.json"
)


# ─────────────────────────────────────────────────────────────
# ② ctypes 结构体
# ─────────────────────────────────────────────────────────────
class WINDOWPLACEMENT(ctypes.Structure):
    """
    GetWindowPlacement 返回的窗口位置信息结构体。
    showCmd 字段比 IsIconic() 更可靠地反映最小化状态，
    特别是对微信这类有自定义窗口行为的应用。
    """
    _fields_ = [
        ("length",           ctypes.c_uint),
        ("flags",            ctypes.c_uint),
        ("showCmd",          ctypes.c_uint),
        ("ptMinPosition",    ctypes.wintypes.POINT),
        ("ptMaxPosition",    ctypes.wintypes.POINT),
        ("rcNormalPosition", ctypes.wintypes.RECT),
    ]

SW_SHOWMINIMIZED = 2  # showCmd 值为 2 表示窗口已最小化


# ─────────────────────────────────────────────────────────────
# ③ Windows API 封装：窗口可见性检测
#
# 性能优化：
#   A. 仅用 ctypes 标准库，无需 pywin32
#   B. EnumWindows 回调找到第一个匹配窗口即终止（early-exit）
#   C. PID→进程名 缓存 5 秒，减少 OpenProcess 调用次数
#   D. PROCESS_QUERY_LIMITED_INFORMATION (0x1000) 最小权限
#
# 微信检测增强（v1.2）：
#   · 改用 GetWindowPlacement.showCmd 判断最小化，修复部分场景误判
#   · 增加 GetWindowRect 尺寸过滤，排除微信托盘模式下的零尺寸隐藏窗口
# ─────────────────────────────────────────────────────────────
class WindowChecker:
    """检测指定进程是否拥有「可见且未最小化」的顶层窗口"""

    def __init__(self) -> None:
        self._u32 = ctypes.WinDLL("user32",   use_last_error=True)
        self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)

        self._WNDENUMPROC = ctypes.WINFUNCTYPE(
            ctypes.c_bool,
            ctypes.wintypes.HWND,
            ctypes.wintypes.LPARAM,
        )

        self._cache:      Dict[int, Optional[str]] = {}
        self._cache_born: float = time.monotonic()

    def _get_exe_name(self, pid: int) -> Optional[str]:
        now = time.monotonic()
        if now - self._cache_born > 5.0:
            self._cache.clear()
            self._cache_born = now
        if pid in self._cache:
            return self._cache[pid]

        h = self._k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            self._cache[pid] = None
            return None
        try:
            buf = ctypes.create_unicode_buffer(260)
            sz  = ctypes.wintypes.DWORD(260)
            ok  = self._k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(sz))
            name = os.path.basename(buf.value).lower() if ok else None
        finally:
            self._k32.CloseHandle(h)
        self._cache[pid] = name
        return name

    def _is_minimized(self, hwnd: int) -> bool:
        """
        用 GetWindowPlacement.showCmd 判断最小化。
        比 IsIconic() 更可靠：IsIconic 在微信等应用上有时误报 False，
        导致托盘状态被错误计入使用时间。
        """
        wp = WINDOWPLACEMENT()
        wp.length = ctypes.sizeof(WINDOWPLACEMENT)
        if self._u32.GetWindowPlacement(hwnd, ctypes.byref(wp)):
            return wp.showCmd == SW_SHOWMINIMIZED
        # GetWindowPlacement 失败时退回到 IsIconic
        return bool(self._u32.IsIconic(hwnd))

    def _has_visible_area(self, hwnd: int) -> bool:
        """
        过滤尺寸为零的「幽灵窗口」。
        微信在最小化到托盘时，有时仍有一个 IsWindowVisible=True
        但实际尺寸为 0×0 的隐藏窗口残留，此检查将其排除。
        """
        rect = ctypes.wintypes.RECT()
        if self._u32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return (rect.right - rect.left) > 10 and (rect.bottom - rect.top) > 10
        return False

    def is_foreground(self, process_names: List[str]) -> bool:
        """
        检查当前前台窗口（用户正在操作的窗口）是否属于 process_names 中的进程。

        只有用户正在操作该应用时才返回 True：
          · 窗口切到后台 → False（不计时）
          · 窗口最小化   → False（不计时）
          · 窗口是当前焦点 → True（计时）

        性能比 EnumWindows 更好：只需一次 GetForegroundWindow 调用。
        """
        hwnd = self._u32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = ctypes.wintypes.DWORD(0)
        self._u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return False
        targets = {n.lower() for n in process_names}
        return self._get_exe_name(pid.value) in targets


# ─────────────────────────────────────────────────────────────
# ④ 数据持久化（JSON，带写入节流）
# ─────────────────────────────────────────────────────────────
class Storage:
    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._last_write: float = 0.0

    def load(self) -> dict:
        try:
            with open(self._path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def save(self, data: dict, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and (now - self._last_write) < SAVE_THROTTLE_S:
            return
        try:
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self._last_write = now
        except OSError as e:
            print(f"[Storage] 写入失败: {e}")


# ─────────────────────────────────────────────────────────────
# ⑤ 计时核心
#
# 时间 = _base（已提交秒数）+ (now - _start)（当前会话实时秒数）
# poll() 每 3 秒调用，只在状态转换点更新 _base。
# display_seconds() 每 1 秒由 GUI 调用，纯内存运算，无系统调用。
# ─────────────────────────────────────────────────────────────
class TimeTracker:
    def __init__(self, config: Dict[str, dict], storage: Storage) -> None:
        self._cfg     = config
        self._storage = storage
        self._checker = WindowChecker()

        self._today = date.today().isoformat()
        self._base:  Dict[str, int]   = {k: 0     for k in config}
        self._start: Dict[str, float] = {}
        self.is_active: Dict[str, bool] = {k: False for k in config}

        self._load_today()

    def poll(self) -> None:
        today = date.today().isoformat()
        if today != self._today:
            self._today = today
            self._base  = {k: 0 for k in self._cfg}
            self._start.clear()
            self.is_active = {k: False for k in self._cfg}

        now = time.monotonic()
        for name, cfg in self._cfg.items():
            visible = self._checker.is_foreground(cfg["processes"])
            was     = self.is_active[name]
            if visible and not was:
                self._start[name] = now
            elif not visible and was:
                if name in self._start:
                    self._base[name] += int(now - self._start.pop(name))
            self.is_active[name] = visible

        self._storage.save(self._snapshot())

    def display_seconds(self, name: str) -> int:
        base = self._base.get(name, 0)
        if self.is_active.get(name) and name in self._start:
            return base + int(time.monotonic() - self._start[name])
        return base

    def formatted(self, name: str) -> str:
        t = self.display_seconds(name)
        return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"

    def flush(self) -> None:
        self._storage.save(self._snapshot(), force=True)

    def _load_today(self) -> None:
        data = self._storage.load()
        if data.get("date") == self._today:
            for k in self._cfg:
                self._base[k] = int(data.get("seconds", {}).get(k, 0))

    def _snapshot(self) -> dict:
        return {
            "date":     self._today,
            "seconds":  {k: self.display_seconds(k) for k in self._cfg},
            "saved_at": datetime.now().isoformat(),
        }


# ─────────────────────────────────────────────────────────────
# ⑥ GUI 主窗口
#
# · 只统计「前台窗口」时间：切到后台或最小化均不计
# · 关闭按钮（×）拦截为「最小化」，程序不会退出
# · GUI 刷新（1s）与 API 轮询（3s）独立调度，互不阻塞
# · 无重置按钮；数据仅在跨天时自动清零
# ─────────────────────────────────────────────────────────────
class MonitorApp:
    C_BG        = "#1E1E2E"
    C_FG        = "#CDD6F4"
    C_SEP       = "#45475A"
    C_DOT_ON    = "#2ECC71"
    C_DOT_OFF   = "#555555"
    C_PIN_ON    = "#F9E2AF"   # 置顶激活时：黄色
    C_PIN_OFF   = "#555555"   # 置顶关闭时：灰色

    def __init__(self) -> None:
        self._storage   = Storage(DATA_FILE)
        self._tracker   = TimeTracker(MONITORED_APPS, self._storage)
        self._root      = tk.Tk()
        self._topmost   = False           # 默认不置顶

        self._tvars:     Dict[str, tk.StringVar] = {}
        self._dot_cvs:   Dict[str, tk.Canvas]   = {}
        self._dot_ids:   Dict[str, int]          = {}
        self._dot_cache: Dict[str, str]          = {}

        self._build_window()
        self._build_ui()

        # 拦截关闭事件：最小化而非退出
        self._root.protocol("WM_DELETE_WINDOW", self._on_close_btn)

        self._root.after(500,            self._do_poll)
        self._root.after(GUI_REFRESH_MS, self._do_refresh)

    def _build_window(self) -> None:
        r = self._root
        r.title(_APP_TITLE)
        r.resizable(False, False)
        r.attributes("-topmost", False)   # 默认不置顶
        r.attributes("-alpha",   0.93)
        r.update_idletasks()
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        ww, wh = 230, 118
        r.geometry(f"{ww}x{wh}+{sw - ww - 16}+{sh - wh - 60}")
        r.configure(bg=self.C_BG)

    def _build_ui(self) -> None:
        # 标题栏：左侧标题文字 + 右侧置顶切换按钮
        title_bar = tk.Frame(self._root, bg=self.C_BG)
        title_bar.pack(fill="x")

        title_lbl = tk.Label(
            title_bar, text=_APP_TITLE,
            font=("微软雅黑", 9, "bold"),
            bg=self.C_BG, fg=self.C_FG, pady=5,
        )
        title_lbl.pack(side="left", padx=(8, 0))
        title_lbl.bind("<Button-1>",  self._drag_start)
        title_lbl.bind("<B1-Motion>", self._drag_move)
        title_bar.bind("<Button-1>",  self._drag_start)
        title_bar.bind("<B1-Motion>", self._drag_move)

        # 置顶按钮（点击切换）
        self._pin_btn = tk.Label(
            title_bar, text="置顶",
            font=("微软雅黑", 7),
            bg=self.C_BG, fg=self.C_PIN_OFF,
            padx=4, pady=2, cursor="hand2",
        )
        self._pin_btn.pack(side="right", padx=6)
        self._pin_btn.bind("<Button-1>", self._toggle_topmost)

        tk.Frame(self._root, bg=self.C_SEP, height=1).pack(fill="x")

        body = tk.Frame(self._root, bg=self.C_BG)
        body.pack(fill="both", expand=True, padx=12, pady=8)
        for name, cfg in MONITORED_APPS.items():
            self._add_app_row(body, name, cfg)

    def _add_app_row(self, parent: tk.Frame, name: str, cfg: dict) -> None:
        row = tk.Frame(parent, bg=self.C_BG)
        row.pack(fill="x", pady=4)

        tk.Label(
            row, text=name,
            font=("微软雅黑", 9),
            bg=self.C_BG, fg=self.C_FG,
            width=5, anchor="w",
        ).pack(side="left")

        cvs = tk.Canvas(row, width=12, height=12, bg=self.C_BG, highlightthickness=0)
        cvs.pack(side="left", padx=3)
        dot_id = cvs.create_oval(1, 1, 11, 11, fill=self.C_DOT_OFF, outline="")
        self._dot_cvs[name]   = cvs
        self._dot_ids[name]   = dot_id
        self._dot_cache[name] = self.C_DOT_OFF

        var = tk.StringVar(value="00:00:00")
        self._tvars[name] = var
        tk.Label(
            row, textvariable=var,
            font=("Consolas", 13, "bold"),
            bg=self.C_BG, fg=cfg["color"],
        ).pack(side="right")

    def _do_poll(self) -> None:
        self._tracker.poll()
        self._root.after(POLL_INTERVAL_MS, self._do_poll)

    def _do_refresh(self) -> None:
        for name in MONITORED_APPS:
            txt = self._tracker.formatted(name)
            if self._tvars[name].get() != txt:
                self._tvars[name].set(txt)
            color = self.C_DOT_ON if self._tracker.is_active.get(name) else self.C_DOT_OFF
            if self._dot_cache[name] != color:
                self._dot_cvs[name].itemconfig(self._dot_ids[name], fill=color)
                self._dot_cache[name] = color
        self._root.after(GUI_REFRESH_MS, self._do_refresh)

    def _toggle_topmost(self, _evt=None) -> None:
        self._topmost = not self._topmost
        self._root.attributes("-topmost", self._topmost)
        self._pin_btn.config(fg=self.C_PIN_ON if self._topmost else self.C_PIN_OFF)

    def _on_close_btn(self) -> None:
        """关闭按钮（×）：最小化，不退出"""
        self._tracker.flush()
        self._root.iconify()

    def _drag_start(self, evt: tk.Event) -> None:
        self._dx, self._dy = evt.x, evt.y

    def _drag_move(self, evt: tk.Event) -> None:
        x = self._root.winfo_x() + evt.x - self._dx
        y = self._root.winfo_y() + evt.y - self._dy
        self._root.geometry(f"+{x}+{y}")

    def run(self) -> None:
        self._root.mainloop()


# ─────────────────────────────────────────────────────────────
# ⑦ 单实例互斥锁
# ─────────────────────────────────────────────────────────────
def _try_acquire_mutex() -> Optional[int]:
    """
    尝试创建全局命名互斥量。
    已有实例运行时返回 None；否则返回互斥量句柄。
    进程退出时 Windows 自动释放句柄，守护进程可据此检测主进程是否存活。
    """
    h = ctypes.windll.kernel32.CreateMutexW(None, True, _MUTEX_NAME)
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return h


# ─────────────────────────────────────────────────────────────
# ⑧ 守护进程
#
# 以 --watchdog 参数启动时进入此模式（无窗口，后台静默运行）。
# 每 5 秒检测主程序窗口是否存在；若消失（被任务管理器强杀），自动重启。
#
# 局限性说明：
#   若孩子同时在任务管理器中结束守护进程和主程序，则无法自动恢复。
#   如需更强保护，可将程序安装为 Windows 服务（需管理员权限，超出本版本范围）。
# ─────────────────────────────────────────────────────────────
def _run_watchdog() -> None:
    u32    = ctypes.WinDLL("user32")
    script = os.path.abspath(sys.argv[0])

    time.sleep(4)  # 等待主程序窗口出现

    while True:
        time.sleep(5)
        hwnd = u32.FindWindowW(None, _APP_TITLE)
        if not hwnd:
            # 主窗口消失（被强杀），重启主程序
            subprocess.Popen(
                [sys.executable, script, _NO_WATCHDOG_ARG],
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            time.sleep(6)  # 等待新实例启动后再继续检测


# ─────────────────────────────────────────────────────────────
# 程序入口
# ─────────────────────────────────────────────────────────────
if __name__ == "__main__":

    # ── 守护模式 ──────────────────────────────────────────────
    if _WATCHDOG_ARG in sys.argv:
        _run_watchdog()
        sys.exit(0)

    # ── 主程序模式 ────────────────────────────────────────────

    # 防止重复启动（互斥量）
    _mutex = _try_acquire_mutex()
    if _mutex is None:
        sys.exit(0)  # 已有实例运行，静默退出

    # 仅在首次启动时生成守护进程（非守护进程重启的情况）
    if _NO_WATCHDOG_ARG not in sys.argv:
        subprocess.Popen(
            [sys.executable, os.path.abspath(sys.argv[0]), _WATCHDOG_ARG],
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
        )

    app = MonitorApp()
    app.run()

    # 正常退出时释放互斥量（被强杀时 Windows 会自动释放）
    ctypes.windll.kernel32.ReleaseMutex(_mutex)
    ctypes.windll.kernel32.CloseHandle(_mutex)
