#!/usr/bin/env bash
# Kotone 桌宠 —— Linux 一键安装脚本
#
# 用法：
#   bash install-linux.sh             安装并启动（重复执行即升级）
#   bash install-linux.sh --no-start  只安装不启动
#   bash install-linux.sh --uninstall 卸载
#
# 做的事：
#   1. 检查 Python 3.10+
#   2. 把程序安装到 ~/.local/share/kotone-desktop-pet（源码，可直接改）
#   3. 建虚拟环境并安装 PyQt6 / Pillow / numpy（PyPI 慢时自动用清华镜像）
#   4. 检测 libxcb-cursor0（Qt 6 的 xcb 插件必需），系统没有则下载解压到本地
#   5. 写启动器 ~/.local/bin/kotone-pet 与桌面图标
#   6. 注册开机自启动 ~/.config/autostart/kotone-pet.desktop

set -u

BOLD=$'\033[1m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'; RED=$'\033[31m'; RESET=$'\033[0m'
say()  { echo "${BOLD}$*${RESET}"; }
ok()   { echo "${GREEN}✔${RESET} $*"; }
warn() { echo "${YELLOW}!${RESET} $*"; }
die()  { echo "${RED}✘${RESET} $*" >&2; exit 1; }

NO_START=0
UNINSTALL=0
for arg in "$@"; do
    case "$arg" in
        --no-start) NO_START=1 ;;
        --uninstall) UNINSTALL=1 ;;
        -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    esac
done

# 安装位置（可覆盖：KOTONE_PREFIX=...）
APP_DIR="${KOTONE_PREFIX:-$HOME/.local/share}/kotone-desktop-pet"
VENV_DIR="$APP_DIR/.venv"
BIN_DIR="${KOTONE_BIN:-$HOME/.local/bin}"
DESKTOP_DIR="${XDG_DESKTOP_DIR:-}"
if [ -z "$DESKTOP_DIR" ]; then
    if [ -d "$HOME/桌面" ]; then DESKTOP_DIR="$HOME/桌面"; else DESKTOP_DIR="$HOME/Desktop"; fi
fi
mkdir -p "$DESKTOP_DIR"
AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
LAUNCHER="$BIN_DIR/kotone-pet"
LIB_DIR="$APP_DIR/libs"

if [ "$UNINSTALL" = 1 ]; then
    say "卸载 Kotone 桌宠"
    pkill -f "kotone-desktop-pet/main.py" 2>/dev/null
    rm -rf "$APP_DIR" "$LAUNCHER" "$AUTOSTART_DIR/kotone-pet.desktop"
    [ -f "$DESKTOP_DIR/kotone-pet.desktop" ] && rm -f "$DESKTOP_DIR/kotone-pet.desktop"
    ok "已卸载（个人存档在 ~/.config/KotonePet，如需彻底删除可手动删除）"
    exit 0
fi

# ---------------------------------------------------------------- 环境检查
say "① 检查运行环境"
PY=""
for cand in python3 python3.12 python3.11 python3.10 python; do
    if command -v "$cand" >/dev/null 2>&1; then
        if "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" 2>/dev/null; then
            PY="$cand"; break
        fi
    fi
done
[ -n "$PY" ] || die "需要 Python 3.10+，请先安装（Ubuntu/Debian: sudo apt install python3）"
ok "Python: $("$PY" --version 2>&1)（$PY）"

if [ -z "${DISPLAY:-}" ] && [ -z "${WAYLAND_DISPLAY:-}" ]; then
    warn "当前没有图形会话（DISPLAY / WAYLAND_DISPLAY 都为空），桌宠只能在桌面环境里运行"
fi
if [ -n "${XDG_SESSION_TYPE:-}" ] && [ "$XDG_SESSION_TYPE" = "wayland" ] && [ -z "${DISPLAY:-}" ]; then
    warn "检测到纯 Wayland 会话：本适配依赖 X11（XWayland），请确认已启用 XWayland"
fi

