# Kotone 桌宠 Linux 适配 — 交接文档

> 给接手的 agent 读的。读完这份文档，你应该能核验现状、复现测试、接着往下做。

最后更新：2026-12-18，工作目录 `/home/mtuser/.kotone-inspect`（git 仓库，`linux` 分支）。

---

## 1. 这是什么

把上游 [wudimaidanglao/kotone-desktop-pet](https://github.com/wudimaidanglao/kotone-desktop-pet)（Windows 专用、PyQt6 桌宠）改成能在 Linux 上跑，并让**其他 Linux 用户也能一键安装**。

- 上游仓库是别人的，**不能直接推**。你的 fork：`git@github.com:KafuuRabbits/kotone-desktop-pet.git`（remote 名 `fork`）
- 本地分支：`linux`，已推送到 `fork/linux`，`origin` 仍是上游（只读）
- **用户明确说：先不提 PR**。不要自作主张开 PR 或往上游推送。

仓库 remote：

```
origin  https://github.com/wudimaidanglao/kotone-desktop-pet   # 上游，只读
fork    git@github.com:KafuuRabbits/kotone-desktop-pet.git    # 你的 fork，可写
```

SSH key 已配置好（`~/.ssh/id_ed25519_codex_github`，`ssh -T git@github.com` 返回 `Hi KafuuRabbits!`）。

---

## 2. 提交记录（`origin/main..fork/linux`，从旧到新）

```
088b2fc  feat(linux): 适配 Linux（X11/GNOME）桌面运行          # 核心平台层
e18ceae  feat(linux): 一键安装脚本 + CI 冒烟测试
3c3c845  chore: ignore installer temp artifacts
453054b  docs: Linux 安装说明
b8b239d  feat(linux): 托盘探测、首次引导、右键帮助入口与热键线程收尾
3f0e608  feat(linux): 首次启动弹一次说明卡片
16ff680  feat(linux): 通用性打磨（命令降级、Meta 热键、设置校验、跨桌面打开文件夹）
257005f  fix(linux): 去掉托盘误报、KDE 空闲检测、pip PEP668 自动重试
854ff70  ci(linux): 矩阵 + headless + 缺命令降级 job       # 注意：此提交的矩阵写法有错
f2b46c2  ci(linux): 多桌面/headless/缺命令三组冒烟测试       # 当前 HEAD，已修正 854ff70 的问题
```

> 854ff70 里矩阵 job 的 `runs-on` 写成了固定值（`ubuntu-22.04`）而不是 `${{ matrix.os }}`，
> f2b46c2 已修正。核验时以 HEAD 为准；854ff70 是中间态，如要整理历史可 SQUASH，非必须。

---

## 3. 文件地图

| 文件 | 作用 | 备注 |
|---|---|---|
| `main.py` | 主程序（上游代码 + Linux 分派） | 相对上游约 +330 行，改动集中在 `IS_LINUX` 分支；`main.py.orig` 是上游原版备份（被 gitignore） |
| `linux_platform.py` | 新增的平台层，约 980 行 | X11(ctypes)、gsettings、dbus-send、pactl、热键轮询、autostart、Fernet 密钥 |
| `install-linux.sh` | 一键安装/升级/卸载脚本 | 已在本机模拟安装验证过（见 §4） |
| `LINUX.md` / `README_LINUX.md` | 说明文档 | 内容有重叠，视需要合并 |
| `.github/workflows/linux.yml` | CI：x11 矩阵 + headless + degrade 三个 job | 本机没有 xvfb，未能在本地跑 CI 本体 |
| `~/.config/kotone/secret.key` | Fernet 密钥（本机生成） | 仅本机 | 
| `~/桌面/launch-kotone.sh` | 本机开发用启动器（非仓库文件） | 带 `LD_LIBRARY_PATH` 指向 `~/kotone-libs` |

---

## 4. 当前状态（已验证过的事实）

**环境**：Ubuntu 22.04.5 / X11(Xorg) / GNOME shell / Python 3.10.12 / PyQt6 6.12.1 / Pillow 12.3.0 / numpy 2.2.6。

**依赖安装现状（本机）**：
- 没有 pip → 用 `get-pip.py --user` 装的 pip；依赖装在 `~/.local`
- 没有 `libxcb-cursor0` 且无 root → 从 Ubuntu 包解压到 `~/kotone-libs/x/usr/lib/x86_64-linux-gnu/`，靠 `LD_LIBRARY_PATH` 加载
- 没有 `python3-venv` → `install-linux.sh` 会自动退到 `--user` 路径（已验证）
- `pynput` **装不上**（evdev 构建失败）→ 全局热键用纯 ctypes 的 X11 `XQueryKeymap` 轮询实现

**已验证的功能**（本机实测）：
- 启动：`python3 main.py` 后窗口 `Kotone 330x298` 出现，`kotone.log` 输出了 `快捷键：已注册 ['Ctrl+Alt+K', 'Ctrl+Alt+D']；失败 0 个`
- 全局热键：XTest 合成 Ctrl+Alt+K → 日志 `快捷键：藏起桌宠` / `叫出桌宠`
- 空闲检测：GNOME `org.gnome.Mutter.IdleMonitor`，warp 指针后 idle 归零（0.4s）
- 托盘：Linux 一律按“无托盘”处理并提示（见 §6 第 1 条）
- 一键安装：`install-linux.sh` 在临时 prefix 上跑通（下载 libxcb-cursor0、`--user` 依赖、写桌面文件、启动），`--uninstall` 干净移除
- 缺命令降级：PATH 里放假脚本模拟 dbus-send/gsettings/pactl/xprop 全部失败 → 仍能启动，日志无 Traceback
- headless：`DISPLAY=` + `QT_QPA_PLATFORM=offscreen` → 能启动（热键注册失败是预期行为）

---

## 5. 怎么复现测试

```bash
cd /home/mtuser/.kotone-inspect

# 编译检查
python3 -m py_compile main.py linux_platform.py

# 启动（需要 libxcb-cursor 的路径）
LD_LIBRARY_PATH=/home/mtuser/kotone-libs/x/usr/lib/x86_64-linux-gnu python3 main.py &
sleep 10
xwininfo -root -tree | grep '"Kotone"'
tail -3 kotone.log

# 平台层自检（不开 GUI）
python3 -B -c "
import linux_platform as lp
print('workarea', lp.workarea_rect())
print('windows', len(lp.enum_perchable_windows()))
print('idle', lp.idle_seconds())
print('dark', lp.prefers_dark())
"

# 模拟 CI 的 degrade job（先给 PATH 前放假工具）
mkdir -p /tmp/fakebin && for b in dbus-send gsettings pactl pacmd xprop xdg-open gio xrandr; do
  printf '#!/bin/sh\nexit 1\n' > /tmp/fakebin/$b; chmod +x /tmp/fakebin/$b; done
PATH=/tmp/fakebin:$PATH LD_LIBRARY_PATH=/home/mtuser/kotone-libs/x/usr/lib/x86_64-linux-gnu \
  timeout 15 python3 main.py    # 应能存活到 timeout（exit 124）
```

合成热键（XTest）测试脚本在对话历史里，核心是用 `libXtst` 的 `XTestFakeKeyEvent` 按 Ctrl(0xFFE3)+Alt(0xFFE9)+K(0x6B)，
稍等后松开；日志应出现 `快捷键：藏起桌宠`。

**已知测试环境注意**：
- 本机**没有 xvfb / xvfb-run**（`which xvfb-run` 为空），CI 的 `x11`/`degrade` job 无法本地跑，只能靠 GitHub Actions
- 本机**没有 root**，`apt install` 不可用
- 这台会话里进程会在命令结束后被回收：要长时间运行桌宠请用
  `nohup setsid ... &` 并在另一条命令里断言，别在同一条命令里 sleep 等待
  （见 §7 的坑）
- 不要 `pkill -f "main.py"`：会匹配到执行它的 shell 自身导致命令被杀（退出码 143）
- X 窗口树里 `xwininfo -root -tree` 找标题为 `Kotone` 的窗口即可

---

## 6. 设计要点 / 已知限制（接手必读）

### 平台分派约定
`main.py` 里所有平台差异都走 `IS_LINUX`（顶部 `try: import linux_platform as _linux`）。
**Windows 路径必须原样保留**——不要为了 Linux 重构 Windows 分支。

### 已经实现的能力
- 坐窗口顶/跨窗口跳：X11 `_NET_CLIENT_LIST_STACKING` + `XGetWindowAttributes` + `XTranslateCoordinates`
- 全屏自动隐藏：`_NET_WM_STATE_FULLSCREEN` 或窗口铺满 root（`_update_fullscreen_hide_linux`，矩形相交判断）
- 离开检测：GNOME IdleMonitor → KDE `org.freedesktop.ScreenSaver` → XScreenSaver 三级回退
- 音频峰值：`pactl list sink-inputs` → `pacmd` 兜底 → None
- 全局热键：X11 `XQueryKeymap` 轮询线程（只用主线程打开的共享 display，**子线程不能 XOpenDisplay，本机会失败**）
- 热键回调走 `_LINUX_HOTKEY_QUEUE` + 主线程 QTimer 80ms drain（子线程里绝不能碰 Qt 对象，否则进程退出）
- 自启动：`~/.config/autostart/kotone-pet.desktop`；命令优先 `~/.local/bin/kotone-pet`（安装版）→ `~/桌面/launch-kotone.sh` → 源码直跑
- API key 加密：Fernet（`cryptography`），密钥 `~/.config/kotone/secret.key`；没有 cryptography 就退回 `b64:`
- 字体：样式表 `"Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI"`；`QFont` 用 `setFamilies()`，**不要给 QFont 传两个位置参数**（会异常）
- 首次启动：无托盘时 4 秒后弹气泡 + 弹一次“她能做什么”说明卡片（`linux_hint_shown` 存进 `kotone_save.json`，只弹一次）
- 右键菜单新增 `ⓘ 她能做什么`（Linux 无托盘时这是帮助窗口的唯一入口）
- 设置面板：Linux 下会校验热键是否被轮询实现支持（Ctrl/Alt/Win + 字母/数字/F1~F24），不支持会当场提示
- 打开 clothes 文件夹：`xdg-open` → `gio open`
- 托盘：**Linux 上统一当作没有托盘**，日志明确写“不提供系统托盘图标”，不再伪装“检测到托盘”（Qt6 的 QSystemTrayIcon 在 GNOME/StatusNotifier 下不画图标）

### 未解决 / 明确不做
1. **纯 Wayland**：依赖 XWayland；`XDG_SESSION_TYPE=wayland` 且无 `DISPLAY` 时窗口栈/全屏/热键都失效（程序不崩但退化）。要原生支持得换 xdg-desktop-portal + libinput/libei，另开分支。
2. **非 EWMH 窗口管理器**：`_NET_CLIENT_LIST_STACKING` 缺失时退回 `XQueryTree` 根子树，托盘/虚拟桌面窗口可能误判。
3. **系统托盘图标**：Linux 没有真托盘（详见上）。要让 GNOME 显示图标需要 libappindicator 集成，未做。
4. **Wayland 下热键**：同上，未做。
5. **CI 断言强度**：现在只断言“进程活着”；没断言“快捷键注册成功 / Kotone 窗口出现 / 无 Traceback”。可加强。
6. **发行版兼容**：只在 Ubuntu 22.04 实测过；`install-linux.sh` 对 PEP 668 有自动 `--break-system-packages` 重试，但对 Fedora/Arch 没实测。

### 关键坑（踩过的）
- **QFont 构造**：`QFont("Microsoft YaHei UI", "Noto Sans CJK SC", ...)` 会抛 TypeError（第二个位置参数要的是 pointSize）。用 `setFamilies([...])`。
- **子线程 X11**：`_xopen()` 在非主线程里 XOpenDisplay 可能失败（本机如此）。所以所有 X 连接复用主线程打开的 `_MAIN_X_DPY`，并且只读查询。
- **子线程 Qt**：热键回调只往 `collections.deque` 里 push，主线程 QTimer 取。直接在子线程 `QTimer.singleShot` 不可靠，直接调 QWidget 方法会崩溃。
- **X 错误**：Xlib 在 async 模式遇到 BadWindow 会杀进程。`_xlib()` 在加载时**第一时间**装 `XSetErrorHandler`（注册在定义 XWindowAttributes 之后、任何查询之前）。
- **64 位属性解码**：`XGetWindowProperty` 对 format=32 的值按 C long（8 字节）存，必须按 `sizeof(c_long)` 步长取，否则 int 会被拆错。
- **X 窗口 id 为 0**：`_NET_CLIENT_LIST_STACKING` 尾部可能带 0，拿去查属性会段错误。枚举时必须 `if not win: continue`。
- **X idle 单位**：本机 XScreenSaverQueryInfo 的 idle 是个巨大值（~141281），GNOME 接口才准。所以 idle 顺序是 GNOME → KDE → XSS，且 XSS 结果 clamp 到 8h。
- **本机会话的进程回收**：`&` 起在后台的进程，在这条 bash 命令结束后会被清理（沙箱 bwrap 的 --die-with-parent / --unshare-pid 行为）。要验证桌宠存活，必须在**同一条命令里** `&` 后 sleep 再断言；跨命令不要假设它还活着。见 §5。
- **pkill -f**：不要匹配 `main.py` 这种通用串，会杀掉执行它的 shell。
- **`/tmp` 不持久**：实测在 `/tmp` 里克隆/写入的文件跨 bash 调用会消失（沙箱每次都挂一个空的 `/tmp`）。临时文件请写到 `/home/mtuser/.config/` 之类（例如 `~/.config/headless*.log`）。

---

## 7. 建议的下一步（按优先级）

1. **等 GitHub Actions 跑完，核对 3 个 job**
   - 打开 https://github.com/KafuuRabbits/kotone-desktop-pet/actions
   - 关注：`x11` 的 ubuntu-24.04 那格（Python 3.12 / 新库）、`headless` 是否过、`degrade` 是否过
   - 如果 x11 失败：先看日志是不是依赖/显示问题，别直接改代码
2. **加强 CI 断言**（小）：
   - x11 job 里 `grep -q "快捷键：已注册" kotone.log`、`xwininfo -root -tree | grep -q '"Kotone"'`
   - headless job 里断言进程存活即可（热键失败是预期）
3. **`install-linux.sh` 端到端复测**（本机已验证过一次，改动后要再跑）：
   ```bash
   KOTONE_PREFIX=/tmp/kt KOTONE_BIN=/tmp/kt/bin XDG_DESKTOP_DIR=/tmp/kt/desktop \
     XDG_CONFIG_HOME=/tmp/kt/config bash install-linux.sh --no-start
   KOTONE_PREFIX=/tmp/kt ... bash install-linux.sh --uninstall
   ```
   注意：`/tmp` 在沙箱里可能不持久，用 `/home/mtuser/.kotone-install-test` 之类。
4. **Wayland 调研**（大）：评估用 xdg-desktop-portal 的 ScreenCast/RemoteDesktop 或 libei 替代 X11 的可行性；不建议在没调研前动代码。
5. **文档合并**：`LINUX.md` 和 `README_LINUX.md` 内容重叠，可合成一份（README_LINUX.md 面向用安装脚本的用户；LINUX.md 偏技术）。
6. **可选**：给上游提 PR（用户明确说暂不提，先别做）。

---

## 8. 怎么推代码

```bash
cd /home/mtuser/.kotone-inspect
git add -A
git -c user.name="Kotone Linux port" -c user.email="linux@local" commit -m "..."
git push fork linux:linux
```

不要 `git push origin`（上游不是你的）。确认 `git remote -v` 里 `fork` 指向 `KafuuRabbits/kotone-desktop-pet`。

---

## 9. 快速核验清单（接手第一件事）

```bash
cd /home/mtuser/.kotone-inspect
git log --oneline -3            # HEAD 应为 f2b46c2 或更新
git status -sb                  # 应干净
python3 -m py_compile main.py linux_platform.py && echo COMPILE_OK
grep -n "IS_LINUX" main.py | wc -l          # 分派点数量（当前 ~30）
grep -n "def " linux_platform.py | wc -l    # 平台函数数量
tail -5 kotone.log              # 最近启动日志
ls ~/桌面/launch-kotone.sh ~/.config/autostart/kotone-pet.desktop
```

如果上面都正常，你就成功接手了。
