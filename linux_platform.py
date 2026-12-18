# -*- coding: utf-8 -*-
"""
Kotone 的 Linux 平台适配层（X11 / GNOME）。

所有能力通过 ctypes 直接调用系统库或调用系统命令实现，不引入新的 Python 依赖；
任何一步失败都返回安全默认值并在日志里说明，绝不让桌宠崩溃。
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.util
import logging
import os
import subprocess
import traceback
from typing import Dict, List, Optional, Tuple

log = logging.getLogger("kotone")

IS_LINUX = os.name == "posix"

# ============================================================================
# 小工具
# ============================================================================


def _run(cmd: List[str], timeout: float = 1.5) -> Optional[str]:
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
        if out.returncode != 0:
            return None
        return out.stdout.decode("utf-8", "replace").strip()
    except Exception:
        return None


def _config_dir() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "kotone")


# ============================================================================
# Xlib
# ============================================================================

_XLIB = None
_XLIB_FAILED = False
_MAIN_X_DPY = None   # 复用的 X 连接（Xlib 显示连接不是线程安全的，但只读查询问题不大）


def _xlib():
    """惰性加载 libX11，声明本模块用到的函数签名。失败返回 (None, None)。"""
    global _XLIB, _XLIB_FAILED
    if _XLIB is not None:
        return _XLIB
    if _XLIB_FAILED or not IS_LINUX:
        _XLIB_FAILED = True
        return (None, None)
    try:
        lib = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")

        class XWindowAttributes(ctypes.Structure):
            _fields_ = [
                ("x", ctypes.c_int), ("y", ctypes.c_int),
                ("width", ctypes.c_int), ("height", ctypes.c_int),
                ("border_width", ctypes.c_int), ("depth", ctypes.c_int),
                ("visual", ctypes.c_void_p), ("root", ctypes.c_ulong),
                ("class_", ctypes.c_int), ("bit_gravity", ctypes.c_int),
                ("win_gravity", ctypes.c_int), ("backing_store", ctypes.c_int),
                ("backing_planes", ctypes.c_ulong), ("backing_pixel", ctypes.c_ulong),
                ("save_under", ctypes.c_int), ("colormap", ctypes.c_ulong),
                ("map_installed", ctypes.c_int), ("map_state", ctypes.c_int),
                ("all_event_masks", ctypes.c_long), ("your_event_mask", ctypes.c_long),
                ("do_not_propagate_mask", ctypes.c_long), ("override_redirect", ctypes.c_int),
                ("screen", ctypes.c_void_p),
            ]

        lib.XOpenDisplay.restype = ctypes.c_void_p
        lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        lib.XCloseDisplay.argtypes = [ctypes.c_void_p]
        lib.XDefaultScreen.restype = ctypes.c_int
        lib.XDefaultScreen.argtypes = [ctypes.c_void_p]
        lib.XRootWindow.restype = ctypes.c_ulong
        lib.XRootWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.XInternAtom.restype = ctypes.c_ulong
        lib.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        lib.XGetWindowProperty.restype = ctypes.c_int
        lib.XGetWindowProperty.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
            ctypes.c_long, ctypes.c_long, ctypes.c_int, ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        lib.XFree.argtypes = [ctypes.c_void_p]
        lib.XQueryTree.restype = ctypes.c_int
        lib.XQueryTree.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)), ctypes.POINTER(ctypes.c_uint),
        ]
        # 先定义带签名错误的处理器（Xlib 在 async 模式下遇到 BadWindow 会直接调用它，不处理会杀掉进程）
        class XErrorEvent(ctypes.Structure):
            _fields_ = [("type", ctypes.c_int), ("display", ctypes.c_void_p),
                        ("resourceid", ctypes.c_ulong), ("serial", ctypes.c_ulong),
                        ("error_code", ctypes.c_ubyte), ("request_code", ctypes.c_ubyte),
                        ("minor_code", ctypes.c_ubyte)]

        handler_type = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(XErrorEvent))
        lib.XSetErrorHandler.restype = ctypes.c_void_p
        lib.XSetErrorHandler.argtypes = [handler_type]
        lib.XSetErrorHandler(handler_type(lambda display, event: 0))

        lib.XGetWindowAttributes.restype = ctypes.c_int
        lib.XGetWindowAttributes.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(XWindowAttributes),
        ]
        lib.XTranslateCoordinates.restype = ctypes.c_int
        lib.XTranslateCoordinates.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
            ctypes.c_int, ctypes.c_int,
            ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_ulong),
        ]
        lib.XKeysymToKeycode.restype = ctypes.c_ubyte
        lib.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        lib.XQueryKeymap.restype = ctypes.c_int
        lib.XQueryKeymap.argtypes = [ctypes.c_void_p, ctypes.c_char_p]

        # 窗口随时可能被关掉，装了错误处理器就不会因为 BadWindow 把整个进程带走
        class XErrorEvent(ctypes.Structure):
            _fields_ = [("type", ctypes.c_int), ("display", ctypes.c_void_p),
                        ("resourceid", ctypes.c_ulong), ("serial", ctypes.c_ulong),
                        ("error_code", ctypes.c_ubyte), ("request_code", ctypes.c_ubyte),
                        ("minor_code", ctypes.c_ubyte)]

        handler_type = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(XErrorEvent))

        def _ignore_x_error(display, event):
            return 0

        lib.XSetErrorHandler.restype = ctypes.c_void_p
        lib.XSetErrorHandler.argtypes = [handler_type]
        lib.XSetErrorHandler(handler_type(_ignore_x_error))

        _XLIB = (lib, XWindowAttributes)
        return _XLIB
    except Exception:
        _XLIB_FAILED = True
        return (None, None)


_ATOMS = [
    "_NET_WM_NAME", "WM_NAME", "_NET_WM_WINDOW_TYPE", "_NET_WM_WINDOW_TYPE_NORMAL",
    "_NET_WM_WINDOW_TYPE_DOCK", "_NET_WM_WINDOW_TYPE_DESKTOP", "_NET_WM_WINDOW_TYPE_TOOLBAR",
    "_NET_WM_WINDOW_TYPE_UTILITY", "_NET_WM_WINDOW_TYPE_DIALOG", "_NET_WM_PID",
    "_NET_WM_STATE", "_NET_WM_STATE_HIDDEN", "_NET_WM_STATE_FULLSCREEN",
    "_NET_ACTIVE_WINDOW", "_NET_CLIENT_LIST_STACKING", "_NET_WORKAREA", "_NET_FRAME_EXTENTS",
]


class _XConn:
    """一次性的 X11 只读查询连接。"""

    __slots__ = ("lib", "dpy", "screen", "root", "attrs_cls", "atoms")

    def __init__(self, lib, dpy, screen, root, attrs_cls, atoms):
        self.lib, self.dpy, self.screen, self.root = lib, dpy, screen, root
        self.attrs_cls = attrs_cls
        self.atoms = atoms

    def close(self) -> None:
        # 共享连接不在这里关闭，进程退出时再由系统回收
        return

    def attrs_of(self, win: int):
        a = self.attrs_cls()
        if not self.lib.XGetWindowAttributes(self.dpy, win, ctypes.byref(a)):
            return None
        return a

    def root_pos(self, win: int) -> Tuple[int, int]:
        dx, dy = ctypes.c_int(), ctypes.c_int()
        child = ctypes.c_ulong()
        try:
            ok = self.lib.XTranslateCoordinates(self.dpy, win, self.root, 0, 0,
                                                ctypes.byref(dx), ctypes.byref(dy), ctypes.byref(child))
            if ok:
                return dx.value, dy.value
        except Exception:
            pass
        a = self.attrs_of(win)
        return (a.x, a.y) if a else (0, 0)

    def is_hidden(self, win: int) -> bool:
        vals = _prop32(self, win, self.atoms.get("_NET_WM_STATE", 0))
        return bool(vals) and self.atoms.get("_NET_WM_STATE_HIDDEN") in vals

    def rect_of(self, win: int) -> Optional[Tuple[float, float, float, float]]:
        """窗口在屏幕上的矩形；看不到了（关了/最小化/隐藏）返回 None。"""
        a = self.attrs_of(win)
        if a is None or a.map_state != 2 or a.width <= 0 or a.height <= 0:
            return None
        if self.is_hidden(win):
            return None
        ox, oy = self.root_pos(win)
        return float(ox), float(oy), float(ox + a.width), float(oy + a.height)


def _xopen() -> Optional[_XConn]:
    loaded = _xlib()
    if loaded[0] is None:
        return None
    lib, attrs_cls = loaded
    try:
        # 有些系统（含本机）打不开子线程的 X 连接；主线程先打开一次，子线程直接复用。
        dpy = _MAIN_X_DPY
        if not dpy:
            opener = getattr(lib, "XOpenDisplay", None)
            dpy = opener(None) if opener else None
            if dpy:
                globals()["_MAIN_X_DPY"] = dpy
        if not dpy:
            return None
        screen = lib.XDefaultScreen(dpy)
        root = lib.XRootWindow(dpy, screen)
        atoms = {n: int(lib.XInternAtom(dpy, n.encode(), 0)) for n in _ATOMS}
        return _XConn(lib, dpy, screen, root, attrs_cls, atoms)
    except Exception:
        return None


def _prop(x: _XConn, win: int, atom: int):
    if not atom:
        return None
    t = ctypes.c_ulong()
    f = ctypes.c_int()
    n = ctypes.c_ulong()
    b = ctypes.c_ulong()
    data = ctypes.c_void_p()
    try:
        if x.lib.XGetWindowProperty(x.dpy, win, atom, 0, 4096, 0, 0,
                                    ctypes.byref(t), ctypes.byref(f),
                                    ctypes.byref(n), ctypes.byref(b),
                                    ctypes.byref(data)) != 0 or not data.value:
            return None
        raw = ctypes.string_at(data.value, max(1, n.value * max(1, f.value // 8)))
        x.lib.XFree(data)
        return int(t.value), int(f.value), raw
    except Exception:
        return None


def _prop32(x: _XConn, win: int, atom: int) -> List[int]:
    """读 32 位属性：64 位进程里 Xlib 会把每个值放进一个 C long，所以按 8 字节步长解。"""
    got = _prop(x, win, atom)
    if not got or got[1] != 32:
        return []
    raw = got[2]
    step = ctypes.sizeof(ctypes.c_long)
    if len(raw) % step:
        step = 4
    return [int.from_bytes(raw[i:i + step], "little") & 0xFFFFFFFF
            for i in range(0, len(raw) - step + 1, step)]


def _window_title(x: _XConn, win: int) -> str:
    got = _prop(x, win, x.atoms.get("_NET_WM_NAME", 0))
    if got and got[2]:
        return got[2].decode("utf-8", "replace").strip("\x00").strip()
    got = _prop(x, win, x.atoms.get("WM_NAME", 0))
    if got and got[2]:
        return got[2].decode("utf-8", "replace").strip("\x00").strip()
    return ""


def _window_type(x: _XConn, win: int) -> str:
    vals = _prop32(x, win, x.atoms.get("_NET_WM_WINDOW_TYPE", 0))
    for name, atom in x.atoms.items():
        if name.startswith("_NET_WM_WINDOW_TYPE_") and atom in vals:
            return name[len("_NET_WM_WINDOW_TYPE_"):].lower()
    return ""


def _window_attrs(x: _XConn, win: int):
    a = x.attrs_cls()
    if not x.lib.XGetWindowAttributes(x.dpy, win, ctypes.byref(a)):
        return None
    return a


def _window_viewable(x: _XConn, win: int) -> bool:
    a = _window_attrs(x, win)
    return a is not None and a.map_state == 2 and a.width > 0 and a.height > 0


def _window_root_pos(x: _XConn, win: int) -> Tuple[int, int]:
    dx, dy = ctypes.c_int(), ctypes.c_int()
    child = ctypes.c_ulong()
    try:
        ok = x.lib.XTranslateCoordinates(x.dpy, win, x.root, 0, 0,
                                         ctypes.byref(dx), ctypes.byref(dy), ctypes.byref(child))
        if ok:
            return dx.value, dy.value
    except Exception:
        pass
    a = _window_attrs(x, win)
    return (a.x, a.y) if a else (0, 0)


def _window_hidden(x: _XConn, win: int) -> bool:
    vals = _prop32(x, win, x.atoms.get("_NET_WM_STATE", 0))
    return bool(vals) and x.atoms.get("_NET_WM_STATE_HIDDEN") in vals


def _active_window(x: _XConn) -> int:
    vals = _prop32(x, x.root, x.atoms.get("_NET_ACTIVE_WINDOW", 0))
    return vals[0] if vals else 0


def _stacked_windows(x: _XConn) -> List[int]:
    vals = _prop32(x, x.root, x.atoms.get("_NET_CLIENT_LIST_STACKING", 0))
    if vals:
        return list(reversed(vals))   # 从最上层开始
    out: List[int] = []
    try:
        root_ret, parent_ret = ctypes.c_ulong(), ctypes.c_ulong()
        children = ctypes.POINTER(ctypes.c_ulong)()
        n = ctypes.c_uint()
        if x.lib.XQueryTree(x.dpy, x.root, ctypes.byref(root_ret), ctypes.byref(parent_ret),
                            ctypes.byref(children), ctypes.byref(n)) and children:
            for i in range(n.value):
                out.append(int(children[i]))
            x.lib.XFree(children)
    except Exception:
        pass
    return out


def _window_rect(x: _XConn, win: int) -> Optional[Tuple[float, float, float, float]]:
    return x.rect_of(win)


# ============================================================================
# 对外接口
# ============================================================================

_WORKAREA_CACHE = {"ts": 0.0, "rect": None}


def workarea_rect() -> Optional[Tuple[int, int, int, int]]:
    """主屏可用工作区（已扣除顶栏 / 停靠栏）。"""
    if not IS_LINUX:
        return None
    import time
    now = time.time()
    if now - float(_WORKAREA_CACHE["ts"]) < 2.0:
        return _WORKAREA_CACHE["rect"]
    rect = None
    x = _xopen()
    if x is not None:
        try:
            vals = _prop32(x, x.root, x.atoms.get("_NET_WORKAREA", 0))
            if len(vals) >= 4 and vals[2] > 0 and vals[3] > 0:
                rect = (vals[0], vals[1], vals[2], vals[3])
        finally:
            x.close()
    _WORKAREA_CACHE["ts"] = now
    _WORKAREA_CACHE["rect"] = rect
    return rect


def prefers_dark() -> bool:
    """GNOME 的 color-scheme / GTK 主题是否深色。"""
    if not IS_LINUX:
        return False
    out = _run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"], timeout=1.0)
    if out and "dark" in out.lower():
        return True
    out = _run(["gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"], timeout=1.0)
    return bool(out and "dark" in out.lower())


def foreground_fullscreen() -> Optional[Tuple[float, float, float, float]]:
    """当前前台窗口是否全屏；是则返回它的矩形，否则 None。"""
    if not IS_LINUX:
        return None
    try:
        x = _xopen()
        if x is None:
            return None
        try:
            active = _active_window(x)
            if not active:
                return None
            wtype = _window_type(x, active)
            if wtype and wtype not in ("normal", "dialog"):
                return None
            a = _window_attrs(x, active)
            root_a = _window_attrs(x, x.root)
            if a is None or root_a is None or a.map_state != 2:
                return None
            if x.atoms.get("_NET_WM_STATE_FULLSCREEN") in _prop32(x, active, x.atoms.get("_NET_WM_STATE", 0)):
                ox, oy = x.root_pos(active)
                return float(ox), float(oy), float(ox + a.width), float(oy + a.height)
            if a.width >= root_a.width and a.height >= root_a.height:
                ox, oy = x.root_pos(active)
                return float(ox), float(oy), float(ox + a.width), float(oy + a.height)
        finally:
            x.close()
    except Exception:
        pass
    return None


def enum_perchable_windows() -> List[Tuple[int, Tuple[float, float, float, float]]]:
    """按从上到下的叠放顺序，列出可以让桌宠坐上去的普通程序窗口。"""
    if not IS_LINUX:
        return []
    out: List[Tuple[int, Tuple[float, float, float, float]]] = []
    try:
        x = _xopen()
        if x is None:
            return out
        try:
            self_pid = os.getpid()
            for win in _stacked_windows(x):
                if not win or win == x.root:
                    continue   # 空窗口 id 不能拿去查属性（会在 X 库里段错误）
                a = _window_attrs(x, win)
                if a is None or a.map_state != 2 or a.width <= 0 or a.height <= 0:
                    continue
                wtype = _window_type(x, win)
                if wtype and wtype not in ("normal", "dialog"):
                    continue
                if _window_hidden(x, win):
                    continue
                if not _window_title(x, win):
                    continue
                pid_vals = _prop32(x, win, x.atoms.get("_NET_WM_PID", 0))
                if pid_vals and pid_vals[0] == self_pid:
                    continue
                rect = x.rect_of(win)
                if rect is None:
                    continue
                l, t, r, b = rect
                if r - l < 160 or b - t < 80:
                    continue
                out.append((int(win), rect))
            return out
        finally:
            x.close()
    except Exception:
        log.warning("枚举窗口失败:\n%s", traceback.format_exc())
        return []


# ---- 用户是否离开 ----------------------------------------------------------

def idle_seconds() -> float:
    """距离用户最后一次输入鼠标/键盘的秒数，读不到返回 0.0。"""
    if not IS_LINUX:
        return 0.0
    try:
        libx = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        libx.XOpenDisplay.restype = ctypes.c_void_p
        libx.XOpenDisplay.argtypes = [ctypes.c_char_p]
        libx.XDefaultRootWindow.restype = ctypes.c_ulong
        libx.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        libx.XCloseDisplay.argtypes = [ctypes.c_void_p]
        libx.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        xs = ctypes.CDLL(ctypes.util.find_library("Xss") or "libXss.so.1")

        class _Info(ctypes.Structure):
            _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int),
                        ("kind", ctypes.c_int), ("til_or_since", ctypes.c_ulong),
                        ("idle", ctypes.c_ulong), ("eventMask", ctypes.c_ulong)]

        xs.XScreenSaverAllocInfo.restype = ctypes.POINTER(_Info)
        xs.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(_Info)]
        dpy = libx.XOpenDisplay(None)
        if not dpy:
            return 0.0
        try:
            # XScreenSaver 扩展在 GNOME 下不可靠（本机实测会“卡”在一个很大的值），
            # 所以优先用 GNOME 的 IdleMonitor（dbus-send），实在不行再退回 XScreenSaver。
            secs = _gnome_idle_seconds()
            if secs is not None:
                return secs
            secs = _kde_idle_seconds()
            if secs is not None:
                return secs
            info = xs.XScreenSaverAllocInfo()
            if info and xs.XScreenSaverQueryInfo(dpy, libx.XDefaultRootWindow(dpy), info):
                return min(8 * 3600.0, max(0.0, float(info.contents.idle)))
        finally:
            libx.XCloseDisplay(dpy)
    except Exception:
        pass
    return 0.0


def _gnome_idle_seconds() -> Optional[float]:
    """GNOME 的 org.gnome.Mutter.IdleMonitor.GetIdletime（毫秒）。"""
    out = _run(["dbus-send", "--session", "--print-reply", "--dest=org.gnome.Mutter.IdleMonitor",
                "/org/gnome/Mutter/IdleMonitor/Core", "org.gnome.Mutter.IdleMonitor.GetIdletime"],
               timeout=0.8)
    if not out:
        return None
    import re
    for line in reversed(out.splitlines()):
        s = line.strip()
        m = re.search(r"\b(?:uint32|uint64|int32)\s+(\d+)", s)
        if m:
            return max(0.0, int(m.group(1)) / 1000.0)
        if s.isdigit():
            return max(0.0, int(s) / 1000.0)
    return None


def _kde_idle_seconds() -> Optional[float]:
    """KDE 的 org.freedesktop.ScreenSaver.GetSessionIdleTime（秒）。"""
    out = _run(["dbus-send", "--session", "--print-reply",
                "--dest=org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
                "org.freedesktop.ScreenSaver.GetSessionIdleTime"], timeout=0.8)
    if not out:
        return None
    import re
    m = re.search(r"\b(?:uint32|uint64|int32)\s+(\d+)", out)
    if m:
        return max(0.0, float(m.group(1)))
    for line in reversed(out.splitlines()):
        s = line.strip()
        if s.isdigit():
            return max(0.0, float(s))
    return None


# ---- 音频峰值 --------------------------------------------------------------

_AUDIO_CACHE: Dict[str, float] = {"ts": 0.0}


def audio_peak() -> Optional[float]:
    """读取系统默认播放设备的监听音量（0~1）；读不到返回 None。"""
    import time
    if not IS_LINUX:
        return None
    now = time.time()
    if now - _AUDIO_CACHE.get("ts", 0.0) < 0.5:
        return _AUDIO_CACHE.get("val")  # type: ignore[return-value]
    _AUDIO_CACHE["ts"] = now
    val = None
    try:
        out = _run(["pactl", "list", "sink-inputs"], timeout=0.8)
        if not out:
            # 部分发行版只有 pulseaudio 的旧命令
            out = _run(["pacmd", "list-sink-inputs"], timeout=0.8)
        if out:
            peaks: List[float] = []
            for line in out.splitlines():
                s = line.strip()
                if s.startswith("Peak:"):
                    parts = s.split()
                    if len(parts) >= 2:
                        try:
                            peaks.append(float(parts[1].rstrip("%")) / 100.0)
                        except ValueError:
                            pass
            if peaks:
                val = min(1.0, max(0.0, max(peaks)))
    except Exception:
        val = None
    _AUDIO_CACHE["val"] = val  # type: ignore[assignment]
    return val


# ---- 热键 ------------------------------------------------------------------

def hotkey_supported_by_poller(seq_text: str) -> bool:
    """供设置面板预检：这个快捷键在 Linux 轮询实现下能不能用。"""
    return _resolve_hotkey(seq_text) is not None


def _hotkey_keyname(word: str) -> Optional[str]:
    """把 Qt 的序列文字（Ctrl+Alt+K）里的键名转成 pynput 的 Key 名。"""
    w = word.strip().upper()
    if len(w) == 1 and (w.isalnum()):
        return w
    if w.startswith("F") and w[1:].isdigit() and 1 <= int(w[1:]) <= 24:
        return w
    mapping = {
        "SPACE": "SPACE", "TAB": "TAB", "ESC": "ESC", "ESCAPE": "ESC",
        "RETURN": "ENTER", "ENTER": "ENTER", "BACKSPACE": "BACKSPACE",
        "DELETE": "DELETE", "INSERT": "INSERT", "HOME": "HOME", "END": "END",
        "PAGEUP": "PAGE_UP", "PAGEDOWN": "PAGE_DOWN",
        "UP": "UP", "DOWN": "DOWN", "LEFT": "LEFT", "RIGHT": "RIGHT",
    }
    return mapping.get(w)


def _resolve_hotkey(seq_text: str):
    """解析 "Ctrl+Alt+K" -> (mods, keysym)；不支持的组合返回 None。"""
    parts = [p.strip() for p in seq_text.replace(" ", "").split("+") if p.strip()]
    if len(parts) < 2:
        return None
    mods = []
    for p in parts[:-1]:
        low = p.lower()
        if low in ("ctrl", "control"):
            mods.append("ctrl")
        elif low == "alt":
            mods.append("alt")
        elif low == "shift":
            mods.append("shift")
        elif low in ("meta", "win", "windows"):
            mods.append("meta")
        else:
            return None
    if not (set(mods) & {"ctrl", "alt", "meta"}):
        return None   # 至少要带 Ctrl / Alt / Meta，避免把普通打字当快捷键
    key = _hotkey_keyname(parts[-1])
    if key is None:
        return None
    keysym = _KEYSYM_TO_XK.get(key.upper())
    if keysym is None and key.upper().startswith("F") and key[1:].isdigit():
        n = int(key[1:])
        if 1 <= n <= 24:
            keysym = 0xFFBE + n - 1
    if keysym is None:
        return None
    return mods, keysym


# 常驻轮询线程（整个进程一个，X11 连接只在主线程里打开、子线程复用）
_POLL_THREAD: Optional[object] = None
_HOTKEY_CHECKS = []          # [(mods, keysym, callback, last_fire)]
_HOTKEY_LOCK = None
_HOTKEY_STOP = False


def _hotkey_loop() -> None:
    import time
    x = None
    last_retry = 0.0
    while not _HOTKEY_STOP:
        try:
            time.sleep(0.06)
        except Exception:
            continue
        if not _HOTKEY_CHECKS:
            continue
        if x is None:
            if time.time() - last_retry < 2.0:
                continue
            last_retry = time.time()
            x = _xopen()      # 主线程已打开过 X 连接，这里直接复用
            if x is None:
                continue
        try:
            keymap = (ctypes.c_char * 32)()
            x.lib.XQueryKeymap(x.dpy, keymap)
            raw = bytes(keymap)
            for mods, keysym, callback, last_fire in list(_HOTKEY_CHECKS):
                if not _keysym_pressed(x, keysym, raw):
                    continue
                ok = True
                for sym, label in ((0xFFE3, "ctrl"), (0xFFE9, "alt"), (0xFFE1, "shift"),
                                   (0xFFEB, "meta"), (0xFFE7, "meta")):
                    if label in mods and not _keysym_pressed(x, sym, raw):
                        ok = False
                        break
                if ok and "meta" in mods and not (
                        _keysym_pressed(x, 0xFFEB, raw) or _keysym_pressed(x, 0xFFE7, raw)):
                    ok = False
                if not ok:
                    continue
                now = time.time()
                if now - last_fire > 0.4:
                    entry = [c for c in _HOTKEY_CHECKS if c[2] is callback]
                    for e in entry:
                        e[3] = now
                    try:
                        callback()
                    except Exception:
                        pass
        except Exception:
            pass


def _keysym_pressed(x: _XConn, keysym: int, keymap_bytes: bytes) -> bool:
    try:
        keycode = x.lib.XKeysymToKeycode(x.dpy, ctypes.c_ulong(keysym))
        if not keycode:
            return False
        return bool(keymap_bytes[keycode >> 3] & (1 << (keycode & 7)))
    except Exception:
        return False


def register_hotkey_listener(seq_text: str, callback) -> bool:
    """在一个常驻的 X11 轮询线程里监听全局热键（任何程序里都能用）。"""
    global _POLL_THREAD
    if not IS_LINUX:
        return False
    parsed = _resolve_hotkey(seq_text)
    if parsed is None:
        return False
    mods, keysym = parsed
    # 先确保主线程里已经打开过 X 连接（子线程不能再自己 XOpenDisplay）
    if _MAIN_X_DPY is None:
        tmp = _xopen()
        if tmp is None:
            return False
    _HOTKEY_CHECKS.append([mods, keysym, callback, 0.0])
    if _POLL_THREAD is None:
        import threading
        _POLL_THREAD = threading.Thread(target=_hotkey_loop, daemon=True, name="kotone-hotkeys")
        _POLL_THREAD.start()
    log.info("Linux 全局快捷键监听已启动：%s（X11 轮询）", seq_text)
    return True


_HOTKEY_LISTENERS: List[object] = []


def stop_hotkey_listener() -> None:
    """退出时调用：停掉轮询线程，避免主线程退出后子线程还在读 X 连接。"""
    global _HOTKEY_STOP, _POLL_THREAD
    _HOTKEY_STOP = True
    try:
        _HOTKEY_CHECKS.clear()
    except Exception:
        pass
    _POLL_THREAD = None


def unregister_all_hotkeys() -> None:
    """清空所有热键注册（改快捷键 / 退出时调用）；轮询线程本身留着，没有注册项时它会空转休眠。"""
    try:
        _HOTKEY_CHECKS.clear()
    except Exception:
        pass


# ---- 开机自启 --------------------------------------------------------------

def _autostart_file() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "autostart", "kotone-pet.desktop")


def _autostart_command() -> str:
    """自动启动命令：安装版用 ~/.local/bin/kotone-pet，其次桌面 launch-kotone.sh，最后源码直跑。"""
    import sys
    installed = os.path.expanduser("~/.local/bin/kotone-pet")
    if os.path.isfile(installed):
        return installed
    launcher = os.path.expanduser("~/桌面/launch-kotone.sh")
    if os.path.isfile(launcher):
        return launcher
    if getattr(sys, "frozen", False):
        return f'"{os.path.abspath(sys.executable)}"'
    exe = sys.executable
    script = os.path.abspath(os.path.join(os.path.dirname(__file__), "main.py"))
    return f'"{exe}" "{script}"'


def autostart_command() -> str:
    return _autostart_command()


def read_autostart_value() -> Optional[str]:
    """返回自启动条目里 Exec 的内容；没有启动项返回 None。"""
    path = _autostart_file()
    try:
        if not os.path.isfile(path):
            return None
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("Exec="):
                    return line[5:].strip() or None
    except Exception:
        pass
    return None


def set_autostart(enabled: bool) -> bool:
    """在 ~/.config/autostart 写或删 kotone-pet.desktop。"""
    path = _autostart_file()
    try:
        if enabled:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            content = (
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Kotone 桌宠\n"
                "Comment=Kotone 棉花娃娃桌面宠物\n"
                f"Exec={_autostart_command()}\n"
                "Terminal=false\n"
                "X-GNOME-Autostart-enabled=true\n"
            )
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
        else:
            if os.path.isfile(path):
                os.remove(path)
        return True
    except OSError as exc:
        log.warning("设置开机自启动失败: %s", exc)
        return False


# ---- 密钥保护 --------------------------------------------------------------

_FERNET_CACHE: Dict[str, object] = {}


def _fernet():
    if "f" in _FERNET_CACHE:
        return _FERNET_CACHE["f"], _FERNET_CACHE["ok"]  # type: ignore[return-value]
    try:
        from cryptography.fernet import Fernet  # type: ignore

        keyfile = os.path.join(_config_dir(), "secret.key")
        os.makedirs(os.path.dirname(keyfile), exist_ok=True)
        key = None
        if os.path.isfile(keyfile):
            with open(keyfile, "rb") as f:
                key = f.read().strip()
        if not key:
            key = Fernet.generate_key()
            fd = os.open(keyfile, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(key)
        _FERNET_CACHE["f"] = Fernet(key)
        _FERNET_CACHE["ok"] = True
    except Exception:
        _FERNET_CACHE["f"] = None
        _FERNET_CACHE["ok"] = False
    return _FERNET_CACHE["f"], _FERNET_CACHE["ok"]


def protect_secret(text: str) -> Optional[str]:
    if not text:
        return ""
    f, ok = _fernet()
    if not ok:
        return None
    try:
        return "fernet:" + f.encrypt(text.encode("utf-8")).decode("ascii")  # type: ignore[union-attr]
    except Exception:
        return None


def unprotect_secret(stored: str) -> str:
    try:
        if stored.startswith("fernet:"):
            f, ok = _fernet()
            if not ok:
                return ""
            return f.decrypt(stored[7:].encode("ascii")).decode("utf-8")  # type: ignore[union-attr]
        if stored.startswith("b64:"):
            return base64.b64decode(stored[4:]).decode("utf-8")
        if stored.startswith("dpapi:"):
            return ""
        return stored
    except Exception:
        return ""


# ---- X11 轮询热键（无 pynput 时的退路）---------------------------------------

_POLLER_COUNT = 0

_KEYSYM_TO_XK = {
    "A": 0x61, "B": 0x62, "C": 0x63, "D": 0x64, "E": 0x65, "F": 0x66, "G": 0x67,
    "H": 0x68, "I": 0x69, "J": 0x6A, "K": 0x6B, "L": 0x6C, "M": 0x6D, "N": 0x6E,
    "O": 0x6F, "P": 0x70, "Q": 0x71, "R": 0x72, "S": 0x73, "T": 0x74, "U": 0x75,
    "V": 0x76, "W": 0x77, "X": 0x78, "Y": 0x79, "Z": 0x7A,
    "0": 0x30, "1": 0x31, "2": 0x32, "3": 0x33, "4": 0x34,
    "5": 0x35, "6": 0x36, "7": 0x37, "8": 0x38, "9": 0x39,
}


class _KeyPoller:
    """每 50ms 查一次 X 的键位状态，命中修饰键+主键时触发回调。"""

    def __init__(self, mods: List[str], keysym: int, callback):
        self._mods = mods
        self._keysym = keysym
        self._callback = callback
        self._last_fire = 0.0

    def _pressed(self, x: _XConn, keysym: int, keymap=None) -> bool:
        try:
            if keymap is None:
                keymap = (ctypes.c_char * 32)()
                x.lib.XQueryKeymap(x.dpy, keymap)
            keycode = x.lib.XKeysymToKeycode(x.dpy, ctypes.c_ulong(keysym))
            if not keycode:
                return False
            raw = bytes(keymap)
            return bool(raw[keycode >> 3] & (1 << (keycode & 7)))
        except Exception:
            return False

    def check(self, x: _XConn) -> None:
        import time
        try:
            keymap = (ctypes.c_char * 32)()
            x.lib.XQueryKeymap(x.dpy, keymap)
            if not self._pressed(x, self._keysym, keymap):
                return
            for sym, label in ((0xFFE3, "ctrl"), (0xFFE9, "alt")):
                if label in self._mods and not self._pressed(x, sym, keymap):
                    return
            now = time.time()
            if now - self._last_fire > 0.4:
                self._last_fire = now
                self._callback()
        except Exception:
            pass


def mods_key_poll(parts: List[str], callback) -> bool:
    mods = []
    for p in parts[:-1]:
        low = p.lower()
        if low in ("ctrl", "control"):
            mods.append("ctrl")
        elif low == "alt":
            mods.append("alt")
        else:
            return False   # 轮询只支持 Ctrl/Alt
    key = _hotkey_keyname(parts[-1])
    if key is None or not mods:
        return False
    keysym = _KEYSYM_TO_XK.get(key.upper())
    if keysym is None:
        return False
    poller = _KeyPoller(mods, keysym, callback)

    import threading
    import time as _t

    def loop():
        x = _xopen()   # 只在这个线程里打开、独占使用、永不关闭
        if x is None:
            return
        while True:
            _t.sleep(0.06)
            poller.check(x)

    th = threading.Thread(target=loop, daemon=True)
    th.start()
    global _POLLER_COUNT
    _POLLER_COUNT += 1
    try:
        log.info("Linux 全局快捷键监听已启动：%s（X11 轮询）", parts)
    except Exception:
        pass
    return True