# 判断是否需要下载 libxcb-cursor0（Qt 6 的 xcb 插件加载必需）
need_xcb_cursor() {
    if command -v ldconfig >/dev/null 2>&1 && ldconfig -p 2>/dev/null | grep -q "libxcb-cursor.so.0"; then
        return 1
    fi
    [ -f "$LIB_DIR/usr/lib/x86_64-linux-gnu/libxcb-cursor.so.0" ] && return 1
    return 0
}

# ---------------------------------------------------------------- 复制源码
say "② 安装程序文件到 $APP_DIR"
mkdir -p "$APP_DIR" "$BIN_DIR" "$AUTOSTART_DIR"
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
if [ "$SRC_DIR" != "$APP_DIR" ]; then
    for f in main.py linux_platform.py requirements.txt README.md LINUX.md run.bat; do
        [ -f "$SRC_DIR/$f" ] && cp -f "$SRC_DIR/$f" "$APP_DIR/$f"
    done
    for d in clothes sounds; do
        if [ -d "$SRC_DIR/$d" ]; then
            rm -rf "$APP_DIR/$d"
            cp -a "$SRC_DIR/$d" "$APP_DIR/$d"
        fi
    done
fi
ok "文件已就位（重复运行本脚本会覆盖升级程序，存档文件保留）"

# ---------------------------------------------------------------- 依赖
say "③ 安装 Python 依赖（PyQt6 / Pillow / numpy）"
VENV_OK=0
if [ ! -x "$VENV_DIR/bin/python" ]; then
    if "$PY" -m venv "$VENV_DIR" 2>/dev/null; then
        VENV_OK=1
    else
        warn "创建虚拟环境失败（可能缺 python3-venv），改用 --user 安装"
        VENV_DIR=""
    fi
else
    VENV_OK=1
fi
if [ "$VENV_OK" = 1 ]; then
    PY_BIN="$VENV_DIR/bin/python"
else
    PY_BIN="$PY"
fi
PIP="$PY_BIN -m pip"
run_pip() {
    # 优先正常安装；遇到 PEP 668（externally-managed-environment）时自动加 --break-system-packages
    local out rc
    out=$($PIP "$@" 2>&1); rc=$?
    if [ $rc -eq 0 ]; then return 0; fi
    if echo "$out" | grep -qi "externally-managed"; then
        warn "检测到系统 Python 受保护（PEP 668），改用 --break-system-packages 重试"
        $PIP "$@" --break-system-packages && return 0
    fi
    warn "默认源失败，改用清华镜像重试"
    $PIP "$@" -i https://pypi.tuna.tsinghua.edu.cn/simple || \
        $PIP "$@" -i https://pypi.tuna.tsinghua.edu.cn/simple --break-system-packages
}
if ! $PY_BIN -c "import PyQt6, PIL, numpy" 2>/dev/null; then
    if [ "$VENV_OK" = 1 ]; then
        run_pip install -r "$APP_DIR/requirements.txt" || die "依赖安装失败，请检查网络后重试"
    else
        run_pip install --user -r "$APP_DIR/requirements.txt" || die "依赖安装失败，请检查网络后重试"
    fi
fi
# cryptography 可选：用于加密保存 AI API key（装不上不影响运行）
if ! $PY_BIN -c "import cryptography" 2>/dev/null; then
    if [ "$VENV_OK" = 1 ]; then
        run_pip install cryptography -q >/dev/null 2>&1 || true
    else
        run_pip install --user cryptography -q >/dev/null 2>&1 || true
    fi
fi
$PY_BIN -c "import PyQt6, PIL, numpy" 2>/dev/null || die "依赖校验失败（$PY_BIN 缺模块）"
ok "Python 依赖已就绪"

