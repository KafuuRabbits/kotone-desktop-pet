# Kotone 桌宠 · Linux 版

原项目 [wudimaidanglao/kotone-desktop-pet](https://github.com/wudimaidanglao/kotone-desktop-pet)
只提供 Windows 版（`Kotone.exe`）。本分支（`linux`）增加了 Linux（Ubuntu 22.04+ / X11 / GNOME）
适配，安装方式如下。

## 一键安装

```bash
git clone -b linux https://github.com/<你的用户名>/kotone-desktop-pet.git
cd kotone-desktop-pet
bash install-linux.sh
```

或者用任意 fork 后的本分支；脚本做的事：

1. 检查 Python 3.10+
2. 把程序复制到 `~/.local/share/kotone-desktop-pet`
3. 建 `.venv` 并装 `PyQt6 / Pillow / numpy`（PyPI 慢自动换清华镜像）
4. 检测 `libxcb-cursor0`（Qt 6 的 xcb 插件必需）；系统没有就下载解压到程序目录，不碰系统库
5. 写启动器 `~/.local/bin/kotone-pet`、桌面图标 `~/桌面/kotone-pet.desktop`
6. 写自启动 `~/.config/autostart/kotone-pet.desktop`

重复执行脚本 = 升级（存档保留）。卸载：`bash install-linux.sh --uninstall`。

## 系统要求

- Python 3.10+（`sudo apt install python3`；能装 `python3-venv` 更好，没有也能用 `--user` 安装）
- X11 桌面（GNOME / KDE / XFCE 均可；纯 Wayland 需开 XWayland）
- X11 运行库（多数桌面自带）：`libxcb-cursor0 libxcb-xinerama0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxkbcommon-x11-0 libegl1 libgl1`
- 可选：`cryptography`（加密保存 AI API key）、`pactl`（听歌律动）、`dbus-send`（GNOME 离开检测）

## Linux 与 Windows 差异

| 功能 | Linux 实现 |
|---|---|
| 坐在窗口顶 / 跨窗口跳 | X11 窗口栈（`_NET_CLIENT_LIST_STACKING` + `XGetWindowAttributes`） |
| 全屏自动隐藏 | `_NET_WM_STATE_FULLSCREEN` 或窗口铺满屏幕 |
| 离开自动睡着 | GNOME `IdleMonitor`（dbus-send） |
| 听歌律动 | `pactl` 读默认输出的 Peak |
| 全局快捷键 | X11 键位轮询（`Ctrl+Alt+K` / `Ctrl+Alt+D`，设置里可改，改完即生效） |
| 开机自启 | `~/.config/autostart/kotone-pet.desktop` |
| API key 加密 | `cryptography` 的 Fernet（密钥 `~/.config/kotone/secret.key`） |
| 字体 | `Noto Sans CJK SC` 回退，中文不再方块化 |

**不支持/受限**：
- GNOME 未装 AppIndicator 扩展时没有系统托盘图标 → 用右键菜单或快捷键
- 全局快捷键只支持带 Ctrl/Alt 的组合（字母、数字、F1~F24）
- 纯 Wayland 未单独适配（依赖 XWayland）

## 其他发行版

- 依赖都是通过 `pip` 装到程序目录里的 `.venv`（或 `--user`），不依赖系统 Python 包。
- 需要系统提供：Python 3.10+、X11 库（多数桌面自带）。`libxcb-cursor0` 缺失时脚本会自动下载
  到程序目录；下载不到时按提示用发行版包管理器安装即可。
- 非 Debian 系若 `python3 -m venv` 不可用，脚本会自动退到 `--user` 安装。
