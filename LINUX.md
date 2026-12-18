# Kotone 桌宠 — Linux 适配版

本目录是基于 [wudimaidanglao/kotone-desktop-pet](https://github.com/wudimaidanglao/kotone-desktop-pet) 的 Linux 适配版。
原项目只面向 Windows；此版本保留原有 Windows 代码路径，新增 Linux（X11 / GNOME）实现。

## 文件

| 文件 | 说明 |
|---|---|
| `main.py` | 上游 `main.py` + Linux 平台分派（改动约 300 行，集中在平台判断处） |
| `linux_platform.py` | 新增：Xlib（ctypes）/ gsettings / dbus / X11 轮询等 Linux 能力 |
| `main.py.orig` | 上游原始文件备份，方便对比和回滚 |
| `run.bat` | Windows 启动脚本（Linux 不用） |

## 运行

```bash
# 依赖：PyQt6 Pillow numpy cryptography（cryptography 可选，用于加密 API key）
python3 main.py
```

或在桌面双击「Kotone 桌宠」图标（`~/桌面/kotone-pet.desktop`），
它调用 `~/桌面/launch-kotone.sh`。

> 如果系统没有 `libxcb-cursor0`，Qt 6 的 xcb 插件起不来。本机把它解压到了
> `~/kotone-libs/x/usr/lib/x86_64-linux-gnu`，由 `launch-kotone.sh` 通过
> `LD_LIBRARY_PATH` 加载；有 root 权限时也可以直接 `sudo apt install libxcb-cursor0`。

## Linux 与 Windows 的差异

| 功能 | 实现 |
|---|---|
| 坐在窗口顶上 / 跨窗口跳 | X11 `_NET_CLIENT_LIST_STACKING` + `XGetWindowAttributes` |
| 全屏时自动隐藏 | 前台窗口 `_NET_WM_STATE_FULLSCREEN` 或铺满屏幕即判定 |
| 离开电脑自动睡着 | GNOME `org.gnome.Mutter.IdleMonitor.GetIdletime`（dbus-send） |
| 听歌律动 | `pactl` 读取默认输出的峰值（读不到则不动） |
| 全局快捷键 | X11 键位轮询（`XQueryKeymap`）——快捷键在设置里可改，改完立即生效 |
| 开机自启动 | `~/.config/autostart/kotone-pet.desktop` |
| API key 加密 | `cryptography.fernet`（密钥在 `~/.config/kotone/secret.key`） |
| 字体 | `Noto Sans CJK SC` 兜底，中文不再回退成方块 |

Linux 上不支持（Windows 专属、已自动跳过）：系统托盘若 GNOME 未装
AppIndicator 扩展则不可用——此时用**右键菜单**或快捷键操作。

## 已知限制

- 全局快捷键是轮询实现，仅支持带 Ctrl / Alt 的组合（字母、数字、F1~F24），
  不支持自定义为 Meta / 只按 Shift。
- GNOME 的「窗口顶」判断没有 Win32 的 DWM 隐形边框修正，最大化窗口可能比实际窗口略大一圈，
  桌宠落上去时脚尖会高一点点。
- 修改 `main.py` 后需要重启桌宠进程（没有热重载）。