# ---------------------------------------------------------------- libxcb-cursor0
say "④ 检查 Qt 6 需要的 libxcb-cursor0"
if need_xcb_cursor; then
    warn "系统没有 libxcb-cursor0，尝试下载到程序目录（不改系统库）"
    mkdir -p "$LIB_DIR"
    ARCH="$(uname -m)"
    if [ "$ARCH" = "x86_64" ]; then
        URL="http://archive.ubuntu.com/ubuntu/pool/universe/x/xcb-util-cursor/libxcb-cursor0_0.1.1-4ubuntu1_amd64.deb"
        fetch_deb() {
            if command -v curl >/dev/null 2>&1; then
                curl -fsSL --max-time 60 -o "$APP_DIR/libxcb-cursor0.deb" "$URL" 2>/dev/null
            elif command -v wget >/dev/null 2>&1; then
                wget -q --timeout=60 -O "$APP_DIR/libxcb-cursor0.deb" "$URL" 2>/dev/null
            else
                return 1
            fi
        }
        if fetch_deb \
           && command -v dpkg-deb >/dev/null 2>&1 \
           && dpkg-deb -x "$APP_DIR/libxcb-cursor0.deb" "$LIB_DIR" 2>/dev/null \
           && [ -f "$LIB_DIR/usr/lib/x86_64-linux-gnu/libxcb-cursor.so.0" ]; then
            rm -f "$APP_DIR/libxcb-cursor0.deb"
            ok "已下载 libxcb-cursor0 到 $LIB_DIR（由启动脚本通过 LD_LIBRARY_PATH 加载）"
        else
            rm -f "$APP_DIR/libxcb-cursor0.deb"
            warn "下载失败；请用系统包管理器安装 libxcb-cursor0（Debian/Ubuntu: sudo apt install libxcb-cursor0）"
        fi
    else
        warn "架构 $ARCH 无预置包；请用系统包管理器安装 libxcb-cursor0（Debian/Ubuntu: sudo apt install libxcb-cursor0）"
    fi
else
    ok "libxcb-cursor0 已存在"
fi

# ---------------------------------------------------------------- 启动器
say "⑤ 写启动器与桌面图标"
LIB_PATH_LINE='export LD_LIBRARY_PATH="$LIB_DIR/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"'
if [ "$VENV_OK" = 1 ]; then
    EXEC_LINE="exec \"$VENV_DIR/bin/python\" main.py \"\$@\""
else
    EXEC_LINE="exec $PY main.py \"\$@\""
fi
{
    echo '#!/usr/bin/env bash'
    echo '# Kotone 桌宠启动器（由 install-linux.sh 生成）'
    echo "cd \"$APP_DIR\" || exit 1"
    echo "LIB_DIR=\"$LIB_DIR\""
    echo "$LIB_PATH_LINE"
    echo "$EXEC_LINE"
} > "$LAUNCHER"
chmod +x "$LAUNCHER"

cat > "$DESKTOP_DIR/kotone-pet.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Kotone 桌宠
Comment=Kotone 棉花娃娃桌面宠物
Exec=$LAUNCHER
Terminal=false
Categories=Utility;
EOF
chmod +x "$DESKTOP_DIR/kotone-pet.desktop" 2>/dev/null
# GNOME 需要 trusted 标记，桌面图标才可双击
gio set "$DESKTOP_DIR/kotone-pet.desktop" metadata::trusted true 2>/dev/null || true

cat > "$AUTOSTART_DIR/kotone-pet.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Kotone 桌宠
Comment=Kotone 棉花娃娃桌面宠物
Exec=$LAUNCHER
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
ok "启动器：$LAUNCHER"

case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) warn "提示：$BIN_DIR 不在 PATH 里，可以执行 echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.bashrc" ;;
esac

# ---------------------------------------------------------------- 启动
if [ "$NO_START" = 0 ]; then
    say "⑥ 启动桌宠"
    pkill -f "kotone-desktop-pet/main.py" 2>/dev/null
    sleep 1
    nohup setsid "$LAUNCHER" > /dev/null 2>&1 < /dev/null &
    sleep 5
    if pgrep -f "kotone-desktop-pet/main.py" > /dev/null 2>&1; then
        ok "Kotone 已启动（右键桌宠可打开菜单；Ctrl+Alt+K 显示/隐藏）"
    else
        warn "启动后没检测到进程，可能是 display 问题；可手动运行：$LAUNCHER"
    fi
fi

say "完成 ✅"
echo "  · 重新启动：$LAUNCHER"
echo "  · 卸载：    bash $0 --uninstall"
echo "  · 存档：    $APP_DIR/kotone_save.json"

