# -*- coding: utf-8 -*-
"""
Kotone — Windows 圣诞主题棉花娃娃桌面宠物 (PyQt6)

特性：
- 无边框、背景完全透明、置顶显示、透明区域自动鼠标穿透、仅保留系统托盘图标
- 支持戴圣诞帽 / 摘掉圣诞帽两套完整 12 张立绘实时切换
- 自动背景去底（边缘扫描线泛洪填充 + 边缘防黑/白边柔化，保护眼睛高光与眼珠）
- 统一脚底中心锚点与相对比例对齐，动作切换零跳动、脱帽不缩放突变
- 60 FPS 丝滑物理动画：呼吸微缩放、企鹅摇摆散步、戳脸开心与爱心粒子、拎起惯性摆动、重力下落与果冻回弹、滚轮缩放
- 圣诞红白圆角气泡右键菜单：投喂道具（代码绘制 Q 版图标回退）、戴/摘帽子（金星粒子）、全屏穿透下雪、乖乖坐好、墙角面壁
"""

from __future__ import annotations

import base64
import ctypes
import datetime
import io
import json
import logging
import logging.handlers
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import wave
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter
from PyQt6.QtCore import (
    QAbstractNativeEventFilter,
    QDate,
    QDateTime,
    QElapsedTimer,
    QIODevice,
    QObject,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTime,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QIcon,
    QImage,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QTransform,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QKeySequenceEdit,
    QSpinBox,
    QTimeEdit,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QScrollArea,
    QLayout,
    QSizePolicy,
    QProgressBar,
    QPushButton,
    QSlider,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

try:
    from PyQt6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices, QSoundEffect
    HAS_QT_MULTIMEDIA = True
except ImportError:
    HAS_QT_MULTIMEDIA = False

try:
    from PyQt6.QtNetwork import QLocalServer, QLocalSocket
    HAS_QT_NETWORK = True
except ImportError:
    HAS_QT_NETWORK = False

try:
    import winsound
except ImportError:
    winsound = None  # type: ignore

try:
    import linux_platform as _linux
except ImportError:  # 打包版可能没有这个文件
    _linux = None  # type: ignore


# =============================================================================
# 常量与路径配置（同时兼容源码直接运行与 PyInstaller 单文件 .exe 打包运行）
# =============================================================================

IS_FROZEN = bool(getattr(sys, "frozen", False))
if IS_FROZEN:
    # 打包为独立 exe 时：内嵌素材在 _MEIPASS，程序目录为 exe 所在目录，存档写入 LocalAppData 保持桌面整洁
    ASSET_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
    BASE_DIR = ASSET_DIR
    _USER_DATA_DIR = os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
        "KotonePet",
    )
    os.makedirs(_USER_DATA_DIR, exist_ok=True)
    SAVE_FILE = os.path.join(_USER_DATA_DIR, "kotone_save.json")
    SOUNDS_DIR = os.path.join(ASSET_DIR, "sounds")
    LOG_FILE = os.path.join(_USER_DATA_DIR, "kotone.log")
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    ASSET_DIR = BASE_DIR
    APP_DIR = BASE_DIR
    SAVE_FILE = os.path.join(BASE_DIR, "kotone_save.json")
    SOUNDS_DIR = os.path.join(BASE_DIR, "sounds")
    LOG_FILE = os.path.join(BASE_DIR, "kotone.log")

SAVE_BACKUP_FILE = SAVE_FILE + ".bak"
TODO_FILE = os.path.join(os.path.dirname(SAVE_FILE), "kotone_todos.json")

# 开机自启动写入当前用户的注册表 Run 键（不需要管理员权限）
AUTOSTART_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE_NAME = "KotonePet"


# =============================================================================
# 运行日志与崩溃保护（pythonw / exe 没有控制台，出错时写入 kotone.log 便于排查）
# =============================================================================

log = logging.getLogger("kotone")


def setup_logging() -> None:
    """日志写入 kotone.log（单个最多 512KB，保留 2 个旧文件），并接管未捕获异常。"""
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    try:
        handler = logging.handlers.RotatingFileHandler(
            LOG_FILE, maxBytes=512 * 1024, backupCount=2, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        log.addHandler(handler)
    except Exception:
        log.addHandler(logging.NullHandler())

    def _excepthook(exc_type, exc, tb) -> None:
        # PyQt6 默认会在槽函数抛出未捕获异常时直接终止整个程序（桌宠会“凭空消失”）；
        # 这里改为记录日志并继续运行，单次动画/菜单出错不再导致闪退。
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.error("未捕获异常:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))

    sys.excepthook = _excepthook


CLOTHES_DIR_NAME = "clothes"


def resolve_asset_path(filename: str) -> str:
    """
    优先查找程序同级目录（便于自定义覆盖），再找同级的 clothes 文件夹，
    最后回退到内嵌资源目录（同样先看里面的 clothes 文件夹）。
    """
    for base in (APP_DIR, ASSET_DIR):
        for sub in ("", CLOTHES_DIR_NAME):
            p = os.path.join(base, sub, filename) if sub else os.path.join(base, filename)
            if os.path.isfile(p):
                return p
    return os.path.join(APP_DIR, CLOTHES_DIR_NAME, filename)

# 12 张角色素材严格映射：(has_hat, action_key) -> filename
SPRITE_FILES: Dict[Tuple[bool, str], str] = {
    # 戴圣诞帽状态 (has_hat = True)
    (True, "idle"): "01_front.png",
    (True, "side"): "02_side.png",
    (True, "back"): "03_back.png",
    (True, "sitting"): "05_sitting.png",
    (True, "happy"): "06_happy_hat.png",
    (True, "lifted"): "08_lifted_hat.png",
    # 摘掉圣诞帽状态 (has_hat = False)
    (False, "idle"): "04_no_hat.png",
    (False, "side"): "11_side_no_hat.png",
    (False, "back"): "12_back_no_hat.png",
    (False, "sitting"): "10_sitting_no_hat.png",
    (False, "happy"): "07_happy_no_hat.png",
    (False, "lifted"): "09_lifted_no_hat.png",
}


@dataclass(frozen=True)
class Outfit:
    id: str
    name: str
    icon: str
    files: Dict[Tuple[bool, str], str]
    hat_name: str          # 空字符串 = 这套衣服没有帽子（戴/摘帽子功能隐藏）
    flip_side: bool        # 侧身图朝向和圣诞装相反时水平翻转，保证走路方向一致
    arm_swing: bool        # 走路时前后摆手（手被斗篷挡住的衣服不摆）
    generic: bool          # 非圣诞装：用通用算法识别眼睛 / 裙摆 / 小脚
    look: str              # 给 AI 人设用的穿着描述
    lines: Tuple[str, ...] = ()   # 穿这套衣服时额外的闲聊台词
    price: int = 0         # 0 = 免费；否则要在小卖部用金币买
    seasons: Tuple[Tuple[str, str], ...] = ()   # 自动换装的日期段 ("MM-DD", "MM-DD")，可以跨年
    face_swap: str = "table"   # 拎起来换成圣诞装的瞪圆眼：table 按标定表 / auto 自动找眼睛 / off 不换
    custom: bool = False   # 用户自己在 clothes 里加的衣服
    folder: str = ""       # 自定义衣服所在的文件夹
    accent: str = ""       # 界面边框主色（空 = 圣诞粉）


OUTFITS: List[Outfit] = [
    Outfit("christmas", "圣诞装", "🎄", SPRITE_FILES, "圣诞帽", False, True, False,
           "红白圣诞裙、圣诞帽和小斗篷", seasons=(("12-01", "12-31"),)),
    Outfit("halloween", "万圣节魔女装", "🎃", {
        (True, "idle"): "Halloween_01_front.png",
        (True, "side"): "Halloween_02_side.png",
        (True, "back"): "Halloween_03_back.png",
        (True, "sitting"): "Halloween_04_sitting_hat.png",
        (True, "happy"): "Halloween_05_happy_hat.png",
        (True, "lifted"): "Halloween_06_lifted_hat.png",
        (False, "idle"): "Halloween_07_front_no_hat.png",
        (False, "side"): "Halloween_08_side_no_hat.png",
        (False, "back"): "Halloween_09_back_no_hat.png",
        (False, "sitting"): "Halloween_10_sitting_no_hat.png",
        (False, "happy"): "Halloween_11_happy_no_hat.png",
        (False, "lifted"): "Halloween_12_lifted_no_hat.png",
    }, "魔女帽", True, False, True,
           "紫色魔女帽、蝙蝠翅膀小斗篷、条纹外套配紫色格子短裙",
           ("Trick or Treat！不给糖就捣蛋哦🎃", "魔女帽是不是很神气~🧙", "小斗篷一甩，变身魔女！✨",
            "今晚要去收集好多好多糖果🍬"),
           price=260, seasons=(("10-20", "11-01"),), accent="#9B6FD6"),
    Outfit("daily", "日常私服", "👕", {
        (hat, act): f"daily_{name}.png"
        for hat in (True, False)
        for act, name in (("idle", "01_front"), ("side", "02_side"), ("back", "03_back"),
                          ("sitting", "04_sitting"), ("happy", "05_happy"), ("lifted", "06_lifted"))
    }, "", False, True, True,
           "粉绿条纹外套、黄色 T 恤和紫色格子短裙，头发上别着红色 X 发卡",
           ("今天穿私服~好看吗？", "红色小发卡是我的幸运物哦♡", "穿得轻松一点，陪你一整天~",
            "这件条纹外套超软的！"), accent="#FAD356"),
]
OUTFIT_BY_ID: Dict[str, Outfit] = {o.id: o for o in OUTFITS}
BUILTIN_OUTFITS: List[Outfit] = list(OUTFITS)
DEFAULT_OUTFIT = "christmas"
DEFAULT_SEASON_OUTFIT = "daily"     # 不在任何节日里时，自动换装穿这套

# ---- 自定义衣服：clothes 里每个子文件夹就是一套，按文件名里的关键词认图 ----
_ACTION_WORDS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("lifted", ("lift", "拎", "抱起", "举")),
    ("sitting", ("sit", "坐")),
    ("happy", ("happy", "开心", "笑")),
    ("back", ("back", "背")),
    ("side", ("side", "侧")),
    ("idle", ("front", "idle", "stand", "正面", "站")),
)
_NO_HAT_WORDS = ("no_hat", "nohat", "no-hat", "no hat", "无帽", "没帽", "摘帽", "不戴帽")
_IMG_EXTS = (".png", ".webp", ".jpg", ".jpeg")
OUTFIT_INFO_FILES = ("info.txt", "设置.txt", "说明.txt", "outfit.txt")
OUTFIT_TEMPLATE_NAME = "新衣服模板（照着放图就行）"
OUTFIT_TEMPLATE_INFO = """# 这是 Kotone 的自定义衣服说明。复制这个文件夹、改个名字，把图片放进去，她就多一套衣服啦。
# （带 # 的行是注释，不用管。这个模板文件夹本身没放图片，所以不会出现在换衣服菜单里。）
#
# 图片文件名里只要带下面的关键词就能认出来（png / jpg / webp 都行，大小随意，背景透明或纯色都可以）：
#   正面 / front  —— 必须要有，其它缺了会先用正面图顶上
#   侧面 / side   —— 走路
#   背面 / back   —— 去墙角面壁
#   坐 / sit      —— 乖乖坐好、午睡（会自动画闭眼睡颜）
#   开心 / happy  —— 开心、跳舞
#   拎 / lift     —— 被拎起来（会自动换成瞪圆眼睛的表情，小脚会乱踢）
# 如果有帽子：戴帽子的正常命名，摘掉帽子的在文件名里再加「无帽」或 no_hat，例如「正面_无帽.png」
#
# 下面这些都可以不写，不写就用默认值：
名字=新衣服
图标=👗
# 帽子的名字（只有放了「无帽」图片才有用）
帽子=帽子
# 小卖部价格，0 或不写就是免费
价格=0
# 按节日自动换装的日期（月-日~月-日，可以跨年；多段用逗号隔开），例如 春节：01-20~02-15
日期=
# 走路时要不要摆手（手被斗篷挡住时写「否」）
走路摆手=是
# 被拎起来时要不要换成瞪圆眼睛
换脸=是
# 穿这套时窗口边框的颜色（#开头的 6 位颜色，不写就是圣诞粉），例如 #8FC9A8
边框颜色=
# 给 AI 看的穿着描述
描述=
# 穿这套时的闲聊台词，用 | 隔开
台词=
"""


def _is_yes(v: str) -> bool:
    return v.strip().lower() not in ("否", "不", "不要", "no", "n", "false", "0", "关", "off")


def _parse_outfit_info(folder: str) -> Dict[str, str]:
    for name in OUTFIT_INFO_FILES:
        p = os.path.join(folder, name)
        if not os.path.isfile(p):
            continue
        raw = open(p, "rb").read()
        for enc in ("utf-8-sig", "gbk"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("utf-8", errors="ignore")
        info: Dict[str, str] = {}
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = re.match(r"^([^=：:]+)\s*[=：:]\s*(.*)$", line)
            if m:
                info[m.group(1).strip()] = m.group(2).strip()
        return info
    return {}


def _parse_hex_color(s: str) -> str:
    m = re.match(r"^\s*#?([0-9A-Fa-f]{6})\s*$", s or "")
    return ("#" + m.group(1).upper()) if m else ""


def _parse_md(s: str) -> Optional[str]:
    m = re.match(r"^\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*日?\s*$", s)
    if not m:
        return None
    mo, d = int(m.group(1)), int(m.group(2))
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return None
    return f"{mo:02d}-{d:02d}"


def parse_season_ranges(text: str) -> Tuple[Tuple[str, str], ...]:
    out = []
    for part in re.split(r"[,，;；、]", text or ""):
        if not part.strip():
            continue
        bits = re.split(r"\s*[~～至到]\s*|\s+-\s+", part.strip())
        if len(bits) == 1:
            a = b = _parse_md(bits[0])
        elif len(bits) == 2:
            a, b = _parse_md(bits[0]), _parse_md(bits[1])
        else:
            continue
        if a and b:
            out.append((a, b))
    return tuple(out)


def _classify_image(fname: str) -> Optional[Tuple[str, bool]]:
    """文件名 → (动作, 是否无帽)。认不出来返回 None。"""
    low = os.path.splitext(fname)[0].lower()
    bare = any(w in low for w in _NO_HAT_WORDS)
    for w in _NO_HAT_WORDS:
        low = low.replace(w, " ")
    for action, words in _ACTION_WORDS:
        if any(w in low for w in words):
            return action, bare
    return None


def clothes_roots() -> List[str]:
    roots: List[str] = []
    for base in (APP_DIR, ASSET_DIR):
        p = os.path.normcase(os.path.abspath(os.path.join(base, CLOTHES_DIR_NAME)))
        if os.path.isdir(p) and p not in [os.path.normcase(r) for r in roots]:
            roots.append(os.path.join(base, CLOTHES_DIR_NAME))
    return roots


def scan_custom_outfits() -> List[Outfit]:
    found: List[Outfit] = []
    seen = set()
    for root in clothes_roots():
        try:
            subs = sorted(os.listdir(root))
        except OSError:
            continue
        for sub in subs:
            folder = os.path.join(root, sub)
            if not os.path.isdir(folder) or sub.startswith(".") or ("custom:" + sub) in seen:
                continue
            hat_imgs: Dict[str, str] = {}
            bare_imgs: Dict[str, str] = {}
            try:
                names = sorted(os.listdir(folder))
            except OSError:
                continue
            for fname in names:
                if not fname.lower().endswith(_IMG_EXTS):
                    continue
                kind = _classify_image(fname)
                if kind is None:
                    continue
                action, bare = kind
                (bare_imgs if bare else hat_imgs).setdefault(action, fname)
            if "idle" not in hat_imgs and "idle" not in bare_imgs:
                continue
            has_hat = bool(hat_imgs) and bool(bare_imgs)
            if not has_hat:
                hat_imgs = {**bare_imgs, **hat_imgs}
                bare_imgs = hat_imgs
            files: Dict[Tuple[bool, str], str] = {}
            for flag in (True, False):
                mine, other = (hat_imgs, bare_imgs) if flag else (bare_imgs, hat_imgs)
                for action, _ in _ACTION_WORDS:
                    fname = mine.get(action) or other.get(action) or mine.get("idle") or other.get("idle")
                    files[(flag, action)] = os.path.join(CLOTHES_DIR_NAME, sub, fname)
            info = _parse_outfit_info(folder)
            name = info.get("名字") or sub
            try:
                price = max(0, min(99999, int(float(info.get("价格", "0") or 0))))
            except ValueError:
                price = 0
            lines = tuple(s.strip() for s in re.split(r"[|｜]", info.get("台词", "")) if s.strip())
            oid = "custom:" + sub
            seen.add(oid)
            found.append(Outfit(
                oid, name[:20], (info.get("图标") or "👗")[:4], files,
                ((info.get("帽子") or "帽子")[:10]) if has_hat else "",
                False,
                _is_yes(info.get("走路摆手", "是")),
                True,
                info.get("描述") or f"自己设计的「{name}」",
                lines, price, parse_season_ranges(info.get("日期", "")),
                "auto" if _is_yes(info.get("换脸", "是")) else "off",
                True, folder,
                _parse_hex_color(info.get("边框颜色", "") or info.get("颜色", "")),
            ))
    return found


def refresh_custom_outfits() -> List[Outfit]:
    """重新扫描 clothes 里的子文件夹（新放进去的衣服不用重启就能出现在菜单里）。"""
    try:
        customs = scan_custom_outfits()
    except Exception as exc:
        log.warning("扫描自定义衣服失败：%s", exc)
        customs = [o for o in OUTFITS if o.custom]
    OUTFITS[:] = BUILTIN_OUTFITS + customs
    OUTFIT_BY_ID.clear()
    OUTFIT_BY_ID.update({o.id: o for o in OUTFITS})
    return customs


def ensure_outfit_template() -> None:
    """在 clothes 里放一个空的模板文件夹（只放说明，没有图片，所以不会变成一套衣服）。"""
    root = os.path.join(APP_DIR, CLOTHES_DIR_NAME)
    if not os.path.isdir(root):
        return
    folder = os.path.join(root, OUTFIT_TEMPLATE_NAME)
    if os.path.exists(folder):
        return
    try:
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "info.txt"), "w", encoding="utf-8-sig") as fh:
            fh.write(OUTFIT_TEMPLATE_INFO)
    except OSError as exc:
        log.warning("创建衣服模板失败：%s", exc)


def _md_in_range(md: str, a: str, b: str) -> bool:
    return a <= md <= b if a <= b else (md >= a or md <= b)


def season_outfit_for(day: datetime.date, outfits: Optional[List[Outfit]] = None) -> str:
    """这一天按节日该穿哪套：日期段最短（最具体）的优先；都不在就穿日常私服。"""
    md = day.strftime("%m-%d")
    best: Optional[Tuple[int, str]] = None
    for o in (outfits if outfits is not None else OUTFITS):
        for a, b in o.seasons:
            if not _md_in_range(md, a, b):
                continue
            try:
                da = datetime.date(2001, int(a[:2]), int(a[3:]))
                db = datetime.date(2001 if a <= b else 2002, int(b[:2]), int(b[3:]))
                span = (db - da).days
            except ValueError:      # 比如写了 02-30
                span = 366
            if best is None or span < best[0]:
                best = (span, o.id)
    return best[1] if best else DEFAULT_SEASON_OUTFIT


def season_start_for(day: datetime.date, outfits: Optional[List[Outfit]] = None) -> datetime.date:
    """当前这段“季节”是从哪天开始的（用来判断是不是进入了新的季节）。"""
    target = season_outfit_for(day, outfits)
    d = day
    for _ in range(370):
        prev = d - datetime.timedelta(days=1)
        if season_outfit_for(prev, outfits) != target:
            break
        d = prev
    return d


refresh_custom_outfits()

# 新衣服被拎起来时换成和圣诞装一样的“瞪圆眼睛”表情：
# 把 08_lifted_hat 的双眼按两眼中心对齐（平移 + 缩放 + 旋转）移植过去。坐标都按 1024x1024 画布标定。
LIFTED_FACE_SOURCE = "08_lifted_hat.png"
LIFTED_FACE_SOURCE_EYES: Tuple[Tuple[int, int], Tuple[int, int]] = ((452, 422), (640, 445))
LIFTED_FACE_TARGETS: Dict[str, Tuple[Tuple[int, int], Tuple[int, int]]] = {
    "Halloween_06_lifted_hat.png": ((452, 458), (612, 470)),
    "Halloween_12_lifted_no_hat.png": ((447, 495), (610, 500)),
    "daily_06_lifted.png": ((430, 480), (632, 470)),
}


def peek_saved_outfit() -> str:
    """启动时先偷看一眼存档里穿的是哪套衣服，避免先加载圣诞装再换一遍。"""
    for path in (SAVE_FILE, SAVE_BACKUP_FILE):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                oid = json.load(fh).get("outfit", DEFAULT_OUTFIT)
            return oid if oid in OUTFIT_BY_ID else DEFAULT_OUTFIT
        except Exception:
            continue
    return DEFAULT_OUTFIT


def outfit_available(outfit: Outfit) -> bool:
    """这套衣服的图片是否都在（缺图就不出现在换装菜单里）。"""
    return all(os.path.isfile(resolve_asset_path(f)) for f in set(outfit.files.values()))


# -----------------------------------------------------------------------------
# 立绘缓存：处理好的图（去底、闭眼脸、睡颜、走路摆手、踢脚）存成 PNG，下次启动/换装直接读
# 原图改动（大小或修改时间变化）或算法版本变化时自动重新处理
# -----------------------------------------------------------------------------
ASSET_CACHE_VERSION = "2"     # 2：闭眼脸把眼睛残影盖干净
SPRITE_CACHE_DIR = os.path.join(os.path.dirname(SAVE_FILE), "kotone_cache")


def _file_sig(filename: str) -> list:
    p = resolve_asset_path(filename)
    try:
        st = os.stat(p)
        return [os.path.basename(p), st.st_size, st.st_mtime_ns]
    except OSError:
        return [filename, -1, 0]


def outfit_cache_key(outfit: Outfit) -> str:
    import hashlib
    files = sorted(set(outfit.files.values()))
    extra = [LIFTED_FACE_SOURCE, SPRITE_FILES[(True, "happy")]]
    payload = {
        "v": ASSET_CACHE_VERSION,
        "outfit": [outfit.id, outfit.flip_side, outfit.arm_swing, outfit.generic, outfit.face_swap,
                   sorted((f"{int(k[0])}|{k[1]}", v) for k, v in outfit.files.items())],
        "files": [_file_sig(f) for f in files + extra],
        "faces": {k: v for k, v in LIFTED_FACE_TARGETS.items()},
        "src_eyes": LIFTED_FACE_SOURCE_EYES,
    }
    return hashlib.sha1(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _qpixmap_to_numpy(pm: QPixmap) -> np.ndarray:
    img = pm.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = img.width(), img.height()
    ptr = img.constBits()
    ptr.setsize(img.sizeInBytes())
    arr = np.frombuffer(ptr, dtype=np.uint8).reshape(h, img.bytesPerLine())[:, : w * 4]
    return arr.reshape(h, w, 4).copy()


def _cache_dir_for(oid: str, key: str) -> str:
    safe = re.sub(r"[^0-9A-Za-z_\-]", "_", oid)
    return os.path.join(SPRITE_CACHE_DIR, f"{safe}-{key}")


def save_outfit_cache(oid: str, key: str, pack: dict) -> None:
    """把一套衣服处理好的图片写进缓存（在主线程把 QPixmap 转成 QImage，后台线程写盘）。"""
    images: Dict[int, Tuple[str, QImage]] = {}

    def ref(pm: QPixmap) -> str:
        k = id(pm)
        if k not in images:
            images[k] = (f"i{len(images)}.png", pm.toImage())
        return images[k][0]

    meta: dict = {"version": ASSET_CACHE_VERSION, "ref_rel_height": pack["ref_rel_height"],
                  "sprites": {}, "walk": {}, "lifted": {}, "touch": {}}
    for (hat, act), sp in pack["sprites"].items():
        meta["sprites"][f"{int(hat)}|{act}"] = {"img": ref(sp.pixmap), "w": sp.width, "h": sp.height,
                                                "rel": sp.rel_height, "ax": sp.anchor_x_ratio}
    for hat, rig in pack["walk_rigs"].items():
        meta["walk"][str(int(hat))] = None if rig is None else {
            "body": ref(rig.body_pixmap), "arm": ref(rig.arm_pixmap), "far": ref(rig.far_arm_pixmap),
            "p": [rig.pivot_x, rig.pivot_y, rig.far_pivot_x, rig.far_pivot_y]}
    for hat, rig in pack["lifted_rigs"].items():
        meta["lifted"][str(int(hat))] = None if rig is None else {
            "body": ref(rig.body_pixmap), "left": ref(rig.left_leg_pixmap), "right": ref(rig.right_leg_pixmap),
            "lp": list(rig.left_leg_pivot), "rp": list(rig.right_leg_pivot)}
    for (hat, act), z in pack["touch_zones"].items():
        meta["touch"][f"{int(hat)}|{act}"] = list(z)
    final = _cache_dir_for(oid, key)
    jobs = list(images.values())

    def _write() -> None:
        tmp = final + f".tmp{os.getpid()}_{threading.get_ident()}"
        try:
            os.makedirs(tmp, exist_ok=True)
            for name, img in jobs:
                if not img.save(os.path.join(tmp, name), "PNG", 10):     # 后台写，压缩率高一点省空间
                    raise OSError(f"写入 {name} 失败")
            with open(os.path.join(tmp, "meta.json"), "w", encoding="utf-8") as fh:
                json.dump(meta, fh, ensure_ascii=False)
            if os.path.isdir(final):
                shutil.rmtree(final, ignore_errors=True)
            os.replace(tmp, final)
            # 清掉这套衣服的旧缓存
            prefix = os.path.basename(final).rsplit("-", 1)[0] + "-"
            for d in os.listdir(SPRITE_CACHE_DIR):
                p = os.path.join(SPRITE_CACHE_DIR, d)
                if d.startswith(prefix) and p != final and os.path.isdir(p):
                    shutil.rmtree(p, ignore_errors=True)
            log.info("立绘缓存已写入：%s", os.path.basename(final))
        except Exception as exc:
            log.warning("写立绘缓存失败（下次会重新处理，不影响使用）：%s", exc)
            shutil.rmtree(tmp, ignore_errors=True)

    threading.Thread(target=_write, name=f"cache-{oid}", daemon=True).start()


def load_outfit_cache(oid: str, key: str) -> Optional[dict]:
    """读缓存；任何一点不对（缺文件、版本不同、图片坏了）都返回 None，改为重新处理。"""
    d = _cache_dir_for(oid, key)
    meta_path = os.path.join(d, "meta.json")
    if not os.path.isfile(meta_path):
        return None
    try:
        with open(meta_path, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
        if meta.get("version") != ASSET_CACHE_VERSION:
            return None
        pms: Dict[str, QPixmap] = {}

        def pm(name: str) -> QPixmap:
            if name not in pms:
                img = QImage(os.path.join(d, name))
                if img.isNull():
                    raise ValueError(f"缓存图片损坏：{name}")
                pms[name] = QPixmap.fromImage(img)
            return pms[name]

        sprites: Dict[Tuple[bool, str], ProcessedSprite] = {}
        shared: Dict[tuple, ProcessedSprite] = {}
        for k, s in meta["sprites"].items():
            hat, act = k.split("|", 1)
            sig = (s["img"], s["w"], s["h"], s["rel"], s["ax"])
            sp = shared.get(sig)
            if sp is None:
                p = pm(s["img"])
                sp = ProcessedSprite(pixmap=p, rgba=_qpixmap_to_numpy(p), width=int(s["w"]), height=int(s["h"]),
                                     rel_height=float(s["rel"]), anchor_x_ratio=float(s["ax"]))
                shared[sig] = sp
            sprites[(hat == "1", act)] = sp
        walk: Dict[bool, Optional[RiggedWalkSprite]] = {}
        for k, r in meta["walk"].items():
            walk[k == "1"] = None if r is None else RiggedWalkSprite(
                pm(r["body"]), pm(r["arm"]), pm(r["far"]), *[float(v) for v in r["p"]])
        lifted: Dict[bool, Optional[RiggedLiftedSprite]] = {}
        for k, r in meta["lifted"].items():
            lifted[k == "1"] = None if r is None else RiggedLiftedSprite(
                pm(r["body"]), pm(r["left"]), tuple(float(v) for v in r["lp"]),
                pm(r["right"]), tuple(float(v) for v in r["rp"]))
        touch = {}
        for k, z in meta["touch"].items():
            hat, act = k.split("|", 1)
            touch[(hat == "1", act)] = tuple(float(v) for v in z)
        need = [(h, a) for h in (True, False) for a in ("idle", "side", "back", "sitting", "happy", "lifted", "sleeping")]
        if not all(k in sprites for k in need):
            return None
        return {"sprites": sprites, "walk_rigs": walk, "lifted_rigs": lifted, "touch_zones": touch,
                "ref_rel_height": float(meta["ref_rel_height"])}
    except Exception as exc:
        log.warning("立绘缓存读取失败，改为重新处理：%s", exc)
        return None

PROP_FILES: Dict[str, str] = {
    "cocoa": "prop_cocoa.png",
    "gingerbread": "prop_gingerbread.png",
    "gift": "prop_gift.png",
    "cake": "prop_cake.png",
    "apple": "prop_apple.png",
    "pudding": "prop_pudding.png",
    "milktea": "prop_milktea.png",
}

# 显示尺寸范围（以默认站立戴帽高度为基准）
DEFAULT_HEIGHT = 180.0
MIN_HEIGHT = 100.0
MAX_HEIGHT = 350.0

# 主循环刷新间隔（毫秒）：动作中 / 静止待机 / 因全屏而隐藏
TICK_INTERVAL_FAST_MS = 16
TICK_INTERVAL_IDLE_MS = 45
TICK_INTERVAL_HIDDEN_MS = 250

# 预处理最大边长（足够支撑 350px @ 200% DPI 清晰显示，同时大幅加快去底速度）
MAX_PREPROCESS_DIM = 800

# 状态枚举常量
STATE_IDLE = "idle"
STATE_WALK = "walk"
STATE_LIFTED = "lifted"
STATE_FALLING = "falling"
STATE_SITTING = "sitting"
STATE_WALK_TO_CORNER = "walk_to_corner"
STATE_CORNER = "corner"
STATE_WALK_TO_CENTER = "walk_to_center"
STATE_DANCING = "dancing"
STATE_HIDE_SEEK = "hide_seek"
STATE_PLAY_YARN = "play_yarn"
STATE_FIREWORKS = "fireworks"
STATE_BUBBLES = "bubbles"
STATE_NAPPING = "napping"
STATE_SLEEPING = "sleeping"   # 你离开电脑太久，她自己睡着了（你回来时会醒）
STATE_WINDOW_HOP = "window_hop"   # 从一个窗口顶上跳到旁边更低的窗口顶上
STATE_MAGIC = "magic"             # 商店玩具：挥魔法棒下星星雨
STATE_GACHA = "gacha"             # 扭蛋机表演中：站在扭蛋机旁边，跳过去拍一下

# 窗口间跳跃：只能从高往低跳，两个窗口离太远就不跳
WINDOW_HOP_CHANCE = 0.45      # 在窗口上散步时，有多大概率去找旁边能跳过去的窗口
WINDOW_HOP_MIN_DROP = 6.0     # 目标窗口顶边至少要比脚下低这么多（一样高不算“往下”）

# 好感度等级定义：(最低好感, 等级名, 专属解锁对话列表)
AFFECTION_TIERS: List[Tuple[int, str, List[str]]] = [
    (
        0,
        "Lv.1 初次相遇",
        [
            "初次见面，我是 Kotone，请多关照呀♡",
            "我还是一只刚来的圣诞棉花娃娃呢~",
            "轻轻戳戳我，我会很开心的哦！",
            "你的桌面好温暖呀，我可以住在这里吗？",
        ],
    ),
    (
        30,
        "Lv.2 慢慢熟络",
        [
            "和你待在一起越来越安心啦♪",
            "悄悄告诉你，被你摸头的时候超舒服的~",
            "今天也在努力工作/学习吗？我为你加油哦！",
            "想玩的时候随时右键叫我陪你玩呀🎮",
        ],
    ),
    (
        80,
        "Lv.3 贴心好友",
        [
            "不管你忙多久，我都会在任务栏等你♡",
            "累了的话一定要歇一歇，我会担心的！",
            "和你在一起的每一天都像圣诞节一样闪亮✨",
            "我们已经是很要好的朋友啦，对吧♪",
        ],
    ),
    (
        160,
        "Lv.4 超级喜欢",
        [
            "最最最喜欢你啦！！(♡˙︶˙♡)",
            "只要你在屏幕前，我就觉得超级幸福✨",
            "不许把人家忘在角落里，要多看看我哦~",
            "今天也是满心欢喜陪伴你的一天♡",
        ],
    ),
    (
        300,
        "Lv.5 心心相印",
        [
            "无论过多少个冬天，Kotone 都会永远陪着你♡",
            "你就是我全世界最珍贵的圣诞礼物✨",
            "心心相印达成！每天都要贴贴一万次♡",
            "只要和你在一起，连发呆都变成最棒的时光♪",
        ],
    ),
]


# 左键点击戳脸/摸摸的专属互动台词库（按好感度等级递进解锁，配合洗牌队列确保不重复）
CLICK_REACTIONS_COMMON: List[str] = [
    "呀！好痒呀，咯咯笑~",
    "软绵绵的棉花手感很棒吧♡",
    "诶嘿嘿，脸颊被戳圆啦！",
    "嗯？是在叫我吗♪",
    "摸摸头充电完成⚡",
    "再戳一下我会更开心哦✨",
    "呼呼~被你注意到啦♡",
    "小心把我的小蝴蝶结戳歪啦~",
    "哇！收到你的贴贴能量💕",
    "噗噗~像果冻一样弹弹的吧！",
]

CLICK_REACTIONS_BY_TIER: List[List[str]] = [
    # Lv.1 初次相遇
    [
        "呀！初次被戳有点害羞呢♡",
        "轻轻摸摸的话，我很喜欢哦~",
        "嘿嘿，谢谢你跟我打招呼✨",
        "原来被摸头这么舒服呀♪",
    ],
    # Lv.2 慢慢熟络
    [
        "就知道你会来戳我，嘿嘿♪",
        "摸摸头好安心呀，再来一下嘛~",
        "今天也想一直粘着你哦♡",
        "被你戳脸的时候心情瞬间变好✨",
    ],
    # Lv.3 贴心好友
    [
        "贴贴♡ 给你分一点圣诞好运✨",
        "工作累了吗？多摸摸我放松一下吧！",
        "和你成为好朋友真的太开心啦♪",
        "只要你戳我，我随时都会笑给你看♡",
    ],
    # Lv.4 超级喜欢
    [
        "你的手暖暖的，最喜欢被你摸啦♡",
        "呀~再摸要融化成棉花糖啦！",
        "心里像开了烟花一样开心✨",
        "今天也是超级超级喜欢你的一天♡",
    ],
    # Lv.5 心心相印
    [
        "只要是你，想戳多少次都可以哦♡",
        "贴贴一万次都不够呀(♡˙︶˙♡)",
        "能一直被你这么宠着真的太幸福啦✨",
        "Kotone 永远永远最喜欢你啦♡",
    ],
]


def get_affection_tier(affection: int) -> Tuple[int, str, Optional[int], Optional[str]]:
    """返回 (等级索引 0~4, 当前称号, 下一级所需好感或 None, 下一级称号或 None)。"""
    idx = 0
    for i, (threshold, _, _) in enumerate(AFFECTION_TIERS):
        if affection >= threshold:
            idx = i
    title = AFFECTION_TIERS[idx][1]
    if idx + 1 < len(AFFECTION_TIERS):
        next_req, next_title, _ = AFFECTION_TIERS[idx + 1]
        return idx, title, next_req, next_title
    return idx, title, None, None


# 闲置随机对话库（按通用 / 时间段 / 特殊状态自动组合）
IDLE_CHATTER_GENERAL: List[str] = [
    "戳戳我会有小爱心哦♡",
    "想喝暖呼呼的热可可啦~☕",
    "今天好适合下一场小雪呢❄️",
    "发呆中…(・ω・)",
    "陪你一起看屏幕中✨",
    "软绵绵的棉花娃娃随时待命♡",
    "给我递块姜饼人好不好呀🍪",
    "偷偷看看你在忙什么👀",
    "呼呼~滚轮可以让我变大变小哦",
    "右键菜单里藏着小礼盒呢🎁",
    "轻轻摇一摇~心情变好好♪",
    "累了的话就摸摸我的头吧♡",
    "圣诞季每天都要开开心心✨",
    "哼哼♪ 今天也超努力的你真棒！",
]

IDLE_CHATTER_SITTING: List[str] = [
    "乖乖坐好，绝不打扰你♡",
    "红披风铺好啦，舒舒服服~",
    "安安静静坐着陪你哦✨",
    "需要我的时候随时戳我呀！",
    "坐久了也要记得活动一下肩膀哦~",
]

IDLE_CHATTER_NO_HAT: List[str] = [
    "摘掉圣诞帽感觉头顶轻飘飘的~",
    "没戴帽子是不是也很可爱呀♡",
    "我的圣诞帽先借你保管一下哦👒",
]

IDLE_CHATTER_CORNER: List[str] = [
    "乖乖面壁思过中…",
    "什么时候叫我回屏幕中央呀…",
    "墙角好安静呀，数蚂蚁中…",
]

WEEKDAY_CN = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def time_greeting(now: datetime.datetime) -> str:
    """按节日或时间段给出一句问候。"""
    holiday = get_holiday(now.date())
    if holiday is not None:
        return holiday[1]
    h = now.hour
    if 5 <= h < 9:
        return "早安呀~新的一天也要元气满满☀️"
    if 9 <= h < 12:
        return "上午好！保持节奏，加油加油✨"
    if 12 <= h < 14:
        return "中午啦~记得好好吃顿午饭哦🍱"
    if 14 <= h < 18:
        return "下午茶时间到，来杯热可可吗☕"
    if 18 <= h < 22:
        return "晚上好呀~辛苦一整天啦♡"
    if 22 <= h <= 23:
        return "夜深啦，早点洗漱准备休息吧🌙"
    return "已经凌晨啦！快去睡觉别熬夜哦💤"


def build_time_report() -> str:
    """读取系统当前年月日、星期与时刻，生成可爱的两行报时文案。"""
    now = datetime.datetime.now()
    weekday = WEEKDAY_CN[now.weekday()]
    date_line = f"📅 {now.year}年{now.month:02d}月{now.day:02d}日 {weekday} {now.hour:02d}:{now.minute:02d}"
    return f"{date_line}\n{time_greeting(now)}"


def pick_idle_chatter(
    sit_mode: bool,
    corner_mode: bool,
    has_hat: bool,
    last_text: str,
    hunger: float = 80.0,
    mood: float = 80.0,
    affection: int = 0,
    outfit: str = "christmas",
) -> str:
    """根据当前时间段、桌宠状态、饱食度/心情及已解锁好感度等级随机挑选不重复的闲置对话。"""
    dress = OUTFIT_BY_ID.get(outfit, OUTFIT_BY_ID[DEFAULT_OUTFIT])
    if corner_mode:
        pool = list(IDLE_CHATTER_CORNER)
    else:
        pool = list(IDLE_CHATTER_GENERAL)
        if sit_mode:
            sitting = IDLE_CHATTER_SITTING if dress.id == "christmas" else \
                [s for s in IDLE_CHATTER_SITTING if "披风" not in s]
            pool.extend(sitting * 2)
        if not has_hat and dress.hat_name:
            pool.extend(s.replace("圣诞帽", dress.hat_name) for s in IDLE_CHATTER_NO_HAT)
        pool.extend(dress.lines)

        # 低饱食度 / 低心情专属撒娇提醒
        if hunger < 32.0:
            pool.extend([
                "咕噜噜…肚子有点饿了呢🍪",
                "好想喝杯热可可或者吃块姜饼人呀…",
                "没力气啦，投喂我一点小零食好不好♡",
            ] * 3)
        elif hunger >= 90.0:
            pool.append("吃得饱饱的，幸福感满满♡")

        if mood < 38.0:
            pool.extend([
                "有点无聊啦，右键陪我玩一会儿嘛🎮",
                "想玩毛线球或者看下雪啦❄️",
                "摸摸我或者带我跳舞好不好呀~",
            ] * 3)
        elif mood >= 90.0:
            pool.append("心情超级无敌好♪ 哼着圣诞歌~")

        # 融入当前好感度等级解锁的专属对话（当前等级权重更高，已解锁低级也会偶发回味）
        tier_idx, _, _, _ = get_affection_tier(affection)
        for i in range(tier_idx + 1):
            weight = 3 if i == tier_idx else 1
            pool.extend(AFFECTION_TIERS[i][2] * weight)

        holiday = get_holiday()
        if holiday is not None:
            pool.extend([holiday[1]] * 3)

        h = datetime.datetime.now().hour
        if 5 <= h < 10:
            pool.extend(["早上好呀！伸个懒腰开启今天☀️", "吃过早饭了吗？不许饿肚子哦~"])
        elif 11 <= h < 14:
            pool.extend(["中午啦，今天想吃什么好吃的呀？", "午休一会儿会更有精神哦~"])
        elif 14 <= h < 18:
            pool.extend(["下午犯困的话，摸摸我提提神吧♡", "喝口水休息一下眼睛吧~"])
        elif 18 <= h < 22:
            pool.extend(["傍晚啦，今天过得开心吗？✨", "晚风吹吹，陪你一起放松一下~"])
        else:
            pool.extend(["已经很晚啦，注意保护眼睛哦🌙", "还不睡呀？那我再陪你一会儿♡"])

    candidates = [t for t in pool if t != last_text] or pool
    return random.choice(candidates)


def is_left_mouse_physically_down() -> bool:
    """直接查询系统鼠标左键物理按下状态，防止焦点切换或跨窗松手丢事件导致拎起卡住。"""
    if sys.platform == "win32":
        try:
            # 0x01 = VK_LBUTTON；若系统交换了左右键，0x01 仍对应逻辑主键（SM_SWAPBUTTON 已处理或查询真实物理状态）
            user32 = ctypes.windll.user32
            vk = 0x02 if user32.GetSystemMetrics(23) else 0x01  # 23 = SM_SWAPBUTTON
            return bool(user32.GetAsyncKeyState(vk) & 0x8000)
        except Exception:
            pass
    return bool(QApplication.mouseButtons() & Qt.MouseButton.LeftButton)


# 桌面 / 任务栏自身也是“铺满屏幕”的窗口，判断全屏时必须排除
_SHELL_WINDOW_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}

_user32_typed = None


def _get_user32_typed():
    """独立的 user32 句柄并声明好参数/返回类型，避免 64 位下窗口/显示器句柄被截断。"""
    global _user32_typed
    if _user32_typed is not None:
        return _user32_typed
    from ctypes import wintypes

    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetForegroundWindow.argtypes = []
    u.GetWindowThreadProcessId.restype = wintypes.DWORD
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetClassNameW.restype = ctypes.c_int
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetWindowRect.restype = wintypes.BOOL
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.MonitorFromWindow.restype = wintypes.HMONITOR
    u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    u.GetMonitorInfoW.restype = wintypes.BOOL
    u.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
    u.GetWindowLongW.restype = ctypes.c_long
    u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.IsZoomed.restype = wintypes.BOOL
    u.IsZoomed.argtypes = [wintypes.HWND]
    _user32_typed = u
    return u


def foreground_fullscreen_rect() -> Optional[Tuple[float, float, float, float]]:
    """Linux：当前全屏窗口的矩形（判断全屏自动隐藏用）；不是全屏返回 None。"""
    if not IS_LINUX:
        return None
    try:
        return _linux.foreground_fullscreen()
    except Exception:
        return None


def foreground_fullscreen_monitor() -> Optional[int]:
    """
    若当前前台窗口是全屏程序（看视频 / 打游戏 / 演示 PPT），返回它所在显示器的句柄，否则返回 None。
    只判断其他进程的窗口；普通最大化窗口（带标题栏且不盖住任务栏）不算全屏。
    """
    if sys.platform != "win32":
        return None
    try:
        from ctypes import wintypes

        user32 = _get_user32_typed()
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None

        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            return None

        cls_buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls_buf, 256)
        if cls_buf.value in _SHELL_WINDOW_CLASSES:
            return None

        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None

        MONITOR_DEFAULTTONEAREST = 2
        hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if not hmon:
            return None

        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            return None
        mon = mi.rcMonitor
        covers = (
            rect.left <= mon.left
            and rect.top <= mon.top
            and rect.right >= mon.right
            and rect.bottom >= mon.bottom
        )
        if not covers:
            return None

        # 任务栏自动隐藏时，普通最大化窗口也会铺满屏幕：带标题栏的最大化窗口不算全屏
        GWL_STYLE = -16
        WS_CAPTION = 0x00C00000
        style = user32.GetWindowLongW(hwnd, GWL_STYLE)
        if user32.IsZoomed(hwnd) and (style & WS_CAPTION) == WS_CAPTION:
            return None
        return int(hmon)
    except Exception:
        return None


def monitor_of_window(hwnd: int) -> Optional[int]:
    if sys.platform != "win32" or not hwnd:
        return None
    try:
        hmon = _get_user32_typed().MonitorFromWindow(hwnd, 2)
        return int(hmon) if hmon else None
    except Exception:
        return None


# -----------------------------------------------------------------------------
# “坐在窗口上”用到的窗口枚举与坐标换算（Win32 物理像素 -> Qt 逻辑像素）
# -----------------------------------------------------------------------------

_win_api = None


def _get_win_api():
    global _win_api
    if _win_api is not None:
        return _win_api
    from ctypes import wintypes

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]

    u = ctypes.WinDLL("user32")
    d = ctypes.WinDLL("dwmapi")
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    u.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
    u.EnumWindows.restype = wintypes.BOOL
    for name in ("IsWindowVisible", "IsIconic", "IsWindow", "IsZoomed"):
        fn = getattr(u, name)
        fn.argtypes = [wintypes.HWND]
        fn.restype = wintypes.BOOL
    u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetWindowLongW.restype = ctypes.c_long
    u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    u.GetWindowTextLengthW.restype = ctypes.c_int
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowThreadProcessId.restype = wintypes.DWORD
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetClassNameW.restype = ctypes.c_int
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.GetWindowRect.restype = wintypes.BOOL
    u.MonitorFromRect.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD]
    u.MonitorFromRect.restype = wintypes.HMONITOR
    u.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
    u.GetMonitorInfoW.restype = wintypes.BOOL
    d.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    d.DwmGetWindowAttribute.restype = ctypes.c_long
    _win_api = (u, d, enum_proc, MONITORINFOEXW, wintypes)
    return _win_api


def _physical_rect_to_logical(rect) -> Tuple[float, float, float, float]:
    """把 Win32 物理像素矩形换算成 Qt 逻辑坐标（适配 125%/150% 等缩放和多显示器）。"""
    u, _d, _p, MONITORINFOEXW, _w = _get_win_api()
    hmon = u.MonitorFromRect(ctypes.byref(rect), 2)
    mi = MONITORINFOEXW()
    mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
    if hmon and u.GetMonitorInfoW(hmon, ctypes.byref(mi)):
        # Qt 的屏幕名可能是显示器型号而不是 \\.\DISPLAY1；Qt6 会保留每块屏幕左上角的原生坐标，
        # 所以按设备名或左上角位置匹配对应的 QScreen
        screens = QGuiApplication.screens()
        matched = [qs for qs in screens if qs.name() == mi.szDevice] or [
            qs for qs in screens
            if qs.geometry().x() == mi.rcMonitor.left and qs.geometry().y() == mi.rcMonitor.top
        ]
        if matched:
            qs = matched[0]
            dpr = max(0.5, qs.devicePixelRatio())
            ox, oy = qs.geometry().x(), qs.geometry().y()
            mx, my = mi.rcMonitor.left, mi.rcMonitor.top
            return (
                ox + (rect.left - mx) / dpr,
                oy + (rect.top - my) / dpr,
                ox + (rect.right - mx) / dpr,
                oy + (rect.bottom - my) / dpr,
            )
    dpr = max(0.5, QGuiApplication.primaryScreen().devicePixelRatio())
    return rect.left / dpr, rect.top / dpr, rect.right / dpr, rect.bottom / dpr


def window_logical_rect(hwnd: int) -> Optional[Tuple[float, float, float, float]]:
    """窗口当前看得见的外框（不含 Win10/11 的隐形缩放边框），窗口已关闭/最小化/隐藏时返回 None。"""
    if IS_LINUX:
        if not hwnd:
            return None
        try:
            for h, rect in _linux.enum_perchable_windows():
                if h == hwnd:
                    return rect
            return None
        except Exception:
            return None
    if sys.platform != "win32" or not hwnd:
        return None
    try:
        u, d, _p, _m, wt = _get_win_api()
        if not u.IsWindow(hwnd) or not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd):
            return None
        cloaked = ctypes.c_int(0)
        if d.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0 and cloaked.value:
            return None  # 被系统“隐身”的窗口（其他虚拟桌面、后台 UWP 等）
        rect = wt.RECT()
        if d.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)) != 0:
            if not u.GetWindowRect(hwnd, ctypes.byref(rect)):
                return None
        return _physical_rect_to_logical(rect)
    except Exception:
        return None


def enum_perchable_windows() -> List[Tuple[int, Tuple[float, float, float, float]]]:
    """按从上到下的叠放顺序，列出可以让桌宠坐上去的普通程序窗口 [(hwnd, 逻辑矩形)]。"""
    if IS_LINUX:
        try:
            return _linux.enum_perchable_windows()
        except Exception:
            return []
    if sys.platform != "win32":
        return []
    try:
        u, _d, enum_proc, _m, wt = _get_win_api()
        handles: List[int] = []

        def _cb(hwnd, _lparam):
            handles.append(hwnd)
            return True

        cb = enum_proc(_cb)
        u.EnumWindows(cb, 0)
        my_pid = os.getpid()
        out = []
        cls_buf = ctypes.create_unicode_buffer(256)
        for hwnd in handles:
            if not hwnd or not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd):
                continue
            pid = wt.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == my_pid:
                continue
            ex = u.GetWindowLongW(hwnd, -20)
            if (ex & 0x80) and not (ex & 0x40000):   # 工具窗口（悬浮条、输入法等）不算
                continue
            if u.GetWindowTextLengthW(hwnd) <= 0:
                continue
            u.GetClassNameW(hwnd, cls_buf, 256)
            if cls_buf.value in _SHELL_WINDOW_CLASSES:
                continue
            rect = window_logical_rect(hwnd)
            if rect is None:
                continue
            l, t, r, b = rect
            if r - l < 160 or b - t < 80:
                continue
            out.append((int(hwnd), rect))
        return out
    except Exception:
        log.warning("枚举窗口失败:\n%s", traceback.format_exc())
        return []


# =============================================================================
# 音效合成、实时音量调节与持续互动音轨引擎
# =============================================================================

SOUND_ENABLED: bool = True
SOUND_VOLUME: float = 0.75  # 0.0 ~ 1.0 实时滑动音量
_SOUND_CACHE: Dict[str, Tuple[int, np.ndarray]] = {}
_PLAY_SLOT: int = 0
_TEMP_PLAY_DIR: str = tempfile.gettempdir()


def _write_wav_mono16(path: str, samples: np.ndarray, sr: int = 22050) -> None:
    clipped = np.clip(samples, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _encode_wav_bytes(samples: np.ndarray, sr: int, volume: float) -> bytes:
    scaled = np.clip(samples * float(volume), -1.0, 1.0)
    pcm = (scaled * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def _synth_tone_note(
    freq: float,
    dur: float,
    sr: int = 22050,
    amp: float = 0.28,
    decay: float = 6.0,
    overtone: float = 0.25,
) -> np.ndarray:
    t = np.linspace(0.0, dur, max(1, int(sr * dur)), endpoint=False)
    env = np.minimum(1.0, t / 0.008) * np.exp(-decay * t)
    sig = np.sin(2.0 * np.pi * freq * t) + overtone * np.sin(2.0 * np.pi * freq * 2.0 * t)
    return sig * env * amp


def _mix_at(dst: np.ndarray, src: np.ndarray, start_sec: float, sr: int = 22050) -> None:
    i0 = max(0, int(round(start_sec * sr)))
    if i0 >= len(dst):
        return
    n = min(len(src), len(dst) - i0)
    dst[i0 : i0 + n] += src[:n]


def ensure_default_sounds() -> None:
    """若 sounds/ 目录缺少默认音效，自动合成一套可爱、清晰、持续覆盖整场互动的 wav 音效库。"""
    os.makedirs(SOUNDS_DIR, exist_ok=True)
    sr = 22050

    def _missing(name: str) -> Optional[str]:
        p = os.path.join(SOUNDS_DIR, name)
        return None if os.path.isfile(p) else p

    # 1) squish.wav / poke_1..3.wav：每次点击/落地清脆可爱的 Q 弹双音噗叽叮咚声（0.38s 清晰不吞音）
    p = _missing("squish.wav")
    if p:
        dur = 0.34
        n = int(sr * dur)
        t = np.linspace(0.0, dur, n, endpoint=False)
        freq = 320.0 + 380.0 * np.sin(np.pi * np.minimum(1.0, t / 0.16))
        phase = 2.0 * np.pi * np.cumsum(freq) / sr
        env = np.minimum(1.0, t / 0.01) * np.exp(-9.5 * t)
        sig = (np.sin(phase) + 0.32 * np.sin(2.0 * phase)) * env * 0.62
        _mix_at(sig, _synth_tone_note(987.8, 0.24, sr, amp=0.28, decay=9.0, overtone=0.22), 0.06, sr)
        _write_wav_mono16(p, sig, sr)

    for idx, (f0, f1, n1, n2) in enumerate(
        (
            (330.0, 700.0, 1046.5, 1318.5),  # C6 -> E6
            (370.0, 780.0, 1174.7, 1568.0),  # D6 -> G6
            (410.0, 860.0, 1318.5, 1760.0),  # E6 -> A6
        ),
        start=1,
    ):
        p = _missing(f"poke_{idx}.wav")
        if p:
            dur = 0.40
            n = int(sr * dur)
            t = np.linspace(0.0, dur, n, endpoint=False)
            freq = f0 + (f1 - f0) * np.sin(np.pi * np.minimum(1.0, t / 0.15))
            phase = 2.0 * np.pi * np.cumsum(freq) / sr
            sig = (np.sin(phase) + 0.28 * np.sin(2.0 * phase)) * np.minimum(1.0, t / 0.01) * np.exp(-10.0 * t) * 0.56
            _mix_at(sig, _synth_tone_note(n1, 0.26, sr, amp=0.34, decay=8.5, overtone=0.25), 0.05, sr)
            _mix_at(sig, _synth_tone_note(n2, 0.26, sr, amp=0.32, decay=8.0, overtone=0.25), 0.13, sr)
            _write_wav_mono16(p, sig, sr)

    # 2) bell.wav：清脆圣诞铃铛叮铃和弦
    p = _missing("bell.wav")
    if p:
        dur = 0.56
        n = int(sr * dur)
        sig = np.zeros(n, dtype=np.float64)
        for start_s, freq in ((0.0, 1318.5), (0.065, 1661.2), (0.13, 1975.5)):
            i0 = int(start_s * sr)
            rem = (n - i0) / sr
            t = np.linspace(0.0, rem, n - i0, endpoint=False)
            env = np.minimum(1.0, t / 0.004) * np.exp(-7.5 * t)
            note = (
                np.sin(2.0 * np.pi * freq * t)
                + 0.35 * np.sin(2.0 * np.pi * freq * 2.02 * t) * np.exp(-10.0 * t)
                + 0.15 * np.sin(2.0 * np.pi * freq * 3.01 * t) * np.exp(-14.0 * t)
            ) * env * 0.32
            sig[i0:] += note
        _write_wav_mono16(p, sig, sr)

    # 3) crunch.wav & chew.wav：立体节奏感“咔哧咔哧”连续咀嚼声
    p = _missing("crunch.wav")
    if p:
        rng = np.random.default_rng(42)
        dur = 0.18
        n = int(sr * dur)
        t = np.linspace(0.0, dur, n, endpoint=False)
        noise = rng.standard_normal(n)
        crisp = np.convolve(np.diff(noise, prepend=0.0), np.array([0.2, 0.6, 0.2]), mode="same")
        burst1 = np.exp(-((t - 0.030) / 0.014) ** 2)
        burst2 = 0.85 * np.exp(-((t - 0.095) / 0.018) ** 2)
        pop = 0.32 * np.sin(2.0 * np.pi * 540.0 * t) * np.exp(-38.0 * t)
        sig = np.clip(crisp * (burst1 + burst2) * 0.45 + pop, -0.95, 0.95)
        _write_wav_mono16(p, sig, sr)

    p = _missing("chew.wav")
    if p:
        # 持续 2.1 秒的连续“咔哧-咔哧-嚼嚼”节奏音轨，覆盖整个进食过程！
        rng = np.random.default_rng(99)
        dur = 2.15
        n = int(sr * dur)
        sig = np.zeros(n, dtype=np.float64)
        for st, amp_m in (
            (0.02, 1.0), (0.20, 0.72), (0.38, 0.85),
            (0.76, 1.0), (0.94, 0.72), (1.12, 0.85),
            (1.52, 1.0), (1.70, 0.75), (1.88, 0.88),
        ):
            cn = int(sr * 0.14)
            ct = np.linspace(0.0, 0.14, cn, endpoint=False)
            nz = rng.standard_normal(cn)
            crisp = np.convolve(np.diff(nz, prepend=0.0), np.array([0.2, 0.6, 0.2]), mode="same")
            env = np.exp(-((ct - 0.032) / 0.016) ** 2) + 0.65 * np.exp(-((ct - 0.082) / 0.015) ** 2)
            pop = 0.22 * np.sin(2.0 * np.pi * (460.0 + 90.0 * amp_m) * ct) * np.exp(-36.0 * ct)
            _mix_at(sig, (crisp * env * 0.42 + pop) * amp_m, st, sr)
        _write_wav_mono16(p, sig, sr)

    # 4) sip_loop.wav：覆盖整个喝热可可/奶茶过程的连续温柔“咕嘟咕嘟”吸溜声
    p = _missing("sip_loop.wav")
    if p:
        dur = 2.45
        n = int(sr * dur)
        sig = np.zeros(n, dtype=np.float64)
        for st in (0.12, 0.55, 0.96, 1.38, 1.78, 2.12):
            sn = int(sr * 0.24)
            st_arr = np.linspace(0.0, 0.24, sn, endpoint=False)
            freq = 310.0 + 440.0 * (st_arr / 0.24) ** 1.25
            phase = 2.0 * np.pi * np.cumsum(freq) / sr
            env = (np.sin(np.pi * (st_arr / 0.24)) ** 0.8) * np.exp(-3.5 * st_arr)
            _mix_at(sig, np.sin(phase) * env * 0.44, st, sr)
        _write_wav_mono16(p, sig, sr)

    # 5) dance_loop.wav：3.4 秒欢快圣诞八音盒转圈圈舞曲（持续到跳舞结束！）
    p = _missing("dance_loop.wav")
    if p:
        dur = 3.45
        n = int(sr * dur)
        sig = np.zeros(n, dtype=np.float64)
        # 轻快圣诞风八音盒旋律（C5~C6 跳跃圆舞曲）
        melody = [
            (0.00, 659.3), (0.20, 659.3), (0.40, 659.3),
            (0.70, 659.3), (0.90, 659.3), (1.10, 659.3),
            (1.40, 659.3), (1.60, 784.0), (1.80, 523.3), (2.00, 587.3), (2.20, 659.3),
            (2.55, 698.5), (2.75, 698.5), (2.95, 784.0), (3.15, 1046.5),
        ]
        for st, fr in melody:
            _mix_at(sig, _synth_tone_note(fr, 0.34, sr, amp=0.30, decay=7.0, overtone=0.28), st, sr)
        # 配套轻柔三拍低音律动
        for st, fr in ((0.0, 261.6), (0.7, 293.7), (1.4, 329.6), (2.2, 261.6), (2.8, 392.0)):
            _mix_at(sig, _synth_tone_note(fr, 0.45, sr, amp=0.16, decay=5.0, overtone=0.08), st, sr)
        _write_wav_mono16(p, sig, sr)

    # 6) yarn_loop.wav：覆盖 4 次左右大跳扑毛线球的持续弹性追逐伴奏！
    p = _missing("yarn_loop.wav")
    if p:
        dur = 3.10
        n = int(sr * dur)
        sig = np.zeros(n, dtype=np.float64)
        # 每次起跳（0.0, 0.72, 1.44, 2.16）配弹性“咻-啵”+ 轻快木琴跳音
        hop_notes = [523.3, 659.3, 784.0, 880.0, 1046.5]
        for idx in range(4):
            st = idx * 0.72
            # 弹性起跳音
            bn = int(sr * 0.22)
            bt = np.linspace(0.0, 0.22, bn, endpoint=False)
            bf = 280.0 + 460.0 * (bt / 0.22)
            bp = 2.0 * np.pi * np.cumsum(bf) / sr
            _mix_at(sig, np.sin(bp) * np.minimum(1.0, bt / 0.01) * np.exp(-11.0 * bt) * 0.36, st, sr)
            # 空中轻快双跳音
            _mix_at(sig, _synth_tone_note(hop_notes[idx], 0.24, sr, amp=0.25, decay=9.0), st + 0.18, sr)
            _mix_at(sig, _synth_tone_note(hop_notes[idx + 1], 0.24, sr, amp=0.25, decay=9.0), st + 0.36, sr)
            # 落地噗叽回弹
            ln = int(sr * 0.14)
            lt = np.linspace(0.0, 0.14, ln, endpoint=False)
            lf = 420.0 - 180.0 * (lt / 0.14)
            lp = 2.0 * np.pi * np.cumsum(lf) / sr
            _mix_at(sig, np.sin(lp) * np.exp(-18.0 * lt) * 0.32, st + 0.60, sr)
        _write_wav_mono16(p, sig, sr)

    # 7) hideseek_loop.wav：躲猫猫全程音效（俏皮踮脚潜行 -> 魔法闪现咻 -> 惊喜亮相叮咚！）
    p = _missing("hideseek_loop.wav")
    if p:
        dur = 2.15
        n = int(sr * dur)
        sig = np.zeros(n, dtype=np.float64)
        # 踮脚小音符
        for st, fr in ((0.05, 523.3), (0.22, 587.3), (0.39, 659.3), (0.56, 784.0)):
            _mix_at(sig, _synth_tone_note(fr, 0.16, sr, amp=0.26, decay=16.0, overtone=0.15), st, sr)
        # 缩小闪现魔法滑音
        wn = int(sr * 0.32)
        wt = np.linspace(0.0, 0.32, wn, endpoint=False)
        wf = 980.0 * np.exp(-3.2 * wt)
        wp = 2.0 * np.pi * np.cumsum(wf) / sr
        _mix_at(sig, np.sin(wp) * np.sin(np.pi * wt / 0.32) * 0.34, 0.68, sr)
        # 神秘期待小鼓点
        for st, fr in ((1.08, 440.0), (1.24, 523.3)):
            _mix_at(sig, _synth_tone_note(fr, 0.16, sr, amp=0.22, decay=15.0), st, sr)
        # 砰地亮相欢呼和弦！
        for st, fr in ((1.40, 1046.5), (1.49, 1318.5), (1.58, 1568.0), (1.68, 2093.0)):
            _mix_at(sig, _synth_tone_note(fr, 0.42, sr, amp=0.28, decay=7.5, overtone=0.25), st, sr)
        _write_wav_mono16(p, sig, sr)

    # 8) fireworks_loop.wav：完整 3.2 秒三连发圣诞烟花声景（升空哨音 + 三次绚丽绽放闪烁！）
    p = _missing("fireworks_loop.wav")
    if p:
        rng = np.random.default_rng(7)
        dur = 3.25
        n = int(sr * dur)
        sig = np.zeros(n, dtype=np.float64)
        for st in (0.12, 1.02, 1.92):
            # 升空轻哨音
            rn = int(sr * 0.14)
            rt = np.linspace(0.0, 0.14, rn, endpoint=False)
            rf = 520.0 + 950.0 * (rt / 0.14)
            rp = 2.0 * np.pi * np.cumsum(rf) / sr
            _mix_at(sig, np.sin(rp) * np.sin(np.pi * rt / 0.14) * 0.18, max(0.0, st - 0.12), sr)
            # 绽放低音砰声 + 漫天星火
            bn = int(sr * 0.78)
            bt = np.linspace(0.0, 0.78, bn, endpoint=False)
            bf = 170.0 * np.exp(-8.5 * bt) + 55.0
            bp = 2.0 * np.pi * np.cumsum(bf) / sr
            boom = np.sin(bp) * np.minimum(1.0, bt / 0.008) * np.exp(-10.0 * bt) * 0.42
            sparkle = rng.standard_normal(bn) * np.exp(-5.2 * np.maximum(0.0, bt - 0.02)) * (bt > 0.02) * 0.18
            _mix_at(sig, boom + sparkle, st, sr)
            for off, fr in ((0.06, 1760.0), (0.14, 2093.0), (0.24, 2349.0), (0.34, 2637.0), (0.46, 3136.0)):
                _mix_at(sig, _synth_tone_note(fr, 0.30, sr, amp=0.14, decay=11.0, overtone=0.12), st + off, sr)
        _write_wav_mono16(p, sig, sr)

    # 9) bubbles_loop.wav：完整 3.4 秒梦幻吹泡泡音轨（连绵彩虹泡泡啵啵声 + 竖琴闪光！）
    p = _missing("bubbles_loop.wav")
    if p:
        rng = np.random.default_rng(21)
        dur = 3.45
        n = int(sr * dur)
        sig = np.zeros(n, dtype=np.float64)
        # 轻柔梦幻竖琴分解和弦打底
        arp = [523.3, 659.3, 784.0, 987.8, 1046.5, 987.8, 784.0, 659.3] * 2
        for idx, fr in enumerate(arp):
            _mix_at(sig, _synth_tone_note(fr, 0.40, sr, amp=0.16, decay=6.5, overtone=0.15), idx * 0.21, sr)
        # 持续不断的清脆肥皂泡啵啵声
        for st in np.linspace(0.10, 3.15, 16):
            bn = int(sr * 0.11)
            bt = np.linspace(0.0, 0.11, bn, endpoint=False)
            f_base = float(rng.uniform(380.0, 620.0))
            bf = f_base * np.exp(7.8 * bt)
            bp = 2.0 * np.pi * np.cumsum(bf) / sr
            _mix_at(sig, np.sin(bp) * np.minimum(1.0, bt / 0.005) * np.exp(-24.0 * bt) * 0.34, float(st), sr)
        _write_wav_mono16(p, sig, sr)

    # 10) lullaby_loop.wav：完整 5.0 秒温柔圣诞小星星摇篮曲（陪伴整个闭眼小憩过程！）
    p = _missing("lullaby_loop.wav")
    if p:
        dur = 5.05
        n = int(sr * dur)
        sig = np.zeros(n, dtype=np.float64)
        # 温柔缓慢八音盒小星星旋律
        lullaby = [
            (0.00, 523.3), (0.38, 523.3), (0.76, 784.0), (1.14, 784.0),
            (1.52, 880.0), (1.90, 880.0), (2.28, 784.0),
            (2.85, 698.5), (3.23, 698.5), (3.61, 659.3), (3.99, 659.3),
            (4.37, 587.3), (4.72, 523.3),
        ]
        for st, fr in lullaby:
            _mix_at(sig, _synth_tone_note(fr, 0.55, sr, amp=0.24, decay=4.8, overtone=0.10), st, sr)
        _write_wav_mono16(p, sig, sr)

    # 11) happy.wav：欢快上升三连音叮咚（升级/醒来/吃完/抓球收尾）
    p = _missing("happy.wav")
    if p:
        dur = 0.52
        n = int(sr * dur)
        sig = np.zeros(n, dtype=np.float64)
        for st, fr in ((0.0, 1046.5), (0.09, 1318.5), (0.18, 1568.0), (0.28, 2093.0)):
            _mix_at(sig, _synth_tone_note(fr, 0.36, sr, amp=0.28, decay=8.0, overtone=0.22), st, sr)
        _write_wav_mono16(p, sig, sr)


def _load_sound_pcm(filename: str) -> Optional[Tuple[int, np.ndarray]]:
    """加载并缓存单声道 float32 波形数据（优先读取程序同级自定义 wav，其次内嵌 sounds/ 目录）。"""
    if filename in _SOUND_CACHE:
        return _SOUND_CACHE[filename]
    path = None
    for cand in (
        os.path.join(APP_DIR, filename),
        os.path.join(APP_DIR, "sounds", filename),
        os.path.join(SOUNDS_DIR, filename),
    ):
        if os.path.isfile(cand):
            path = cand
            break
    if path is None:
        return None
    try:
        with wave.open(path, "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            raw = wf.readframes(wf.getnframes())
        if sw == 2:
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32767.0
        elif sw == 1:
            arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        else:
            return None
        if ch > 1:
            arr = arr.reshape(-1, ch).mean(axis=1)
        _SOUND_CACHE[filename] = (sr, arr)
        return sr, arr
    except Exception:
        return None


class _SilentAudioSource(QIODevice):
    """输出纯数字静音零字节，防止蓝牙音箱（如 JBL Flip 5）休眠吞掉短点击音效。"""

    def readData(self, maxlen: int) -> bytes:
        return b"\x00" * max(0, maxlen)

    def writeData(self, data) -> int:
        return 0

    def isSequential(self) -> bool:
        return True


class QtSoundManager:
    """基于 PyQt6 QtMultimedia (WASAPI) 的低延迟预加载音效引擎 + 蓝牙防吞音保活。"""

    def __init__(self) -> None:
        self._effects: Dict[str, "QSoundEffect"] = {}
        self._current_fx: Optional["QSoundEffect"] = None
        self._keepalive_src: Optional[_SilentAudioSource] = None
        self._keepalive_sink: Optional["QAudioSink"] = None
        self._volume: float = 0.75
        self._enabled: bool = True

    def _resolve_path(self, filename: str) -> Optional[str]:
        for candidate in (
            os.path.join(APP_DIR, filename),
            os.path.join(APP_DIR, "sounds", filename),
            os.path.join(SOUNDS_DIR, filename),
            os.path.join(ASSET_DIR, filename),
        ):
            if os.path.isfile(candidate):
                return candidate
        return None

    def _ensure_keepalive(self) -> None:
        if not HAS_QT_MULTIMEDIA or not self._enabled or self._volume <= 0.005:
            self.stop_keepalive()
            return
        if self._keepalive_sink is not None:
            return
        try:
            dev = QMediaDevices.defaultAudioOutput()
            if dev.isNull():
                return
            fmt = QAudioFormat()
            fmt.setSampleRate(16000)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            if not dev.isFormatSupported(fmt):
                fmt = dev.preferredFormat()
            src = _SilentAudioSource()
            src.open(QIODevice.OpenModeFlag.ReadOnly)
            sink = QAudioSink(dev, fmt)
            sink.setVolume(0.0)
            sink.start(src)
            self._keepalive_src = src
            self._keepalive_sink = sink
        except Exception:
            pass

    def stop_keepalive(self) -> None:
        try:
            if self._keepalive_sink is not None:
                self._keepalive_sink.stop()
                self._keepalive_sink = None
            if self._keepalive_src is not None:
                self._keepalive_src.close()
                self._keepalive_src = None
        except Exception:
            pass

    def preload_all(self) -> None:
        if not HAS_QT_MULTIMEDIA:
            return
        self._ensure_keepalive()
        dev = QMediaDevices.defaultAudioOutput()
        if dev.isNull():
            return
        if os.path.isdir(SOUNDS_DIR):
            for fn in os.listdir(SOUNDS_DIR):
                if fn.lower().endswith(".wav"):
                    self._get_effect(fn, dev)

    def _get_effect(self, filename: str, dev=None) -> Optional["QSoundEffect"]:
        if not HAS_QT_MULTIMEDIA:
            return None
        if filename in self._effects:
            return self._effects[filename]
        path = self._resolve_path(filename)
        if path is None:
            return None
        try:
            fx = QSoundEffect()
            if dev is None:
                dev = QMediaDevices.defaultAudioOutput()
            if not dev.isNull():
                fx.setAudioDevice(dev)
            fx.setSource(QUrl.fromLocalFile(path))
            fx.setVolume(self._volume)
            self._effects[filename] = fx
            return fx
        except Exception:
            return None

    def set_volume(self, volume: float, enabled: bool) -> None:
        self._volume = float(np.clip(volume, 0.0, 1.0))
        self._enabled = bool(enabled)
        for fx in self._effects.values():
            fx.setVolume(self._volume)
        if not self._enabled or self._volume <= 0.005:
            self.stop()
            self.stop_keepalive()
        else:
            self._ensure_keepalive()

    def play(self, filename: str, loop: bool = False) -> bool:
        if not HAS_QT_MULTIMEDIA or not self._enabled or self._volume <= 0.005:
            return False
        self._ensure_keepalive()
        fx = self._get_effect(filename)
        if fx is None:
            return False
        try:
            if self._current_fx is not None and self._current_fx is not fx and self._current_fx.isPlaying():
                self._current_fx.stop()
            fx.setLoopCount(QSoundEffect.Loop.Infinite.value if loop else 1)
            fx.setVolume(self._volume)
            if fx.isPlaying():
                fx.stop()
            fx.play()
            self._current_fx = fx
            return True
        except Exception:
            return False

    def stop(self) -> None:
        if self._current_fx is not None:
            try:
                self._current_fx.stop()
            except Exception:
                pass
            self._current_fx = None


_SOUND_MGR: Optional[QtSoundManager] = None


def init_sound_manager(volume: float, enabled: bool) -> None:
    global _SOUND_MGR, SOUND_VOLUME, SOUND_ENABLED
    SOUND_VOLUME = float(np.clip(volume, 0.0, 1.0))
    SOUND_ENABLED = bool(enabled)
    if HAS_QT_MULTIMEDIA:
        if _SOUND_MGR is None:
            _SOUND_MGR = QtSoundManager()
        _SOUND_MGR.set_volume(SOUND_VOLUME, SOUND_ENABLED)
        _SOUND_MGR.preload_all()


def set_sound_volume(volume: float, enabled: bool) -> None:
    global SOUND_VOLUME, SOUND_ENABLED
    SOUND_VOLUME = float(np.clip(volume, 0.0, 1.0))
    SOUND_ENABLED = bool(enabled)
    if _SOUND_MGR is not None:
        _SOUND_MGR.set_volume(SOUND_VOLUME, SOUND_ENABLED)
    elif not SOUND_ENABLED or SOUND_VOLUME <= 0.005:
        stop_sound()


def shutdown_sound_manager() -> None:
    stop_sound()
    if _SOUND_MGR is not None:
        _SOUND_MGR.stop_keepalive()


def stop_sound() -> None:
    """立即停止当前正在播放的异步/持续音效。"""
    if _SOUND_MGR is not None:
        _SOUND_MGR.stop()
    if winsound is not None:
        try:
            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass


_LAST_OWN_SOUND_TS: float = 0.0


def play_sound_if_exists(filename: str, loop: bool = False) -> None:
    """优先使用低延迟 QtMultimedia (WASAPI + 蓝牙保活) 播放音效，异常时回退 winsound。"""
    global _PLAY_SLOT, _LAST_OWN_SOUND_TS
    if not SOUND_ENABLED or SOUND_VOLUME <= 0.005:
        return
    _LAST_OWN_SOUND_TS = time.time()   # 听歌律动要忽略她自己的音效
    if _SOUND_MGR is not None and _SOUND_MGR.play(filename, loop=loop):
        return
    if winsound is None:
        return
    loaded = _load_sound_pcm(filename)
    if loaded is None:
        return
    sr, samples = loaded
    try:
        winsound.PlaySound(None, winsound.SND_PURGE)
        _PLAY_SLOT = 1 - _PLAY_SLOT
        out_path = os.path.join(_TEMP_PLAY_DIR, f"kotone_sfx_slot_{_PLAY_SLOT}.wav")
        gain = min(1.35, SOUND_VOLUME * 1.35)
        _write_wav_mono16(out_path, samples * gain, sr)
        flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
        if loop:
            flags |= winsound.SND_LOOP
        winsound.PlaySound(out_path, flags)
    except Exception:
        pass


# =============================================================================
# 图片加载、自动去底与脚底基准线对齐
# =============================================================================

@dataclass
class ProcessedSprite:
    """预处理后的单张角色立绘与锚点元数据。"""
    pixmap: QPixmap          # 已去底并紧裁切的高清透明图
    rgba: np.ndarray         # 裁切后的 RGBA 像素数组（供肢体分层绑定使用）
    width: int               # 裁切后宽度 (px)
    height: int              # 裁切后高度 (px)
    rel_height: float        # 裁切后高度占原始画布高度的比例（用于脱帽/坐姿保持等比）
    anchor_x_ratio: float    # 脚底（底部中心）在裁切图中的横向比例 (0~1)


@dataclass
class RiggedWalkSprite:
    """侧面走路立绘的分层绑定：身体（已补全袖下红衣与腰带）+ 近侧摆臂 + 远侧摆臂。"""
    body_pixmap: QPixmap
    arm_pixmap: QPixmap
    far_arm_pixmap: QPixmap
    pivot_x: float           # 肩部旋转枢轴在裁切图坐标系中的 X (px)
    pivot_y: float           # 肩部旋转枢轴在裁切图坐标系中的 Y (px)
    far_pivot_x: float       # 远侧手臂肩部 X (px)
    far_pivot_y: float       # 远侧手臂肩部 Y (px)


@dataclass
class RiggedLiftedSprite:
    """拎起悬空立绘的双脚分层绑定：身体/双手/发丝/裙边（前景）+ 独立乱蹬的双脚（后景）。"""
    body_pixmap: QPixmap
    left_leg_pixmap: QPixmap
    left_leg_pivot: Tuple[float, float]
    right_leg_pixmap: QPixmap
    right_leg_pivot: Tuple[float, float]


def _scanline_flood_fill_border(bg_candidate: np.ndarray) -> np.ndarray:
    """
    从图像四条边缘发起的高速扫描线泛洪填充（4 连通）。
    仅标记与图像外边界连通的背景像素，完全保护角色内部的眼睛高光、黑眼珠和腰带。
    """
    h, w = bg_candidate.shape
    visited = np.zeros((h, w), dtype=np.bool_)

    # 收集四条边界上的种子点
    stack: List[Tuple[int, int]] = []
    for x in range(w):
        if bg_candidate[0, x]:
            stack.append((0, x))
        if bg_candidate[h - 1, x]:
            stack.append((h - 1, x))
    for y in range(1, h - 1):
        if bg_candidate[y, 0]:
            stack.append((y, 0))
        if bg_candidate[y, w - 1]:
            stack.append((y, w - 1))

    # 使用内存视图与行段扫描极大减少循环次数
    cand_list = bg_candidate
    while stack:
        y, x = stack.pop()
        if visited[y, x] or not cand_list[y, x]:
            continue

        # 向左扩展本行连续背景段
        x_left = x
        while x_left > 0 and cand_list[y, x_left - 1] and not visited[y, x_left - 1]:
            x_left -= 1

        # 向右扩展本行连续背景段
        x_right = x
        while x_right + 1 < w and cand_list[y, x_right + 1] and not visited[y, x_right + 1]:
            x_right += 1

        visited[y, x_left : x_right + 1] = True

        # 检查上下相邻行的新段起点
        for ny in (y - 1, y + 1):
            if 0 <= ny < h:
                in_span = False
                row_cand = cand_list[ny]
                row_vis = visited[ny]
                for nx in range(x_left, x_right + 1):
                    if row_cand[nx] and not row_vis[nx]:
                        if not in_span:
                            stack.append((ny, nx))
                            in_span = True
                    else:
                        in_span = False

    return visited


def _remove_solid_background(rgba: np.ndarray) -> np.ndarray:
    """
    检测四角像素：
    - 若本身已有透明背景（四角 Alpha 较低），直接保留原透明通道；
    - 若四角不透明且接近纯黑 (RGB < 25) 或接近纯白 (RGB > 235)，
      使用外围泛洪填充将外部背景转为完全透明，并对 1~2px 边缘做柔和去边防杂色。
    """
    h, w, _ = rgba.shape
    patch = max(1, min(4, h // 100, w // 100))
    corners = [
        rgba[0:patch, 0:patch],
        rgba[0:patch, w - patch : w],
        rgba[h - patch : h, 0:patch],
        rgba[h - patch : h, w - patch : w],
    ]

    # 若任意两角已经显著透明，视为已完成抠图的 PNG
    transparent_corners = sum(1 for c in corners if float(c[:, :, 3].mean()) < 128.0)
    if transparent_corners >= 2:
        return rgba

    # 检测四角是否接近纯黑或纯白
    corner_means = [c[:, :, :3].mean(axis=(0, 1)) for c in corners]
    is_black_bg = all(np.all(m < 25.0) for m in corner_means)
    is_white_bg = all(np.all(m > 235.0) for m in corner_means)

    if not (is_black_bg or is_white_bg):
        return rgba

    out = rgba.copy()
    r = out[:, :, 0].astype(np.int16)
    g = out[:, :, 1].astype(np.int16)
    b = out[:, :, 2].astype(np.int16)
    max_c = np.maximum(np.maximum(r, g), b)
    min_c = np.minimum(np.minimum(r, g), b)

    if is_black_bg:
        # 真实纯黑背景像素极暗 (max_c < 10)，而娃娃黑腰带与黑眼珠纹理较亮且被衣物包裹；
        # 先用严格阈值 + 极小核做防渗漏泛洪，再向外 2px 吸收 JPEG 边缘暗像素，既保腰带又清干净发梢缝隙
        strict_bg = max_c < 10
        soft_bg = max_c < 40
        cand_img = Image.fromarray((strict_bg.astype(np.uint8)) * 255, mode="L")
        core_arr = np.array(cand_img.filter(ImageFilter.MinFilter(3)), dtype=np.uint8) > 127
        core_arr[0, :] |= strict_bg[0, :]
        core_arr[h - 1, :] |= strict_bg[h - 1, :]
        core_arr[:, 0] |= strict_bg[:, 0]
        core_arr[:, w - 1] |= strict_bg[:, w - 1]

        exterior_core = _scanline_flood_fill_border(core_arr)
        core_img = Image.fromarray((exterior_core.astype(np.uint8)) * 255, mode="L")
        dilated_ext = np.array(core_img.filter(ImageFilter.MaxFilter(5)), dtype=np.uint8) > 127
        exterior_bg = dilated_ext & soft_bg
    else:
        # 对纯白底要求高亮度且低饱和度，避免误吞雪白绒毛边缘
        bg_candidate = (r > 235) & (g > 235) & (b > 235) & ((max_c - min_c) < 18)
        exterior_bg = _scanline_flood_fill_border(bg_candidate)

    out[exterior_bg, 3] = 0

    # 对紧邻外部背景的 2px 过渡边做柔化与去黑/白边光晕处理
    ext_img = Image.fromarray((exterior_bg.astype(np.uint8)) * 255, mode="L")
    near_bg_1 = (np.array(ext_img.filter(ImageFilter.MaxFilter(3)), dtype=np.uint8) > 127) & (~exterior_bg)
    near_bg_2 = (np.array(ext_img.filter(ImageFilter.MaxFilter(5)), dtype=np.uint8) > 127) & (~exterior_bg) & (~near_bg_1)

    if is_black_bg:
        # 清理黑底抗锯齿残留暗边（仅作用于外部轮廓 1~2px）
        dark_edge_1 = near_bg_1 & (max_c < 115)
        if np.any(dark_edge_1):
            lum = max_c[dark_edge_1].astype(np.float32)
            t = np.clip((lum - 36.0) / 79.0, 0.0, 1.0)
            out[dark_edge_1, 3] = (t * 255.0).astype(np.uint8)
            boost = np.where(t > 0.15, 1.0 / np.maximum(t, 0.50), 1.0)
            for ch in range(3):
                vals = out[dark_edge_1, ch].astype(np.float32) * boost
                out[dark_edge_1, ch] = np.clip(vals, 0, 255).astype(np.uint8)

        dark_edge_2 = near_bg_2 & (max_c < 75)
        if np.any(dark_edge_2):
            lum = max_c[dark_edge_2].astype(np.float32)
            t = np.clip((lum - 25.0) / 50.0, 0.25, 1.0)
            out[dark_edge_2, 3] = np.minimum(out[dark_edge_2, 3], (t * 255.0).astype(np.uint8))
    else:
        light_edge = near_bg_1 & (min_c > 215) & ((max_c - min_c) < 22)
        if np.any(light_edge):
            lum = min_c[light_edge].astype(np.float32)
            t = np.clip((242.0 - lum) / 27.0, 0.0, 1.0)
            out[light_edge, 3] = (t * 255.0).astype(np.uint8)

    return out


def _numpy_rgba_to_qpixmap(rgba: np.ndarray) -> QPixmap:
    """将连续 RGBA uint8 数组安全转换为独立内存的 QPixmap。"""
    contiguous = np.ascontiguousarray(rgba, dtype=np.uint8)
    h, w, _ = contiguous.shape
    qimg = QImage(
        contiguous.data,
        w,
        h,
        w * 4,
        QImage.Format.Format_RGBA8888,
    ).copy()
    return QPixmap.fromImage(qimg)


def _extract_pompom_from_happy_hat(happy_path: str) -> Optional[Image.Image]:
    """
    从 06_happy_hat.png 中无损提取真实的白色毛绒圣诞帽球，
    并通过中心对称补全被红帽尖遮挡的小角，得到完整的 360° 真实毛绒白球贴片。
    """
    if not os.path.isfile(happy_path):
        return None
    with Image.open(happy_path) as im:
        rgba = np.array(im.convert("RGBA"), dtype=np.uint8)
    h, w, _ = rgba.shape
    # 06_happy_hat.png (1024x1024) 中毛绒白球中心在 (338, 76)，半径约 42px
    cx, cy = int(round(w * 0.330)), int(round(h * 0.074))
    r = max(16, int(round(w * 0.043)))
    x0, y0 = max(0, cx - r), max(0, cy - r)
    x1, y1 = min(w, cx + r), min(h, cy + r)
    patch = rgba[y0:y1, x0:x1].copy()
    ph, pw, _ = patch.shape
    if ph < 10 or pw < 10:
        return None

    # 排除红帽像素（高 R-G 差值）与透明区域，只保留毛绒白球本身
    pr = patch[:, :, 0].astype(np.int16)
    pg = patch[:, :, 1].astype(np.int16)
    pb = patch[:, :, 2].astype(np.int16)
    pa = patch[:, :, 3]
    is_red_hat = (pr - pg) > 18
    yy, xx = np.mgrid[0:ph, 0:pw]
    dist = np.sqrt(((xx - pw * 0.5) / (pw * 0.5)) ** 2 + ((yy - ph * 0.5) / (ph * 0.5)) ** 2)
    valid_white = (pa > 150) & (~is_red_hat) & (dist <= 0.96)

    clean = np.zeros_like(patch)
    clean[valid_white] = patch[valid_white]

    # 先水平/垂直/180° 三向对称从完整白毛区域补齐被红帽遮住的小缺口，得到 100% 饱满圆球
    for cand in (clean[::-1, ::-1], clean[:, ::-1], clean[::-1, :]):
        missing = (clean[:, :, 3] < 150) & (cand[:, :, 3] > 150) & (dist <= 0.93)
        clean[missing] = cand[missing]

    # 对毛球最外圈做极柔和的抗锯齿边缘羽化
    edge_fade = np.clip((0.96 - dist) / 0.14, 0.0, 1.0)
    clean[:, :, 3] = np.clip(clean[:, :, 3].astype(np.float32) * edge_fade, 0, 255).astype(np.uint8)
    return Image.fromarray(clean, mode="RGBA")


# 缺失圣诞帽球的 4 张原图补球配置：(cx_ratio, cy_ratio, scale, flip_x, on_top)
# 位置基于 1024x1024 原始画布精确标定；05_sitting 与 06_happy_hat 本身已有完整白球无需修补
HAT_POMPOM_RESTORE: Dict[str, Tuple[float, float, float, bool, bool]] = {
    "01_front.png": (0.318, 0.064, 1.06, False, False),
    "02_side.png": (0.506, 0.062, 1.18, False, False),
    "03_back.png": (0.670, 0.064, 1.06, True, False),
    "08_lifted_hat.png": (0.514, 0.052, 1.04, False, True),
}


def _find_eye_frame(arr: np.ndarray, cx: float, cy: float, rad: int) -> Tuple[float, float, float, float]:
    """在粗略标定的眼睛中心附近，用深色绣线的外框算出真正的 (中心x, 中心y, 宽, 高)。"""
    h, w = arr.shape[:2]
    r, g, b, a = [arr[:, :, i].astype(np.int32) for i in range(4)]
    dark = (a > 200) & (r < 90) & (g < 80) & (b < 80)
    x0, x1 = max(0, int(cx - rad)), min(w, int(cx + rad))
    y0, y1 = max(0, int(cy - rad)), min(h, int(cy + rad))
    ys, xs = np.nonzero(dark[y0:y1, x0:x1])
    if len(xs) < 30:
        return float(cx), float(cy), rad * 1.4, rad * 1.4
    return (x0 + (xs.min() + xs.max()) / 2.0, y0 + (ys.min() + ys.max()) / 2.0,
            float(xs.max() - xs.min()), float(ys.max() - ys.min()))


def _guarded_dark(arr: np.ndarray) -> np.ndarray:
    """被皮肤包围的深色绣线像素（眼睛），排除黑色衣服/斗篷。"""
    r, g, b, a = [arr[:, :, i].astype(np.int32) for i in range(4)]
    dark = (a > 200) & (r < 85) & (g < 75) & (b < 70)
    skin = ((a > 200) & (r > 195) & (g > 150) & (b > 120) & (r - b > 25) & (r - b < 100)
            & (r >= g) & (g >= b - 5))
    return dark & (_box_mean(skin, max(9, int(arr.shape[1] * 0.09))) > 0.28)


def auto_eye_points(img: Image.Image) -> Optional[Tuple[Tuple[int, int], Tuple[int, int]]]:
    """
    自动找一张正脸立绘的两只眼睛中心（按 1024 画布换算），用于自定义衣服的拎起表情移植。
    先按“中间那条没有深色像素的缝”把左右眼分开（头歪着也能分），找不到可信结果就返回 None。
    """
    small = img.convert("RGBA")
    scale = 512.0 / max(small.width, small.height)
    if scale < 1.0:
        small = small.resize((max(1, int(small.width * scale)), max(1, int(small.height * scale))),
                             Image.Resampling.BILINEAR)
    else:
        scale = 1.0
    arr = np.array(small)
    h, w = arr.shape[:2]
    dark = _guarded_dark(arr)
    dark[: int(h * 0.10)] = False
    dark[int(h * 0.90):] = False
    # 稍微加粗一圈，把同一只眼睛的眼眶、瞳孔、睫毛连成一块
    dark = np.array(Image.fromarray((dark * 255).astype(np.uint8), "L").filter(ImageFilter.MaxFilter(3))) > 0
    blobs = _connected_blobs(dark, min_size=max(20, (h * w) // 4000))
    if len(blobs) < 2:
        return None
    best = None
    for i in range(len(blobs)):
        for j in range(i + 1, len(blobs)):
            a, b = sorted((blobs[i], blobs[j]), key=lambda t: t[0])
            (ax, ay, aw, ah, an), (bx, by, bw, bh, bn) = a, b
            d = math.hypot(bx - ax, by - ay)
            if not (w * 0.08 < d < w * 0.5) or abs(by - ay) > d * 0.45:
                continue
            size_ratio = max(an, bn) / max(1, min(an, bn))
            shape_ratio = max(aw, bw) / max(1, min(aw, bw)) + max(ah, bh) / max(1, min(ah, bh))
            if size_ratio > 2.5 or shape_ratio > 4.0 or bx - ax < (aw + bw) * 0.4:
                continue
            # 两只眼睛：差不多大、差不多高、而且是图里最大的一对深色块
            score = (an + bn) / (1.0 + 0.6 * (size_ratio - 1.0) + 0.4 * (shape_ratio - 2.0) + 2.0 * abs(by - ay) / d)
            if best is None or score > best[0]:
                best = (score, a, b)
    if best is None:
        return None
    _, (lx, ly, *_r1), (rx, ry, *_r2) = best
    k = 1024.0 / (img.width * scale)      # transplant_eyes 按“宽度/1024”换算坐标
    return (int(lx * k), int(ly * k)), (int(rx * k), int(ry * k))


def _connected_blobs(mask: np.ndarray, min_size: int = 20) -> List[Tuple[float, float, int, int, int]]:
    """4 连通区域（不依赖 scipy）。返回每块的 (中心x, 中心y, 宽, 高, 像素数)。"""
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    out: List[Tuple[float, float, int, int, int]] = []
    ys, xs = np.nonzero(mask)
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if seen[y0, x0]:
            continue
        stack = [(y0, x0)]
        seen[y0, x0] = True
        pts_y: List[int] = []
        pts_x: List[int] = []
        while stack:
            y, x = stack.pop()
            pts_y.append(y)
            pts_x.append(x)
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        if len(pts_y) >= min_size:
            x_lo, x_hi, y_lo, y_hi = min(pts_x), max(pts_x), min(pts_y), max(pts_y)
            out.append(((x_lo + x_hi) / 2.0, (y_lo + y_hi) / 2.0, x_hi - x_lo + 1, y_hi - y_lo + 1, len(pts_y)))
    return out


def face_on_right(rgba: np.ndarray) -> Optional[bool]:
    """侧身图：脸（眼睛）在图的右半边吗？认不出来返回 None。"""
    dark = _guarded_dark(rgba)
    h = rgba.shape[0]
    dark[: int(h * 0.15)] = False
    dark[int(h * 0.8):] = False
    xs = np.nonzero(dark)[1]
    if len(xs) < 20:
        return None
    return bool(xs.mean() / rgba.shape[1] > 0.5)


def flip_sprite(sp: "ProcessedSprite") -> "ProcessedSprite":
    rgba = np.ascontiguousarray(sp.rgba[:, ::-1])
    return ProcessedSprite(pixmap=_numpy_rgba_to_qpixmap(rgba), rgba=rgba, width=sp.width, height=sp.height,
                           rel_height=sp.rel_height, anchor_x_ratio=1.0 - sp.anchor_x_ratio)


def transplant_eyes(dst: Image.Image, src: Image.Image,
                    src_eyes: Tuple[Tuple[int, int], Tuple[int, int]],
                    dst_eyes: Tuple[Tuple[int, int], Tuple[int, int]]) -> Image.Image:
    """
    把 src 立绘的一双眼睛移植到 dst 立绘上（坐标按 1024 画布标定）：
    两眼中心对齐求出平移 + 缩放 + 旋转，眼睛周围柔和羽化融合、肤色自动校正，
    同时保护头发、嘴巴不被覆盖，并把 dst 原来的眼睛绣线完整盖住，不留残影。
    """
    sa = np.array(src.convert("RGBA"))
    da = np.array(dst.convert("RGBA"))
    h, w = da.shape[:2]
    ss, ds = src.width / 1024.0, dst.width / 1024.0
    rad_s, rad_d = int(70 * ss), int(70 * ds)
    sl, sr = [_find_eye_frame(sa, x * ss, y * ss, rad_s) for x, y in src_eyes]
    dl, dr = [_find_eye_frame(da, x * ds, y * ds, rad_d) for x, y in dst_eyes]
    Ls, Rs = np.array(sl[:2]), np.array(sr[:2])
    Ld, Rd = np.array(dl[:2]), np.array(dr[:2])
    vs, vd = Rs - Ls, Rd - Ld
    d_eyes = float(np.linalg.norm(vd))
    if d_eyes < 10 or np.linalg.norm(vs) < 10:
        return dst
    scale = float(np.linalg.norm(vs)) / d_eyes
    theta = math.atan2(vs[1], vs[0]) - math.atan2(vd[1], vd[0])
    ca, sn = math.cos(theta) * scale, math.sin(theta) * scale
    # 输出像素 p 对应 src 坐标：Ls + M (p - Ld)，M = [[ca, -sn], [sn, ca]]
    coeffs = (ca, -sn, Ls[0] - ca * Ld[0] + sn * Ld[1],
              sn, ca, Ls[1] - sn * Ld[0] - ca * Ld[1])
    warped = src.convert("RGBA").transform(dst.size, Image.Transform.AFFINE, coeffs,
                                           resample=Image.Resampling.BICUBIC)

    # 只在脸部附近这一块里计算（整张图做滤波太慢）
    pad = d_eyes * 0.9
    rx0, rx1 = max(0, int(min(Ld[0], Rd[0]) - pad)), min(w, int(max(Ld[0], Rd[0]) + pad))
    ry0, ry1 = max(0, int(min(Ld[1], Rd[1]) - pad)), min(h, int(max(Ld[1], Rd[1]) + pad))
    full = da
    da = da[ry0:ry1, rx0:rx1]
    wa = np.array(warped)[ry0:ry1, rx0:rx1].astype(np.float32)
    h, w = da.shape[:2]
    Ld = Ld - np.array([rx0, ry0])
    Rd = Rd - np.array([rx0, ry0])
    dl = (dl[0] - rx0, dl[1] - ry0, dl[2], dl[3])
    dr = (dr[0] - rx0, dr[1] - ry0, dr[2], dr[3])

    yy, xx = np.mgrid[0:h, 0:w]
    mask = np.zeros((h, w), np.float32)
    for ex, ey, ew, eh in (dl, dr):
        rx = max(ew * 0.5, d_eyes * 0.27) * 1.25
        ry = max(eh * 0.5, d_eyes * 0.27) * 1.22
        dd = np.sqrt(((xx - ex) / rx) ** 2 + ((yy - ey) / ry) ** 2)
        mask = np.maximum(mask, np.clip((1.0 - dd) / 0.22, 0.0, 1.0))

    # 原来眼睛的深色绣线外扩一圈也全部盖住（只在眼睛附近找，碰不到嘴巴）
    r_, g_, b_, a_ = [da[:, :, i].astype(np.int32) for i in range(4)]
    dark = (a_ > 150) & (r_ < 110) & (g_ < 100) & (b_ < 100)
    win = np.zeros((h, w), dtype=bool)
    reach = int(d_eyes * 0.42)
    for ex, ey, ew, eh in (dl, dr):
        win[max(0, int(ey) - reach):max(0, int(ey + eh * 0.62 + 6)),
            max(0, int(ex) - reach):max(0, int(ex) + reach)] = True
    cover = Image.fromarray(((dark & win) * 255).astype(np.uint8), "L")
    cover = cover.filter(ImageFilter.MaxFilter(max(3, int(17 * ds) | 1))).filter(ImageFilter.GaussianBlur(5 * ds))
    mask = np.maximum(mask, np.clip(np.array(cover).astype(np.float32) / 255.0 * 1.6, 0.0, 1.0))

    # 嘴巴保护：两眼之间、眼睛连线下方一段距离以下保持原样；再按颜色识别嘴巴绣线外扩保护
    t = np.clip((xx - Ld[0]) / max(1.0, Rd[0] - Ld[0]), 0.0, 1.0)
    line_y = Ld[1] + (Rd[1] - Ld[1]) * t
    between = np.clip(np.minimum(xx - (Ld[0] + 0.15 * d_eyes), (Rd[0] - 0.15 * d_eyes) - xx) / 10.0, 0.0, 1.0)
    mask *= 1.0 - np.clip(((yy - line_y) - d_eyes * 0.36) / 10.0, 0.0, 1.0) * between
    mouth = (((r_ - g_) > 45) & ((r_ - b_) > 55) & (g_ < 130) & (a_ > 150)
             & (yy > line_y + d_eyes * 0.12)
             & (xx > Ld[0] + d_eyes * 0.28) & (xx < Rd[0] - d_eyes * 0.28))
    mm = Image.fromarray((mouth * 255).astype(np.uint8), "L")
    mm = mm.filter(ImageFilter.MaxFilter(max(3, int(13 * ds) | 1))).filter(ImageFilter.GaussianBlur(3 * ds))
    mask *= 1.0 - np.clip(np.array(mm).astype(np.float32) / 255.0 * 2.0, 0.0, 1.0)

    # 金色刘海（两边任何一边是头发）和透明区域都保持原样
    mask[_is_yellow_hair_mask(da)] = 0.0
    mask[_is_yellow_hair_mask(np.clip(wa, 0, 255).astype(np.uint8))] = 0.0
    mask[(wa[:, :, 3] < 200) | (da[:, :, 3] < 200)] = 0.0

    # 肤色校正：比较眼睛外圈两边的皮肤平均色
    ring = (mask > 0.05) & (mask < 0.7)

    def _skin(arr: np.ndarray) -> np.ndarray:
        return (arr[:, :, 0] > 190) & (arr[:, :, 1] > 150) & (arr[:, :, 2] > 120) & (arr[:, :, 0] - arr[:, :, 2] > 20)

    sel = ring & _skin(da.astype(np.float32)) & _skin(wa)
    if sel.sum() > 200:
        wa[:, :, :3] += da[sel][:, :3].astype(np.float32).mean(0) - wa[sel][:, :3].mean(0)

    out = da.astype(np.float32)
    m3 = mask[:, :, None]
    out[:, :, :3] = out[:, :, :3] * (1.0 - m3) + wa[:, :, :3] * m3
    result = full.copy()
    result[ry0:ry1, rx0:rx1] = np.clip(out, 0, 255).astype(np.uint8)
    return Image.fromarray(result, "RGBA")


def load_and_preprocess_sprite(
    filepath: str,
    pompom_patch: Optional[Image.Image] = None,
    flip_x: bool = False,
    swap_eyes: object = None,
) -> Optional[ProcessedSprite]:
    """
    加载单张图片，执行自动去底、补全缺失帽球、紧裁切与脚底中心锚点计算。
    swap_eyes：拎起图要换成圣诞装瞪圆眼时传两眼中心（1024 画布坐标），或 "auto" 自动找眼睛。
    """
    if not os.path.isfile(filepath):
        return None

    filename = os.path.basename(filepath)
    with Image.open(filepath) as pil_img:
        pil_rgba = pil_img.convert("RGBA")
        orig_w, orig_h = pil_rgba.size

        # 新衣服被拎起来时，换成圣诞装那双“瞪圆眼睛”（保持现在的表情）
        if swap_eyes is not None:
            src_path = resolve_asset_path(LIFTED_FACE_SOURCE)
            if os.path.isfile(src_path):
                try:
                    dst_eyes = auto_eye_points(pil_rgba) if swap_eyes == "auto" else swap_eyes
                    if dst_eyes is None:
                        log.info("没找到 %s 的眼睛，拎起表情保持原样", filename)
                    else:
                        with Image.open(src_path) as src_img:
                            pil_rgba = transplant_eyes(pil_rgba, src_img.convert("RGBA"),
                                                       LIFTED_FACE_SOURCE_EYES, dst_eyes)
                except Exception as exc:
                    log.warning("移植表情失败 %s: %s", filename, exc)
        if flip_x:
            pil_rgba = pil_rgba.transpose(Image.Transpose.FLIP_LEFT_RIGHT)

        # 若该戴帽立绘在原始抠图中丢失了白色毛绒帽球，则在内存中无损补回真实毛绒白球
        if pompom_patch is not None and filename in HAT_POMPOM_RESTORE:
            cx_r, cy_r, sc, flip_x, on_top = HAT_POMPOM_RESTORE[filename]
            ball = pompom_patch
            if flip_x:
                ball = ball.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            bw = max(8, int(round(ball.width * sc * (orig_w / 1024.0))))
            bh = max(8, int(round(ball.height * sc * (orig_h / 1024.0))))
            ball_resized = ball.resize((bw, bh), Image.Resampling.LANCZOS)

            px = int(round(orig_w * cx_r - bw * 0.5))
            py = int(round(orig_h * cy_r - bh * 0.5))
            ball_layer = Image.new("RGBA", (orig_w, orig_h), (0, 0, 0, 0))
            ball_layer.paste(ball_resized, (px, py))

            if on_top:
                pil_rgba = Image.alpha_composite(pil_rgba, ball_layer)
            else:
                pil_rgba = Image.alpha_composite(ball_layer, pil_rgba)

        # 对超大素材（如 2048x2048）先等比缩放至合适的高清分辨率，兼顾画质与启动速度
        max_dim = max(orig_w, orig_h)
        if max_dim > MAX_PREPROCESS_DIM:
            ratio = MAX_PREPROCESS_DIM / float(max_dim)
            new_size = (max(1, int(round(orig_w * ratio))), max(1, int(round(orig_h * ratio))))
            pil_rgba = pil_rgba.resize(new_size, Image.Resampling.LANCZOS)

        work_w, work_h = pil_rgba.size
        rgba = np.array(pil_rgba, dtype=np.uint8)

    # 1. 自动去底
    rgba = _remove_solid_background(rgba)

    # 2. 查找非透明有效区域并紧裁切
    alpha = rgba[:, :, 3]
    ys, xs = np.nonzero(alpha > 15)
    if len(xs) == 0 or len(ys) == 0:
        return None

    min_x, max_x = int(xs.min()), int(xs.max())
    min_y, max_y = int(ys.min()), int(ys.max())
    cropped = rgba[min_y : max_y + 1, min_x : max_x + 1]
    crop_h, crop_w, _ = cropped.shape

    # 3. 计算脚底（最底部 10% 有效像素）的横向中心，作为底部锚点 X
    foot_start_y = max(0, int(crop_h * 0.90))
    foot_alpha = cropped[foot_start_y:, :, 3]
    _, foot_xs = np.nonzero(foot_alpha > 20)
    if len(foot_xs) > 0:
        anchor_x = float(foot_xs.mean())
    else:
        anchor_x = crop_w * 0.5

    anchor_x_ratio = float(np.clip(anchor_x / max(1, crop_w), 0.15, 0.85))
    rel_height = crop_h / float(max(1, work_h))

    pixmap = _numpy_rgba_to_qpixmap(cropped)
    return ProcessedSprite(
        pixmap=pixmap,
        rgba=cropped.copy(),
        width=crop_w,
        height=crop_h,
        rel_height=rel_height,
        anchor_x_ratio=anchor_x_ratio,
    )


def _is_yellow_hair_mask(rgba: np.ndarray) -> np.ndarray:
    """精准识别金色头发/辫子像素（R 与 G 接近且显著高于 B，完全不误判偏红的粉嫩皮肤）。"""
    r = rgba[:, :, 0].astype(np.int16)
    g = rgba[:, :, 1].astype(np.int16)
    b = rgba[:, :, 2].astype(np.int16)
    a = rgba[:, :, 3]
    return (
        (a > 15)
        & (r > 130)
        & (g > 115)
        & (b < 170)
        & ((g - b) >= 26)
        & ((r - g) <= 26)
    )


def _is_white_fur_mask(rgba: np.ndarray) -> np.ndarray:
    """识别白色绒毛裙边像素（用于让双腿自然藏在白色裙边之后摆动）。"""
    r = rgba[:, :, 0].astype(np.int16)
    g = rgba[:, :, 1].astype(np.int16)
    b = rgba[:, :, 2].astype(np.int16)
    a = rgba[:, :, 3]
    max_c = np.maximum(np.maximum(r, g), b)
    min_c = np.minimum(np.minimum(r, g), b)
    return (a > 20) & (min_c > 195) & ((max_c - min_c) < 28)


def build_sleeping_sprite(sitting_sprite: ProcessedSprite) -> ProcessedSprite:
    """
    基于乖乖坐好立绘（05_sitting / 10_sitting_no_hat）生成自然闭眼小憩立绘：
    1. 使用双眼周围真实棉花娃娃肤色与柔滑过渡补全睁眼区域；
    2. 在原眼位绘制与玩偶绣线同色系的可爱弯弯闭眼睡颜（︶ ︶）及微红睡晕。
    """
    rgba = sitting_sprite.rgba.copy()
    h, w, _ = rgba.shape
    if h < 120 or w < 120:
        return sitting_sprite

    # 统一按距离底部高度定位，自动兼容戴帽 (515px) 与无帽 (455px)
    u = h / max(0.2, sitting_sprite.rel_height / 0.644)
    yy, xx = np.mgrid[0:h, 0:w]

    # 从两眼之间的鼻梁皮肤取样，获取真实棉花娃娃浅桃肤色均值与极细微绒感
    bridge_x0, bridge_x1 = int(w * 0.475), int(w * 0.525)
    bridge_y0, bridge_y1 = int(h - u * 0.515), int(h - u * 0.440)
    bridge_patch = rgba[bridge_y0:bridge_y1, bridge_x0:bridge_x1]
    valid_skin = bridge_patch[bridge_patch[:, :, 3] > 200][:, :3]
    base_skin = valid_skin.mean(axis=0) if len(valid_skin) > 0 else np.array([239.0, 210.0, 192.0])

    # 左右双眼位置（略宽于眼眶以完全覆盖上睫毛尖，上方有金发遮罩保护）
    eye_centers = [
        (w * 0.415, h - u * 0.488),
        (w * 0.583, h - u * 0.488),
    ]
    rx = w * 0.058
    ry = u * 0.094

    rng = np.random.default_rng(123)
    for ecx, ecy in eye_centers:
        # 逐行计算该眼周外侧安全肤色，做垂直与径向柔和补色，保留真实脸颊明暗渐变
        dist = np.sqrt(((xx - ecx) / max(1.0, rx)) ** 2 + ((yy - ecy) / max(1.0, ry)) ** 2)
        mask = np.clip((1.08 - dist) / 0.24, 0.0, 1.0)
        # 保护上方金色刘海像素不被误覆盖
        hair = _is_yellow_hair_mask(rgba)
        mask[hair] = 0.0

        # 轻微越靠近脸颊下方越带一丝暖粉红晕
        blush_t = np.clip((yy - (ecy + ry * 0.15)) / max(1.0, ry * 1.1), 0.0, 1.0)
        skin_r = base_skin[0] + blush_t * 3.0
        skin_g = base_skin[1] - blush_t * 9.0
        skin_b = base_skin[2] - blush_t * 10.0
        grain = rng.normal(0.0, 2.2, size=(h, w))

        affect = mask > 0.01
        if np.any(affect):
            m = mask[affect]
            for ch, target_arr in enumerate((skin_r + grain, skin_g + grain, skin_b + grain)):
                orig = rgba[affect, ch].astype(np.float32)
                rgba[affect, ch] = np.clip(orig * (1.0 - m) + target_arr[affect] * m, 0, 255).astype(np.uint8)

    pm = _numpy_rgba_to_qpixmap(rgba)

    # 在闭眼肤色上用绣线深棕绘制软萌“︶ ︶”安睡闭眼弧线与小睫毛
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    # 先加一点点柔和睡颜腮红
    for idx, (ecx, ecy) in enumerate(eye_centers):
        blush_x = ecx + (-rx * 0.35 if idx == 0 else rx * 0.35)
        blush_y = ecy + ry * 0.62
        blush = QRadialGradient(blush_x, blush_y, rx * 0.95)
        blush.setColorAt(0.0, QColor(245, 145, 155, 78))
        blush.setColorAt(1.0, QColor(245, 145, 155, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(blush))
        painter.drawEllipse(QPointF(blush_x, blush_y), rx * 0.95, ry * 0.50)

    stroke_w = max(3.5, w * 0.0082)
    lash_pen = QPen(QColor("#2F1E18"), stroke_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(lash_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    for idx, (ecx, ecy) in enumerate(eye_centers):
        arc_w = rx * 0.72
        arc_y = ecy + ry * 0.08
        arc_dip = ry * 0.36
        # 主闭眼弯弧（像安心微笑熟睡的毛绒绣线眼）
        eye_path = QPainterPath()
        eye_path.moveTo(ecx - arc_w, arc_y)
        eye_path.quadTo(ecx, arc_y + arc_dip, ecx + arc_w, arc_y)
        painter.drawPath(eye_path)

        # 外眼角两根俏皮小睫毛
        thin_pen = QPen(QColor("#2F1E18"), stroke_w * 0.72, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(thin_pen)
        sign = -1.0 if idx == 0 else 1.0
        ox = ecx + sign * arc_w * 0.88
        oy = arc_y + arc_dip * 0.14
        painter.drawLine(QPointF(ox, oy), QPointF(ox + sign * rx * 0.24, oy + ry * 0.16))
        painter.drawLine(
            QPointF(ecx + sign * arc_w * 0.55, arc_y + arc_dip * 0.38),
            QPointF(ecx + sign * arc_w * 0.72, arc_y + arc_dip * 0.56),
        )
        painter.setPen(lash_pen)

    painter.end()

    return ProcessedSprite(
        pixmap=pm,
        rgba=rgba,
        width=sitting_sprite.width,
        height=sitting_sprite.height,
        rel_height=sitting_sprite.rel_height,
        anchor_x_ratio=sitting_sprite.anchor_x_ratio,
    )


def _box_mean(mask: np.ndarray, k: int) -> np.ndarray:
    """k×k 方框内 mask 为真的比例（积分图实现，无需 scipy）。"""
    h, w = mask.shape
    c = np.cumsum(np.cumsum(np.pad(mask.astype(np.float32), ((1, 0), (1, 0))), 0), 1)
    r = k // 2
    y0 = np.clip(np.arange(h) - r, 0, h)
    y1 = np.clip(np.arange(h) + r + 1, 0, h)
    x0 = np.clip(np.arange(w) - r, 0, w)
    x1 = np.clip(np.arange(w) + r + 1, 0, w)
    s = c[y1][:, x1] - c[y0][:, x1] - c[y1][:, x0] + c[y0][:, x0]
    area = (y1 - y0)[:, None] * (x1 - x0)[None, :]
    return s / np.maximum(1, area)


def detect_eye_boxes(rgba: np.ndarray, skin_guard: bool = False) -> Optional[List[Tuple[int, int, int, int]]]:
    """
    在正面立绘上自动找到左右两只眼睛（深色绣线眼眶+瞳孔），返回 [(x0, x1, y0, y1), ...]。
    侧面/背面等看不到双眼的立绘返回 None。
    skin_guard=True 时只认“被皮肤包围”的深色像素（避免把黑色斗篷当成眼睛，用于新衣服）。
    """
    h, w, _ = rgba.shape
    r, g, b, a = [rgba[:, :, i].astype(np.int32) for i in range(4)]
    dark = (a > 200) & (r < 85) & (g < 75) & (b < 70)
    yy, xx = np.mgrid[0:h, 0:w]
    if skin_guard:
        skin = ((a > 200) & (r > 195) & (g > 150) & (b > 120) & (r - b > 25) & (r - b < 100)
                & (r >= g) & (g >= b - 5))
        dark = dark & (_box_mean(skin, max(9, int(w * 0.09))) > 0.28)
        band = dark & (yy > h * 0.15) & (yy < h * 0.80)
        halves = ((0.12, 0.48), (0.52, 0.88))
    else:
        band = dark & (yy > h * 0.25) & (yy < h * 0.75)
        halves = ((0.18, 0.46), (0.54, 0.82))
    boxes = []
    for lo, hi in halves:   # 排除中线，避免把嘴巴算进去
        sel = band & (xx > w * lo) & (xx < w * hi)
        ys, xs = np.nonzero(sel)
        if len(xs) < 40:
            return None
        hist = np.bincount(ys, minlength=h).astype(np.float32)
        peak = int(np.argmax(np.convolve(hist, np.ones(15, dtype=np.float32), "same")))
        keep = np.abs(ys - peak) < h * 0.09
        ys, xs = ys[keep], xs[keep]
        if len(xs) < 40:
            return None
        boxes.append((int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())))
    # 两眼应大致同高、同大小，否则视为识别失败
    (l0, l1, t0, t1), (r0, r1, u0, u1) = boxes
    if abs((t0 + t1) - (u0 + u1)) * 0.5 > h * 0.05 or max(l1 - l0, r1 - r0) > w * 0.35:
        return None
    return boxes


def build_closed_eye_sprite(sprite: ProcessedSprite,
                            eyes: Optional[List[Tuple[int, int, int, int]]]) -> Optional[ProcessedSprite]:
    """用自动识别到的眼睛位置，把正面立绘画成眯眼享受 / 眨眼的“︶ ︶”闭眼脸。"""
    if not eyes:
        return None
    rgba = sprite.rgba.copy()
    h, w, _ = rgba.shape
    hair = _is_yellow_hair_mask(rgba)
    (lx0, lx1, ly0, ly1), (rx0, rx1, ry0, ry1) = eyes

    # 从两眼之间的鼻梁取真实肤色
    by0, by1 = int(min(ly0, ry0)), int(max(ly1, ry1))
    bridge = rgba[by0:by1, lx1 + 4:max(lx1 + 5, rx0 - 4)]
    bmask = (bridge[:, :, 3] > 200) & (bridge[:, :, 0] > 180)
    valid = bridge[bmask][:, :3]
    base_skin = valid.mean(axis=0) if len(valid) > 20 else np.array([239.0, 210.0, 192.0])

    yy, xx = np.mgrid[0:h, 0:w]
    rng = np.random.default_rng(321)
    r_i, g_i, b_i, a_i = [rgba[:, :, i].astype(np.int32) for i in range(4)]
    # 眼睛上的东西：比皮肤明显暗的线（眼眶、睫毛、残影灰边）、金色眼珠、白色高光；腮红的粉色不算
    lum = 0.299 * r_i + 0.587 * g_i + 0.114 * b_i
    skin_lum = 0.299 * base_skin[0] + 0.587 * base_skin[1] + 0.114 * base_skin[2]
    blush_px = ((r_i - g_i) > 22) & (r_i > 205) & (b_i > 115)     # 腮红、偏粉的皮肤阴影都不动
    gold = ((r_i - b_i) > 105) & (g_i > 110)
    white = (np.minimum(np.minimum(r_i, g_i), b_i) > 232) & ((r_i - b_i) < 18)
    eye_ink = ((lum < skin_lum - 22) & ~blush_px) | gold | white
    # 嘴巴（两眼之间、眼睛下方偏红的棕色绣线）保持原样
    eyes_bottom = max(e[3] for e in eyes)
    mouth = (((r_i - g_i) > 45) & ((r_i - b_i) > 55) & (g_i < 130)
             & (xx > eyes[0][1]) & (xx < eyes[1][0]) & (yy > eyes_bottom - (eyes[0][3] - eyes[0][2]) * 0.1))
    centers = []
    for x0, x1, y0, y1 in eyes:
        ecx, ecy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        erx, ery = (x1 - x0) * 0.5 * 1.18, (y1 - y0) * 0.5 * 1.12
        centers.append((ecx, ecy, erx, ery, x1 - x0))
        # 补肤色的范围比眼眶再大一圈，盖住外眼角睫毛尖和下眼睑的浅色描边
        frx, fry = erx * 1.16, ery * 1.14
        dist = np.sqrt(((xx - ecx) / max(1.0, frx)) ** 2 + ((yy - ecy) / max(1.0, fry)) ** 2)
        mask = np.clip((1.10 - dist) / 0.22, 0.0, 1.0)
        # 再把眼睛附近所有“不是皮肤”的像素（眼眶、睫毛尖、金色眼珠、高光、抗锯齿的灰边）外扩一圈也盖掉，
        # 眼睛比较大的衣服（日常私服）就不会留下一圈圈残影
        bw, bh = x1 - x0, y1 - y0
        # 识别到的眼眶下沿常常偏短一截（下眼睑、眼珠下缘），范围往下多罩一些
        wcy = ecy + bh * 0.12
        wdist = np.sqrt(((xx - ecx) / max(1.0, bw * 0.80)) ** 2 + ((yy - wcy) / max(1.0, bh * 1.02)) ** 2)
        window = np.clip((1.0 - wdist) / 0.25, 0.0, 1.0)      # 柔和的椭圆范围，不会出现方块边
        # 眼睛正中间那一块只可能是眼珠（不会是刘海），金色的眼珠不当成头发保护
        core = np.sqrt(((xx - ecx) / max(1.0, bw * 0.62)) ** 2 + ((yy - wcy) / max(1.0, bh * 0.80)) ** 2) < 1.0
        stray = (window > 0) & (a_i > 120) & eye_ink & (~hair | core) & ~mouth
        cover = Image.fromarray((stray * 255).astype(np.uint8), "L")
        k = max(3, int(round(bw * 0.07)) | 1)
        cover = cover.filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.GaussianBlur(max(1.0, bw * 0.025)))
        cover_m = np.clip(np.array(cover).astype(np.float32) / 255.0 * 1.8, 0.0, 1.0) * window
        mask = np.maximum(mask, cover_m)
        mask[hair & ~core] = 0.0
        mask[mouth] = 0.0
        blush_t = np.clip((yy - (ecy + ery * 0.15)) / max(1.0, ery * 1.1), 0.0, 1.0)
        grain = rng.normal(0.0, 2.2, size=(h, w))
        affect = mask > 0.01
        if np.any(affect):
            mm = mask[affect]
            targets = (base_skin[0] + blush_t * 3.0 + grain,
                       base_skin[1] - blush_t * 9.0 + grain,
                       base_skin[2] - blush_t * 10.0 + grain)
            for ch, tgt in enumerate(targets):
                orig = rgba[affect, ch].astype(np.float32)
                rgba[affect, ch] = np.clip(orig * (1.0 - mm) + tgt[affect] * mm, 0, 255).astype(np.uint8)

    pm = _numpy_rgba_to_qpixmap(rgba)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    for idx, (ecx, ecy, erx, ery, ew) in enumerate(centers):
        stroke_w = max(3.0, ew * 0.075)
        pen = QPen(QColor("#2F1E18"), stroke_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        arc_w = erx * 0.70
        arc_y = ecy + ery * 0.08
        arc_dip = ery * 0.36
        path = QPainterPath()
        path.moveTo(ecx - arc_w, arc_y)
        path.quadTo(ecx, arc_y + arc_dip, ecx + arc_w, arc_y)
        painter.drawPath(path)
        thin = QPen(QColor("#2F1E18"), stroke_w * 0.72, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(thin)
        sign = -1.0 if idx == 0 else 1.0
        ox, oy = ecx + sign * arc_w * 0.88, arc_y + arc_dip * 0.14
        painter.drawLine(QPointF(ox, oy), QPointF(ox + sign * erx * 0.24, oy + ery * 0.16))
    painter.end()

    return ProcessedSprite(
        pixmap=pm, rgba=rgba, width=sprite.width, height=sprite.height,
        rel_height=sprite.rel_height, anchor_x_ratio=sprite.anchor_x_ratio,
    )


def build_walk_rig(sprite: ProcessedSprite) -> Optional[RiggedWalkSprite]:
    """
    为侧面走路图构建“前后摆手”分层绑定：
    1. 从侧面立绘中柔和提取近侧绒毛袖口与小手；
    2. 对身体层手臂原位按行水平插值补全红衣与黑腰带；
    3. 生成轻微压暗的远侧手臂用于反相摆动，营造立体迈步感。
    """
    rgba = sprite.rgba
    h, w, _ = rgba.shape
    if h < 100 or w < 60:
        return None

    # 统一按“距离脚底高度”定位，自动兼容戴帽 (684px) 与无帽 (611px)
    # 基准参考：02_side.png (rel_height ≈ 0.855) 时整图单位高度 u = h / (rel_height / 0.855)
    u = h / max(0.2, sprite.rel_height / 0.855)
    cx = w * 0.520
    cy = h - u * 0.232
    rx = w * 0.145
    ry = u * 0.068

    yy, xx = np.mgrid[0:h, 0:w]
    dist = np.sqrt(((xx - cx) / max(1.0, rx)) ** 2 + ((yy - cy) / max(1.0, ry)) ** 2)

    # 柔和边缘遮罩（内部 1.0，0.86~1.04 之间平滑过渡）
    arm_mask = np.clip((1.04 - dist) / 0.18, 0.0, 1.0)
    # 避免误吞上方右侧垂落的金发刘海或下方白色裙摆
    hair_mask = _is_yellow_hair_mask(rgba)
    arm_mask[hair_mask] = 0.0

    # 1) 提取近侧手臂图层
    arm_rgba = rgba.copy()
    arm_rgba[:, :, 3] = np.clip(arm_rgba[:, :, 3].astype(np.float32) * arm_mask, 0, 255).astype(np.uint8)

    # 在肩部上方补充一小块柔和红色袖筒连接区，避免大角度摆动时袖口与肩膀脱节
    sleeve_cy = cy - ry * 0.62
    sleeve_rx = rx * 0.68
    sleeve_ry = ry * 0.62
    s_dist = np.sqrt(((xx - cx) / max(1.0, sleeve_rx)) ** 2 + ((yy - sleeve_cy) / max(1.0, sleeve_ry)) ** 2)
    sleeve_mask = np.clip((1.0 - s_dist) / 0.25, 0.0, 1.0)
    sleeve_mask[hair_mask] = 0.0
    sleeve_alpha = np.clip(rgba[:, :, 3].astype(np.float32) * sleeve_mask, 0, 255).astype(np.uint8)
    use_sleeve = sleeve_alpha > arm_rgba[:, :, 3]
    arm_rgba[use_sleeve, :3] = rgba[use_sleeve, :3]
    arm_rgba[use_sleeve, 3] = sleeve_alpha[use_sleeve]

    # 2) 生成远侧手臂（略微压暗以体现前后层次，并略向右前偏移）
    far_arm_rgba = arm_rgba.copy()
    far_arm_rgba[:, :, :3] = np.clip(far_arm_rgba[:, :, :3].astype(np.float32) * 0.84, 0, 255).astype(np.uint8)

    # 3) 对身体层被手臂遮住的椭圆区域做逐行水平纹理插值（自然延续红衣褶皱与黑腰带）
    body_rgba = rgba.copy()
    inpaint_zone = (dist < 1.03) & (~hair_mask)
    ys_inpaint = np.nonzero(inpaint_zone.any(axis=1))[0]
    for y in ys_inpaint:
        xs_row = np.nonzero(inpaint_zone[y])[0]
        if len(xs_row) == 0:
            continue
        x0, x1 = int(xs_row[0]), int(xs_row[-1])
        # 在左右各取 4px 宽的安全样本均值（避开透明区域和金发）
        l_start = max(0, x0 - 6)
        l_end = max(l_start + 1, x0 - 1)
        r_start = min(w - 1, x1 + 2)
        r_end = min(w, x1 + 7)

        left_slice = rgba[y, l_start:l_end]
        right_slice = rgba[y, r_start:r_end]
        left_valid = left_slice[(left_slice[:, 3] > 200)]
        right_valid = right_slice[(right_slice[:, 3] > 200)]

        if len(left_valid) == 0 and len(right_valid) == 0:
            continue
        c_left = left_valid[:, :3].mean(axis=0) if len(left_valid) > 0 else right_valid[:, :3].mean(axis=0)
        c_right = right_valid[:, :3].mean(axis=0) if len(right_valid) > 0 else c_left

        span = max(1, x1 - x0)
        t = (xs_row.astype(np.float32) - x0) / float(span)
        interp_rgb = c_left[None, :] * (1.0 - t[:, None]) + c_right[None, :] * t[:, None]

        # 与原边缘按柔滑权重混合，消除接缝
        blend = np.clip((1.03 - dist[y, xs_row]) / 0.14, 0.0, 1.0)[:, None]
        orig_rgb = body_rgba[y, xs_row, :3].astype(np.float32)
        body_rgba[y, xs_row, :3] = np.clip(orig_rgb * (1.0 - blend) + interp_rgb * blend, 0, 255).astype(np.uint8)

    pivot_x = w * 0.520
    pivot_y = h - u * 0.305
    return RiggedWalkSprite(
        body_pixmap=_numpy_rgba_to_qpixmap(body_rgba),
        arm_pixmap=_numpy_rgba_to_qpixmap(arm_rgba),
        far_arm_pixmap=_numpy_rgba_to_qpixmap(far_arm_rgba),
        pivot_x=pivot_x,
        pivot_y=pivot_y,
        far_pivot_x=pivot_x + w * 0.075,
        far_pivot_y=pivot_y + u * 0.008,
    )


def _generic_skirt_rows(rgba: np.ndarray, u: float) -> Tuple[np.ndarray, Optional[Tuple[int, int, int, int]]]:
    """
    通用版（新衣服）：逐列找到裙摆最下沿（偏紫/偏暗的布料像素），下面露出的就是小脚。
    返回 (每列裙摆下沿 y, (左脚 x0, x1, 右脚 x0, x1))；找不到两只脚时第二项为 None。
    """
    h, w, _ = rgba.shape
    rows = np.full(w, h, dtype=np.int32)      # 没有小脚的列什么都不拆
    y_top = max(0, int(h - u * 0.30))
    feet: List[int] = []
    for x in range(w):
        col = np.nonzero(rgba[:, x, 3] > 20)[0]
        if len(col) == 0 or col[-1] < h - u * 0.10:
            continue
        yb = int(col[-1])
        seg = rgba[y_top:yb + 1, x].astype(np.int16)
        cloth = (seg[:, 3] > 120) & ((seg[:, 2] > seg[:, 1] + 6) | (seg[:, 0] < 150))
        idx = np.nonzero(cloth)[0]
        if len(idx) == 0:
            continue
        y = y_top + int(idx[-1])
        if yb - y < u * 0.04:
            continue
        rows[x] = y
        feet.append(x)
    if len(feet) < 10:
        return rows, None
    xs = np.array(feet)
    gaps = np.diff(xs)
    # 两只脚之间的缝：越靠近中间、越宽越像
    split = int(np.argmin(np.abs(xs[:-1] - xs.mean()) - gaps * 3))
    left, right = (int(xs[0]) - 2, int(xs[split]) + 2), (int(xs[split + 1]) - 1, int(xs[-1]) + 3)
    if left[1] - left[0] < 8 or right[1] - right[0] < 8:
        return rows, None
    return rows, (max(0, left[0]), min(w, left[1]), max(0, right[0]), min(w, right[1]))


def build_lifted_rig(sprite: ProcessedSprite, generic: bool = False) -> Optional[RiggedLiftedSprite]:
    """
    为拎起悬空图构建“仅双脚自由踢动”的无穿模绑定：
    - 身体、双手、发丝与厚实的白色绒毛裙边全部完整保留在前景层；
    - 仅分离裙边下方露出的左右两只小脚，并在脚根顶部用略微收窄的圆弧肤色帽藏进裙边厚白绒毛内部，
      无论向左或向右踢腿都绝不露出肉色矩形边框。
    generic=True：新衣服没有白色绒毛裙边，改用“裙摆布料下沿”定位小脚。
    """
    rgba = sprite.rgba
    h, w, _ = rgba.shape
    if h < 120 or w < 120:
        return None

    u = h / max(0.2, sprite.rel_height / 0.839)
    alpha_ok = rgba[:, :, 3] > 20

    leg_ranges = (int(w * 0.28), int(w * 0.44), int(w * 0.46), int(w * 0.61))
    if generic:
        fur_bot_row, found = _generic_skirt_rows(rgba, u)
        if found is None:
            return None
        leg_ranges = found
    else:
        white_fur = _is_white_fur_mask(rgba)
        skirt_search_top = int(h - u * 0.24)
        skirt_search_bot = int(h - u * 0.06)

        # 逐列精确记录白色裙边最底部 y 坐标
        fur_bot_row = np.full(w, int(h - u * 0.13), dtype=np.int32)
        for x in range(int(w * 0.25), int(w * 0.65)):
            col_fur = np.nonzero(white_fur[skirt_search_top:skirt_search_bot, x])[0]
            if len(col_fur) > 0:
                fur_bot_row[x] = skirt_search_top + int(col_fur[-1])

    def _extract_leg(x_start: int, x_end: int) -> Tuple[QPixmap, Tuple[float, float], np.ndarray]:
        remove_mask = np.zeros((h, w), dtype=np.bool_)
        leg_pixels = np.zeros((h, w), dtype=np.bool_)

        # 提取位于白色裙边下方的小脚真实像素
        for x in range(x_start, x_end):
            y_cut = min(h - 1, int(fur_bot_row[x]) + 1)
            col_leg = alpha_ok[y_cut:h, x]
            if np.any(col_leg):
                remove_mask[y_cut:h, x] = col_leg
                leg_pixels[y_cut:h, x] = col_leg

        part = np.zeros_like(rgba)
        part[leg_pixels] = rgba[leg_pixels]

        ys_l, xs_l = np.nonzero(leg_pixels)
        if len(xs_l) == 0:
            return _numpy_rgba_to_qpixmap(part), ((x_start + x_end) * 0.5, h - u * 0.13), remove_mask

        # 顺着小脚原本的每一列，向上无缝延展腿根肤色（保留左右自然明暗渐变），
        # 并且严格不超过小脚本身宽度，随后绘制时再把腿略微上移进裙底，彻底消除旋转空隙与穿模
        ext_h = max(18, int(round(u * 0.048)))
        min_x_leg, max_x_leg = int(xs_l.min()), int(xs_l.max())
        leg_cx = (min_x_leg + max_x_leg) * 0.5
        leg_hw = max(6.0, (max_x_leg - min_x_leg) * 0.5)

        for x in range(min_x_leg, max_x_leg + 1):
            col_ys = np.nonzero(leg_pixels[:, x])[0]
            if len(col_ys) < 4:
                continue
            y_top = int(col_ys[0])
            # 取该列最上方几像素真实肤色（跳过最顶 2px 裙边白毛抗锯齿），保证过渡自然
            sample_start = min(h - 1, y_top + 2)
            sample_end = min(h, sample_start + 5)
            col_rgb = rgba[sample_start:sample_end, x, :3].mean(axis=0).astype(np.uint8)

            # 顶部边界呈柔和拱形，边缘略低、中间略高，绝不超出裙边上方或两侧
            norm_dx = abs(x - leg_cx) / max(1.0, leg_hw)
            arch_h = int(round(ext_h * max(0.35, math.sqrt(max(0.0, 1.0 - (norm_dx * 0.92) ** 2)))))
            y_fill_top = max(0, y_top - arch_h)
            part[y_fill_top : y_top + 2, x, :3] = col_rgb
            part[y_fill_top : y_top + 2, x, 3] = 255

        # 旋转枢轴放在脚根略深处（裙边内部）
        pivot_y = float(fur_bot_row[int(round(leg_cx))]) - u * 0.015
        return _numpy_rgba_to_qpixmap(part), (leg_cx, pivot_y), remove_mask

    ll_pm, ll_pivot, ll_remove = _extract_leg(leg_ranges[0], leg_ranges[1])
    rl_pm, rl_pivot, rl_remove = _extract_leg(leg_ranges[2], leg_ranges[3])

    # 仅移除前景身体层裙边下露出的两只小脚，并顺带清理黑底图腋下极小封闭黑角
    body_rgba = rgba.copy()
    remove = ll_remove | rl_remove
    if not generic:     # 新衣服有黑色斗篷，不能把黑色当成底色清掉
        yy_b, xx_b = np.mgrid[0:h, 0:w]
        max_rgb = rgba[:, :, :3].max(axis=2)
        remove |= (max_rgb < 14) & ((xx_b < w * 0.28) | (xx_b > w * 0.72)) & (yy_b < h - u * 0.36)
    body_rgba[remove, 3] = 0

    return RiggedLiftedSprite(
        body_pixmap=_numpy_rgba_to_qpixmap(body_rgba),
        left_leg_pixmap=ll_pm,
        left_leg_pivot=ll_pivot,
        right_leg_pixmap=rl_pm,
        right_leg_pivot=rl_pivot,
    )


def create_fallback_sprite(has_hat: bool, action: str) -> ProcessedSprite:
    """当某张图片意外缺失时生成占位棉花娃娃，避免程序崩溃。"""
    size = 256
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    # 身体与头部
    p.setPen(QPen(QColor("#8C5A3C"), 4))
    p.setBrush(QColor("#D92E38"))
    p.drawRoundedRect(74, 152, 108, 76, 26, 26)
    p.setBrush(QColor("#FCE0CE"))
    p.drawEllipse(64, 52, 128, 114)
    if has_hat:
        p.setBrush(QColor("#D92E38"))
        path = QPainterPath()
        path.moveTo(82, 62)
        path.quadTo(118, 8, 158, 56)
        path.closeSubpath()
        p.drawPath(path)
    p.end()

    return ProcessedSprite(
        pixmap=pm,
        rgba=np.zeros((size, size, 4), dtype=np.uint8),
        width=size,
        height=size,
        rel_height=0.85,
        anchor_x_ratio=0.5,
    )


# =============================================================================
# 精致 Q 版小道具绘制（当目录无 prop_*.png 时自动使用）
# =============================================================================

def _draw_gift_surprise(painter: QPainter, surprise_kind: str, pop_t: float, bob_phase: float) -> None:
    """在打开的小礼盒上方绘制蹦出的圣诞小惊喜（迷你圣诞树 / 拐杖糖 / 金色铃铛）。"""
    if pop_t <= 0.01:
        return
    # 弹性弹出曲线（带轻微过冲）
    scale = min(1.12, pop_t * 1.25) if pop_t < 0.75 else 1.0 + 0.12 * math.sin((pop_t - 0.75) * math.pi / 0.25) * 0.35
    bob_y = -24.0 * min(1.0, pop_t * 1.25) + math.sin(bob_phase * 4.5) * 2.5
    sway = math.sin(bob_phase * 3.2) * 7.0

    painter.save()
    painter.translate(0.0, bob_y)
    painter.rotate(sway)
    painter.scale(scale, scale)

    # 背后柔和金色光晕
    glow = QRadialGradient(0.0, 0.0, 22.0)
    glow.setColorAt(0.0, QColor(255, 240, 150, 175))
    glow.setColorAt(0.6, QColor(255, 215, 90, 60))
    glow.setColorAt(1.0, QColor(255, 215, 90, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(glow))
    painter.drawEllipse(QPointF(0.0, 0.0), 22.0, 22.0)

    if surprise_kind == "tree":
        # 迷你圣诞树
        painter.setPen(QPen(QColor("#5D3A1A"), 1.4))
        painter.setBrush(QColor("#8D5524"))
        painter.drawRoundedRect(QRectF(-3.0, 8.0, 6.0, 6.5), 1.5, 1.5)

        painter.setPen(QPen(QColor("#1B5E20"), 1.6))
        painter.setBrush(QColor("#2E9E46"))
        for y_top, half_w, h_tri in ((-14.0, 8.5, 11.0), (-7.0, 11.5, 12.0), (0.0, 14.0, 11.0)):
            tri = QPainterPath()
            tri.moveTo(0.0, y_top)
            tri.lineTo(-half_w, y_top + h_tri)
            tri.lineTo(half_w, y_top + h_tri)
            tri.closeSubpath()
            painter.drawPath(tri)

        # 彩球装饰与树顶星星
        painter.setPen(Qt.PenStyle.NoPen)
        for ox, oy, col in ((-4.0, 2.0, "#FF5252"), (4.5, 5.5, "#FFD740"), (-1.0, -3.5, "#FF80AB"), (5.0, -0.5, "#40C4FF")):
            painter.setBrush(QColor(col))
            painter.drawEllipse(QPointF(ox, oy), 2.1, 2.1)
        painter.setBrush(QColor("#FFD740"))
        painter.drawEllipse(QPointF(0.0, -15.0), 3.2, 3.2)

    elif surprise_kind == "candycane":
        # 圣诞拐杖糖
        cane = QPainterPath()
        cane.moveTo(2.0, 13.0)
        cane.lineTo(2.0, -5.0)
        cane.cubicTo(2.0, -15.0, -10.0, -15.0, -10.0, -5.0)
        painter.setPen(QPen(QColor("#B71C1C"), 8.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(cane)
        painter.setPen(QPen(QColor("#FFFDFB"), 5.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(cane)
        stripe_pen = QPen(QColor("#E53935"), 5.6, Qt.PenStyle.DashLine, Qt.PenCapStyle.FlatCap)
        stripe_pen.setDashPattern([1.2, 1.4])
        painter.setPen(stripe_pen)
        painter.drawPath(cane)
        # 绿色小蝴蝶结
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#43A047"))
        painter.drawEllipse(QPointF(-3.0, 2.0), 4.0, 2.5)
        painter.drawEllipse(QPointF(6.5, 2.0), 4.0, 2.5)
        painter.setBrush(QColor("#FFD54F"))
        painter.drawEllipse(QPointF(1.8, 2.0), 2.2, 2.2)

    else:  # "bell" 金色圣诞铃铛
        bell_grad = QLinearGradient(-11, -12, 11, 12)
        bell_grad.setColorAt(0.0, QColor("#FFF176"))
        bell_grad.setColorAt(0.5, QColor("#FFCA28"))
        bell_grad.setColorAt(1.0, QColor("#E69B00"))
        painter.setPen(QPen(QColor("#9E6400"), 1.8))
        painter.setBrush(bell_grad)
        bell = QPainterPath()
        bell.moveTo(0.0, -13.0)
        bell.cubicTo(10.0, -13.0, 11.0, 4.0, 14.0, 9.0)
        bell.lineTo(-14.0, 9.0)
        bell.cubicTo(-11.0, 4.0, -10.0, -13.0, 0.0, -13.0)
        bell.closeSubpath()
        painter.drawPath(bell)
        painter.drawEllipse(QPointF(0.0, 10.5), 3.4, 3.0)
        # 红色蝴蝶结
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#E53946"))
        painter.drawEllipse(QPointF(-5.0, -12.0), 4.5, 2.8)
        painter.drawEllipse(QPointF(5.0, -12.0), 4.5, 2.8)
        painter.drawEllipse(QPointF(0.0, -12.0), 2.4, 2.4)

    painter.restore()


def draw_prop_icon(
    painter: QPainter,
    prop_type: str,
    size: float,
    bite_stage: int = 0,
    drink_level: float = 1.0,
    open_progress: float = 0.0,
    surprise_kind: str = "tree",
    anim_time: float = 0.0,
    show_shadow: bool = True,
) -> None:
    """用 QPainter 矢量绘制精致且支持动态互动状态（喝热可可 / 咬缺口姜饼人 / 开盖小礼盒）的 Q 版圣诞道具。"""
    painter.save()
    s = size / 64.0
    painter.scale(s, s)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    if prop_type == "cocoa":
        if show_shadow:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(80, 40, 30, 50))
            painter.drawEllipse(QRectF(-20, 18, 40, 10))

        # 袅袅飘动热气（随时间轻轻摆动）
        steam_alpha = int(170 + 50 * max(0.0, drink_level))
        steam_pen = QPen(QColor(255, 250, 245, steam_alpha), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(steam_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for idx, sx in enumerate((-8, 2, 10)):
            wob = math.sin(anim_time * 4.2 + idx * 1.4) * 3.0
            sp = QPainterPath()
            sp.moveTo(sx, -13)
            sp.cubicTo(sx - 4 + wob, -19, sx + 4 - wob, -24, sx - 1 + wob * 0.7, -30)
            painter.drawPath(sp)

        # 杯柄
        painter.setPen(QPen(QColor("#B71C28"), 5.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(QRectF(10, -4, 14, 18), -90 * 16, 180 * 16)
        painter.setPen(QPen(QColor("#E53946"), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(QRectF(10, -4, 14, 18), -90 * 16, 180 * 16)

        # 圣诞红马克杯身
        cup_grad = QLinearGradient(-16, -10, 16, 20)
        cup_grad.setColorAt(0.0, QColor("#F04754"))
        cup_grad.setColorAt(0.65, QColor("#D62839"))
        cup_grad.setColorAt(1.0, QColor("#A61928"))
        painter.setPen(QPen(QColor("#821420"), 2.0))
        painter.setBrush(cup_grad)
        cup_path = QPainterPath()
        cup_path.addRoundedRect(QRectF(-17, -10, 32, 32), 7, 7)
        painter.drawPath(cup_path)

        # 杯身白色雪花小装饰条纹
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 245, 238, 220))
        painter.drawRoundedRect(QRectF(-15.5, 4, 29, 5), 2, 2)
        painter.setBrush(QColor("#F7C948"))
        for dx in (-9, -1, 7):
            painter.drawEllipse(QPointF(dx, 6.5), 1.8, 1.8)

        # 杯口与热可可液面（随喝掉进度逐渐降低、露出更多杯壁）
        painter.setPen(QPen(QColor("#FFF8F2"), 2.4))
        painter.setBrush(QColor("#4B2B1A"))
        painter.drawEllipse(QRectF(-17, -15, 32, 11))
        if drink_level > 0.08:
            cocoa_inset = (1.0 - drink_level) * 3.5
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#6E4028"))
            painter.drawEllipse(QRectF(-15.5 + cocoa_inset, -13.8 + cocoa_inset * 0.4, 29 - cocoa_inset * 2, 8.6 - cocoa_inset * 0.6))

            # 漂浮棉花糖（喝掉后逐步减少）
            painter.setPen(QPen(QColor("#D9C5B8"), 1.2))
            painter.setBrush(QColor("#FFFDFB"))
            if drink_level > 0.25:
                painter.drawRoundedRect(QRectF(-10, -13.2, 6.8, 5.2), 2, 2)
            if drink_level > 0.55:
                painter.drawRoundedRect(QRectF(-1, -12.4, 6.8, 5.2), 2, 2)
            if drink_level > 0.80:
                painter.drawRoundedRect(QRectF(4, -14.2, 6.2, 4.8), 2, 2)

    elif prop_type == "gingerbread":
        if bite_stage >= 3:
            painter.restore()
            return

        if show_shadow:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(90, 50, 20, 48))
            painter.drawEllipse(QRectF(-17, 20, 34, 9))

        # 若已经被咬出缺口，使用布尔差集裁剪出真实可爱的锯齿/圆弧咬痕！
        if bite_stage > 0:
            full_clip = QPainterPath()
            full_clip.addRect(QRectF(-34, -34, 68, 68))
            bites = QPainterPath()
            # 第 1 口：咬掉右上角脑袋和右手
            bites.addEllipse(QPointF(11.0, -16.0), 14.0, 14.0)
            bites.addEllipse(QPointF(17.0, -4.0), 10.5, 10.5)
            if bite_stage >= 2:
                # 第 2 口：再咬掉整个头部和左臂
                bites.addEllipse(QPointF(-4.0, -16.0), 18.0, 16.0)
                bites.addEllipse(QPointF(-15.0, -4.0), 13.0, 12.0)
            painter.setClipPath(full_clip.subtracted(bites))

        # 姜饼人轮廓
        cookie_grad = QLinearGradient(-15, -24, 15, 24)
        cookie_grad.setColorAt(0.0, QColor("#D99452"))
        cookie_grad.setColorAt(1.0, QColor("#A86428"))
        painter.setPen(QPen(QColor("#784216"), 2.2))
        painter.setBrush(cookie_grad)

        painter.drawRoundedRect(QRectF(-12, 8, 9, 16), 4.5, 4.5)
        painter.drawRoundedRect(QRectF(3, 8, 9, 16), 4.5, 4.5)
        painter.drawRoundedRect(QRectF(-22, -4, 44, 9), 4.5, 4.5)
        painter.drawRoundedRect(QRectF(-11, -5, 22, 18), 7, 7)
        painter.drawEllipse(QRectF(-13, -25, 26, 24))

        # 糖霜波浪手腕脚腕
        painter.setPen(QPen(QColor("#FFFDF8"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(-18, -2), QPointF(-18, 3))
        painter.drawLine(QPointF(18, -2), QPointF(18, 3))
        painter.drawLine(QPointF(-10, 19), QPointF(-5, 19))
        painter.drawLine(QPointF(5, 19), QPointF(10, 19))

        # 眼睛与腮红与笑脸
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#3E2312"))
        painter.drawEllipse(QPointF(-5, -14), 2.1, 2.1)
        painter.drawEllipse(QPointF(5, -14), 2.1, 2.1)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QPointF(-5.6, -14.7), 0.7, 0.7)
        painter.drawEllipse(QPointF(4.4, -14.7), 0.7, 0.7)
        painter.setBrush(QColor(255, 130, 145, 160))
        painter.drawEllipse(QPointF(-8.5, -10.5), 2.5, 1.5)
        painter.drawEllipse(QPointF(8.5, -10.5), 2.5, 1.5)

        painter.setPen(QPen(QColor("#FFFDF8"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        smile = QPainterPath()
        smile.moveTo(-4, -9.5)
        smile.quadTo(0, -6, 4, -9.5)
        painter.drawPath(smile)

        # 圣诞蝴蝶结与糖果纽扣
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#E53946"))
        bow_l = QPainterPath()
        bow_l.moveTo(0, -2)
        bow_l.lineTo(-6, -5)
        bow_l.lineTo(-6, 1)
        bow_l.closeSubpath()
        bow_r = QPainterPath()
        bow_r.moveTo(0, -2)
        bow_r.lineTo(6, -5)
        bow_r.lineTo(6, 1)
        bow_r.closeSubpath()
        painter.drawPath(bow_l)
        painter.drawPath(bow_r)
        painter.drawEllipse(QPointF(0, -2), 1.8, 1.8)

        painter.setBrush(QColor("#43A047"))
        painter.drawEllipse(QPointF(0, 4.5), 2.3, 2.3)
        painter.setBrush(QColor("#E53946"))
        painter.drawEllipse(QPointF(0, 10.0), 2.3, 2.3)

    elif prop_type == "cake":
        # 草莓圣诞奶油蛋糕（支持 3 口真实咬痕！）
        if bite_stage >= 3:
            painter.restore()
            return
        if show_shadow:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(90, 45, 50, 48))
            painter.drawEllipse(QRectF(-21, 17, 42, 9))

        if bite_stage > 0:
            full_clip = QPainterPath()
            full_clip.addRect(QRectF(-34, -34, 68, 68))
            bites = QPainterPath()
            # 第 1 口：吃掉顶部草莓和右半奶油
            bites.addEllipse(QPointF(6.0, -15.0), 15.0, 14.0)
            if bite_stage >= 2:
                # 第 2 口：吃掉大半块蛋糕
                bites.addEllipse(QPointF(-8.0, -5.0), 18.0, 17.0)
            painter.setClipPath(full_clip.subtracted(bites))

        # 蛋糕海绵胚（侧面三角切块）
        sponge = QPainterPath()
        sponge.moveTo(-19, 16)
        sponge.lineTo(19, 16)
        sponge.lineTo(19, -5)
        sponge.lineTo(-19, -2)
        sponge.closeSubpath()
        painter.setPen(QPen(QColor("#B87B43"), 1.8))
        painter.setBrush(QColor("#FFE6A7"))
        painter.drawPath(sponge)

        # 中间草莓奶油夹心层
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFDF9"))
        painter.drawRect(QRectF(-18, 4.5, 36, 4.5))
        painter.setBrush(QColor("#FF6B81"))
        for sx in (-11, 0, 11):
            painter.drawRoundedRect(QRectF(sx - 3.5, 5.0, 7.0, 3.5), 1.5, 1.5)

        # 顶层蓬松白奶油与滴落波浪
        cream = QPainterPath()
        cream.moveTo(-20, -2)
        cream.lineTo(19, -6)
        cream.lineTo(20, 0)
        cream.cubicTo(14, 5, 10, -2, 5, 2)
        cream.cubicTo(0, 6, -5, -1, -10, 3)
        cream.cubicTo(-15, 6, -19, 2, -20, -2)
        cream.closeSubpath()
        painter.setPen(QPen(QColor("#E3C8C8"), 1.5))
        painter.setBrush(QColor("#FFFDFB"))
        painter.drawPath(cream)

        # 顶部两片迷你冬青绿叶
        painter.setPen(QPen(QColor("#2E7D32"), 1.2))
        painter.setBrush(QColor("#4CAF50"))
        painter.drawEllipse(QPointF(-6.5, -10.5), 5.5, 2.8)
        painter.drawEllipse(QPointF(8.0, -11.5), 5.5, 2.8)

        # 晶莹大草莓
        berry_grad = QRadialGradient(-1, -16, 11)
        berry_grad.setColorAt(0.0, QColor("#FF6B78"))
        berry_grad.setColorAt(0.7, QColor("#E52538"))
        berry_grad.setColorAt(1.0, QColor("#A81424"))
        painter.setPen(QPen(QColor("#8C1422"), 1.6))
        painter.setBrush(QBrush(berry_grad))
        berry = QPainterPath()
        berry.moveTo(0.5, -24)
        berry.cubicTo(9.5, -22, 9.5, -10, 0.5, -7)
        berry.cubicTo(-8.5, -10, -8.5, -22, 0.5, -24)
        painter.drawPath(berry)
        # 草莓高光与芝麻籽
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 245, 200, 210))
        for bx, by in ((-2.5, -17), (3.0, -16), (0.0, -12.5)):
            painter.drawEllipse(QPointF(bx, by), 1.0, 1.3)
        painter.setBrush(QColor(255, 255, 255, 185))
        painter.drawEllipse(QPointF(-3.0, -19.5), 2.2, 1.4)

    elif prop_type == "apple":
        # 平安夜亮晶晶冰糖红苹果（支持 3 口脆啃咬痕！）
        if bite_stage >= 3:
            painter.restore()
            return
        if show_shadow:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(90, 35, 35, 48))
            painter.drawEllipse(QRectF(-16, 19, 32, 8))

        # 木签与小蝴蝶结
        painter.setPen(QPen(QColor("#8D5B2A"), 3.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(0, -11), QPointF(2, -25))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#43A047"))
        leaf = QPainterPath()
        leaf.moveTo(1, -18)
        leaf.cubicTo(9, -24, 14, -18, 5, -14)
        leaf.closeSubpath()
        painter.drawPath(leaf)

        if bite_stage > 0:
            full_clip = QPainterPath()
            full_clip.addRect(QRectF(-34, -34, 68, 68))
            bites = QPainterPath()
            bites.addEllipse(QPointF(14.0, -4.0), 11.5, 12.0)
            if bite_stage >= 2:
                bites.addEllipse(QPointF(-13.0, -2.0), 12.0, 12.5)
            painter.setClipPath(full_clip.subtracted(bites))

        # 饱满红苹果机身
        ap_grad = QRadialGradient(-6, -6, 22)
        ap_grad.setColorAt(0.0, QColor("#FF7A80"))
        ap_grad.setColorAt(0.45, QColor("#E82C3C"))
        ap_grad.setColorAt(1.0, QColor("#A61422"))
        painter.setPen(QPen(QColor("#7D111B"), 2.0))
        painter.setBrush(QBrush(ap_grad))
        ap = QPainterPath()
        ap.moveTo(0, -11)
        ap.cubicTo(14, -18, 22, -2, 14, 14)
        ap.cubicTo(8, 21, 2, 18, 0, 16)
        ap.cubicTo(-2, 18, -8, 21, -14, 14)
        ap.cubicTo(-22, -2, -14, -18, 0, -11)
        painter.drawPath(ap)

        # 若被咬出缺口，仅在苹果轮廓内部画一圈清爽浅黄果肉内缘
        if bite_stage > 0:
            painter.save()
            painter.setClipPath(ap, Qt.ClipOperation.IntersectClip)
            painter.setPen(QPen(QColor("#FFF3C4"), 3.8))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(14.0, -4.0), 12.0, 12.5)
            if bite_stage >= 2:
                painter.drawEllipse(QPointF(-13.0, -2.0), 12.5, 13.0)
            painter.restore()

        # 糖衣晶莹高光
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 185))
        painter.drawEllipse(QPointF(-7.5, -4.0), 4.2, 6.8)
        painter.drawEllipse(QPointF(-5.0, 4.5), 1.8, 1.8)

    elif prop_type == "pudding":
        # Q 弹焦糖布丁（自带 duang-duang 弹性摇摆 + 3 口吃完）
        if bite_stage >= 3:
            painter.restore()
            return
        if show_shadow:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(95, 65, 35, 45))
            painter.drawEllipse(QRectF(-22, 16, 44, 10))

        # 白色瓷碟
        painter.setPen(QPen(QColor("#D5C5B8"), 1.6))
        painter.setBrush(QColor("#FFFDF9"))
        painter.drawEllipse(QRectF(-23, 11, 46, 11))

        # 布丁 Q 弹剪切波动
        wobble = math.sin(anim_time * 9.0) * 0.08
        painter.save()
        if bite_stage > 0:
            full_clip = QPainterPath()
            full_clip.addRect(QRectF(-34, -34, 68, 68))
            bites = QPainterPath()
            bites.addEllipse(QPointF(10.0, -10.0), 13.0, 13.0)
            if bite_stage >= 2:
                bites.addEllipse(QPointF(-8.0, -7.0), 15.0, 14.0)
            painter.setClipPath(full_clip.subtracted(bites))

        painter.translate(0.0, 14.0)
        painter.shear(wobble, 0.0)
        painter.translate(0.0, -14.0)

        # 金黄布丁主体
        pud_grad = QLinearGradient(-15, -12, 15, 15)
        pud_grad.setColorAt(0.0, QColor("#FFF099"))
        pud_grad.setColorAt(0.6, QColor("#FFD15C"))
        pud_grad.setColorAt(1.0, QColor("#F2B138"))
        painter.setPen(QPen(QColor("#B87D1E"), 1.8))
        painter.setBrush(pud_grad)
        body = QPainterPath()
        body.moveTo(-18, 15)
        body.cubicTo(-16, -2, -13, -12, -10, -12)
        body.lineTo(10, -12)
        body.cubicTo(13, -12, 16, -2, 18, 15)
        body.closeSubpath()
        painter.drawPath(body)

        # 顶部浓醇焦糖酱滴落
        cara = QPainterPath()
        cara.moveTo(-12.5, -4)
        cara.cubicTo(-12, -12, -9, -13, 0, -13)
        cara.cubicTo(9, -13, 12, -12, 12.5, -4)
        cara.cubicTo(9, 1, 6, -5, 3, -1)
        cara.cubicTo(0, 3, -4, -4, -7, 0)
        cara.cubicTo(-10, 2, -12, -1, -12.5, -4)
        painter.setPen(QPen(QColor("#5C2D12"), 1.4))
        painter.setBrush(QColor("#8C4318"))
        painter.drawPath(cara)

        # 顶上小奶油与红樱桃
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFDFB"))
        painter.drawEllipse(QPointF(0, -14.5), 5.0, 3.2)
        painter.setBrush(QColor("#E53946"))
        painter.drawEllipse(QPointF(0, -18.0), 4.0, 4.0)
        painter.setBrush(QColor(255, 255, 255, 190))
        painter.drawEllipse(QPointF(-1.4, -19.2), 1.3, 1.3)
        painter.restore()

    elif prop_type == "milktea":
        # 珍珠奶茶（液面和底部 Q 弹珍珠会随喝掉进度逐渐减少！）
        if show_shadow:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(95, 65, 45, 45))
            painter.drawEllipse(QRectF(-16, 18, 32, 8))

        # 粗吸管（插在杯子中央偏右）
        painter.setPen(QPen(QColor("#B71C28"), 5.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(3, -12), QPointF(7, -28))
        painter.setPen(QPen(QColor("#FF758F"), 3.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(3, -12), QPointF(7, -28))

        # 透明奶茶杯轮廓
        cup = QPainterPath()
        cup.moveTo(-15, -10)
        cup.lineTo(15, -10)
        cup.lineTo(11.5, 20)
        cup.lineTo(-11.5, 20)
        cup.closeSubpath()

        painter.setPen(QPen(QColor("#B89882"), 1.8))
        painter.setBrush(QColor(255, 252, 248, 210))
        painter.drawPath(cup)

        # 奶茶液面（按 drink_level 高度填充）
        painter.save()
        painter.setClipPath(cup)
        fill_top = 18.0 - 25.0 * max(0.08, drink_level)
        tea_grad = QLinearGradient(0, fill_top, 0, 20)
        tea_grad.setColorAt(0.0, QColor("#F3D1A8"))
        tea_grad.setColorAt(1.0, QColor("#D69E6B"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(tea_grad)
        painter.drawRect(QRectF(-16, fill_top, 32, 22 - fill_top))

        # 顶部芝士奶盖
        if drink_level > 0.25:
            painter.setBrush(QColor("#FFFDF8"))
            painter.drawRect(QRectF(-16, fill_top - 2.0, 32, 5.2))

        # 底部黑糖珍珠（随饮用逐渐变少）
        pearls = [(-7, 16.5), (-2, 17.0), (3, 16.5), (7.5, 16.0), (-5, 12.5), (0.5, 13.0), (5.5, 12.8)]
        keep_n = max(1, int(round(len(pearls) * drink_level)))
        for px_b, py_b in pearls[:keep_n]:
            painter.setBrush(QColor("#3B2314"))
            painter.drawEllipse(QPointF(px_b, py_b), 2.5, 2.5)
            painter.setBrush(QColor(255, 255, 255, 130))
            painter.drawEllipse(QPointF(px_b - 0.8, py_b - 0.8), 0.7, 0.7)
        painter.restore()

        # 圣诞红杯盖与高光
        painter.setPen(QPen(QColor("#9E1B28"), 1.6))
        painter.setBrush(QColor("#E53946"))
        painter.drawRoundedRect(QRectF(-17, -14, 34, 6), 3, 3)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 150))
        painter.drawRoundedRect(QRectF(-11, -5, 3, 19), 1.5, 1.5)

    elif prop_type == "yarn":
        # 圣诞红金毛线球（玩毛线球小玩具）
        if show_shadow:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(80, 30, 35, 48))
            painter.drawEllipse(QRectF(-17, 15, 34, 8))

        # 拖出的一小段俏皮红毛线尾巴
        tail_pen = QPen(QColor("#D92E38"), 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(tail_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        tail = QPainterPath()
        tail.moveTo(12, 10)
        tail.cubicTo(22, 16, 20, 4, 27, 9)
        painter.drawPath(tail)

        # 圆滚滚毛线球主体
        yarn_grad = QRadialGradient(-5, -6, 22)
        yarn_grad.setColorAt(0.0, QColor("#FF7A85"))
        yarn_grad.setColorAt(0.55, QColor("#E23344"))
        yarn_grad.setColorAt(1.0, QColor("#A61928"))
        painter.setPen(QPen(QColor("#7E121E"), 2.0))
        painter.setBrush(QBrush(yarn_grad))
        painter.drawEllipse(QPointF(0, 0), 17.5, 17.5)

        # 交错的毛线纹路
        clip = QPainterPath()
        clip.addEllipse(QPointF(0, 0), 16.5, 16.5)
        painter.setClipPath(clip)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 220, 225, 165), 1.8))
        for dy in (-9, -3, 3, 9):
            arc = QPainterPath()
            arc.moveTo(-18, dy - 4)
            arc.quadTo(0, dy + 6, 18, dy - 3)
            painter.drawPath(arc)
        painter.setPen(QPen(QColor(255, 225, 140, 150), 1.6))
        for dx in (-8, 0, 8):
            arc2 = QPainterPath()
            arc2.moveTo(dx - 5, -18)
            arc2.quadTo(dx + 6, 0, dx - 3, 18)
            painter.drawPath(arc2)

    else:  # "gift" 小礼盒（支持掀开盒盖 + 蹦出圣诞惊喜！）
        if show_shadow:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(80, 30, 35, 50))
            painter.drawEllipse(QRectF(-21, 18, 42, 10))

        # 若礼盒已打开，先画盒内温暖金光与蹦出的圣诞小惊喜
        if open_progress > 0.02:
            inner_glow = QRadialGradient(0.0, -6.0, 24.0)
            inner_glow.setColorAt(0.0, QColor(255, 245, 170, int(220 * min(1.0, open_progress * 1.5))))
            inner_glow.setColorAt(1.0, QColor(255, 215, 80, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(inner_glow))
            painter.drawEllipse(QPointF(0.0, -6.0), 24.0, 20.0)
            _draw_gift_surprise(painter, surprise_kind, open_progress, anim_time)

        # 礼盒主体
        box_grad = QLinearGradient(-18, -6, 18, 22)
        box_grad.setColorAt(0.0, QColor("#F24856"))
        box_grad.setColorAt(1.0, QColor("#C61F31"))
        painter.setPen(QPen(QColor("#8A1422"), 2.0))
        painter.setBrush(box_grad)
        painter.drawRoundedRect(QRectF(-18, -5, 36, 27), 5, 5)

        # 盒身金色丝带
        gold_grad = QLinearGradient(-5, -13, 5, 22)
        gold_grad.setColorAt(0.0, QColor("#FFE57F"))
        gold_grad.setColorAt(0.5, QColor("#F7C137"))
        gold_grad.setColorAt(1.0, QColor("#D99B16"))
        painter.setPen(QPen(QColor("#B57B0D"), 1.3))
        painter.setBrush(gold_grad)
        painter.drawRect(QRectF(-4.2, -5, 8.4, 27))
        painter.drawRect(QRectF(-18, 4.5, 36, 7.0))

        # 盒盖 + 蝴蝶结（打开时向上弹飞并向右掀开淡出）
        lid_t = min(1.0, open_progress)
        lid_alpha = max(0.0, 1.0 - max(0.0, lid_t - 0.35) / 0.65)
        if lid_alpha > 0.02:
            painter.save()
            painter.setOpacity(painter.opacity() * lid_alpha)
            # 抛物线弹飞掀盖
            lid_dx = 22.0 * lid_t
            lid_dy = -34.0 * lid_t + 16.0 * (lid_t ** 2)
            lid_rot = 48.0 * lid_t
            painter.translate(lid_dx, lid_dy)
            painter.rotate(lid_rot)

            lid_grad = QLinearGradient(-20, -14, 20, -3)
            lid_grad.setColorAt(0.0, QColor("#FF6370"))
            lid_grad.setColorAt(1.0, QColor("#DB273A"))
            painter.setPen(QPen(QColor("#8A1422"), 2.0))
            painter.setBrush(lid_grad)
            painter.drawRoundedRect(QRectF(-20.5, -13, 41, 10), 4, 4)

            painter.setPen(QPen(QColor("#B57B0D"), 1.3))
            painter.setBrush(gold_grad)
            painter.drawRect(QRectF(-4.2, -13, 8.4, 10))

            painter.setPen(QPen(QColor("#B57B0D"), 1.6))
            left_loop = QPainterPath()
            left_loop.moveTo(0, -13)
            left_loop.cubicTo(-14, -26, -18, -12, -2, -12)
            painter.drawPath(left_loop)
            right_loop = QPainterPath()
            right_loop.moveTo(0, -13)
            right_loop.cubicTo(14, -26, 18, -12, 2, -12)
            painter.drawPath(right_loop)
            painter.drawEllipse(QPointF(0, -13), 4.0, 3.6)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 140))
            painter.drawRoundedRect(QRectF(-16, -10.5, 8, 2.5), 1.2, 1.2)
            painter.restore()

    painter.restore()


# =============================================================================
# 粒子与掉落道具数据模型
# =============================================================================

@dataclass
class Particle:
    kind: str         # "heart" | "star" | "crumb" | "confetti" | "steam" | "note" | "float_text" | "bubble" | "spark" | "zzz"
    x: float          # 相对脚底锚点的偏移 X
    y: float          # 相对脚底锚点的偏移 Y（向上为负）
    vx: float
    vy: float
    size: float
    life: float
    max_life: float
    phase: float
    rotation: float
    rot_speed: float
    color: QColor
    text: str = ""


@dataclass
class SpeechBubble:
    text: str
    life: float
    max_life: float


@dataclass
class ActiveProp:
    prop_type: str       # "cocoa" | "gingerbread" | "gift"
    x: float             # 当前相对脚底锚点的横向偏移
    y: float             # 当前相对脚底锚点的纵向偏移
    ground_x: float      # 地面落点 X
    vy: float
    phase: str = "falling"   # "falling" | "interact" | "stay"
    phase_timer: float = 0.0
    anim_time: float = 0.0
    bounce_count: int = 0
    step_index: int = 0      # 已触发互动阶段次数（喝第几口 / 咬第几口 / 是否已开盒）
    rotation: float = 0.0    # 道具当前旋转角（喝咖啡倾斜 / 礼盒摇晃 / 吃饼干抖动）
    bite_stage: int = 0      # 姜饼人被咬口数 (0~3)
    drink_level: float = 1.0 # 热可可剩余液面 (1.0 -> 0.15)
    open_progress: float = 0.0  # 礼盒打开进度 (0.0 -> 1.0)
    surprise_kind: str = "tree" # 礼盒随机小惊喜 ("tree" | "candycane" | "bell")
    max_stay: float = 2.6
    fade_duration: float = 0.65
    squash: float = 0.0
    pixmap: Optional[QPixmap] = None


# =============================================================================
# 全屏透明鼠标穿透下雪特效层
# =============================================================================

@dataclass
class Snowflake:
    x: float
    y: float
    radius: float
    speed_y: float
    drift_amp: float
    drift_freq: float
    phase: float
    opacity: float
    is_crystal: bool
    rot: float
    rot_speed: float


class SnowOverlay(QWidget):
    """全屏透明、完全鼠标穿透的柔和飘雪层（默认持续 8 秒后自动销毁）。"""

    DURATION_SEC = 8.0
    FADE_IN_SEC = 0.8
    FADE_OUT_SEC = 1.6

    def __init__(self, screen_geom, on_finished=None) -> None:
        super().__init__(None)
        self._on_finished = on_finished
        self._elapsed_sec = 0.0

        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setGeometry(screen_geom)

        self._flakes: List[Snowflake] = []
        w, h = max(1, screen_geom.width()), max(1, screen_geom.height())
        flake_count = max(60, min(110, (w * h) // 24000))
        for _ in range(flake_count):
            self._flakes.append(self._make_flake(w, random.uniform(-h * 0.35, h * 0.85)))

        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)

    def _make_flake(self, w: int, start_y: float) -> Snowflake:
        radius = random.uniform(2.4, 7.2)
        return Snowflake(
            x=random.uniform(0, w),
            y=start_y,
            radius=radius,
            speed_y=random.uniform(32.0, 88.0) * (0.7 + radius / 12.0),
            drift_amp=random.uniform(14.0, 42.0),
            drift_freq=random.uniform(0.7, 1.8),
            phase=random.uniform(0.0, math.tau),
            opacity=random.uniform(0.45, 0.92),
            is_crystal=(radius > 5.0 and random.random() < 0.45),
            rot=random.uniform(0.0, 360.0),
            rot_speed=random.uniform(-35.0, 35.0),
        )

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply_win32_click_through()

    def _apply_win32_click_through(self) -> None:
        """在 Windows 下强制叠加 WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_NOACTIVATE，确保 100% 鼠标穿透。"""
        if sys.platform != "win32":
            return
        try:
            hwnd = int(self.winId())
            GWL_EXSTYLE = -20
            WS_EX_LAYERED = 0x00080000
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_NOACTIVATE = 0x08000000
            user32 = ctypes.windll.user32
            get_wl = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
            set_wl = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
            style = get_wl(hwnd, GWL_EXSTYLE)
            set_wl(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE)
        except Exception:
            pass

    def restart_duration(self) -> None:
        """若用户再次点击下雪，平滑延长 8 秒而不重复叠层。"""
        self._elapsed_sec = min(self._elapsed_sec, self.FADE_IN_SEC)

    def _tick(self) -> None:
        dt = min(0.05, self._clock.restart() / 1000.0)
        self._elapsed_sec += dt
        if self._elapsed_sec >= self.DURATION_SEC:
            self._timer.stop()
            self.close()
            if self._on_finished:
                self._on_finished()
            self.deleteLater()
            return

        w = max(1, self.width())
        h = max(1, self.height())
        for f in self._flakes:
            f.y += f.speed_y * dt
            f.phase += f.drift_freq * dt
            f.x += math.sin(f.phase) * f.drift_amp * dt
            f.rot = (f.rot + f.rot_speed * dt) % 360.0
            if f.y - f.radius > h:
                f.y = -f.radius * 2.0
                f.x = random.uniform(0, w)
            if f.x < -20:
                f.x = w + 15
            elif f.x > w + 20:
                f.x = -15

        self.update()

    def paintEvent(self, event) -> None:
        # 计算整体淡入淡出系数
        if self._elapsed_sec < self.FADE_IN_SEC:
            global_alpha = self._elapsed_sec / self.FADE_IN_SEC
        elif self._elapsed_sec > self.DURATION_SEC - self.FADE_OUT_SEC:
            rem = max(0.0, self.DURATION_SEC - self._elapsed_sec)
            global_alpha = rem / self.FADE_OUT_SEC
        else:
            global_alpha = 1.0

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        for f in self._flakes:
            alpha = int(255 * f.opacity * global_alpha)
            if alpha <= 2:
                continue

            if f.is_crystal:
                painter.save()
                painter.translate(f.x, f.y)
                painter.rotate(f.rot)
                pen = QPen(QColor(255, 255, 255, alpha), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                r = f.radius
                for i in range(3):
                    ang = i * math.pi / 3.0
                    dx = math.cos(ang) * r
                    dy = math.sin(ang) * r
                    painter.drawLine(QPointF(-dx, -dy), QPointF(dx, dy))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, min(255, int(alpha * 0.9))))
                painter.drawEllipse(QPointF(0, 0), r * 0.28, r * 0.28)
                painter.restore()
            else:
                grad = QRadialGradient(f.x, f.y, f.radius)
                grad.setColorAt(0.0, QColor(255, 255, 255, alpha))
                grad.setColorAt(0.65, QColor(245, 250, 255, int(alpha * 0.65)))
                grad.setColorAt(1.0, QColor(255, 255, 255, 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(grad))
                painter.drawEllipse(QPointF(f.x, f.y), f.radius, f.radius)


# =============================================================================
# 定制 Q 版圣诞气泡右键菜单样式
# =============================================================================

# =============================================================================
# 界面配色：边框跟着衣服颜色走 + 深色/浅色模式
# 所有样式表都按“圣诞粉”写，显示前统一换算颜色（setStyleSheet 被包了一层，切换时自动重刷）
# =============================================================================
import colorsys
import functools

THEME_BASE_ACCENT = "#E25B67"          # 原来的圣诞粉边框
UI_THEME: Dict[str, object] = {"accent": "", "dark": False}   # accent 为空 = 原样
UI_MODES = (("auto", "🌗 跟随电脑"), ("light", "☀️ 浅色"), ("dark", "🌙 深色"))
NO_THEME_MARK = "/*kt-no-theme*/"      # 样式表里带这个标记的不换色（比如御神籤的纸）


def _hex_rgb(h: str) -> Tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def map_ui_color(r: int, g: int, b: int, role: str = "bg",
                 accent: Optional[str] = None, dark: Optional[bool] = None) -> Tuple[int, int, int]:
    """
    把“圣诞粉”配色换算成当前主题：
    - 换衣服：粉红色系整体换成衣服的主色（主边框 #E25B67 正好变成主色，深浅关系不变）；
    - 深色模式：浅色底变深、深色字变浅；按钮上的白字保持白色。
    role：text（文字颜色）或 bg（背景、边框等）。
    """
    acc = UI_THEME["accent"] if accent is None else accent
    dk = UI_THEME["dark"] if dark is None else dark
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    acc_rgb = _hex_rgb(str(acc)) if acc else _hex_rgb(THEME_BASE_ACCENT)
    th, tl, ts = colorsys.rgb_to_hls(*[v / 255.0 for v in acc_rgb])
    # 亮色主色（比如黄色）上放白字看不清：文字改成深色
    light_accent = bool(acc) and (0.299 * acc_rgb[0] + 0.587 * acc_rgb[1] + 0.114 * acc_rgb[2]) / 255.0 > 0.62
    if light_accent and role == "text" and l > 0.93 and s < 0.3:
        l, s, h = 0.22, 0.55, th
        rr, gg, bb = colorsys.hls_to_rgb(h, l, s)
        return int(round(rr * 255)), int(round(gg * 255)), int(round(bb * 255))
    if acc and s > 0.18 and (h * 360.0 >= 330.0 or h * 360.0 <= 20.0):
        bh, bl, bs = colorsys.rgb_to_hls(*[v / 255.0 for v in _hex_rgb(THEME_BASE_ACCENT)])
        dh = h - bh
        if dh > 0.5:
            dh -= 1.0
        elif dh < -0.5:
            dh += 1.0
        h = (th + dh) % 1.0
        s = min(1.0, s * (ts / max(0.05, bs)))
        if l < 0.9:
            w = min(1.0, max(0.0, (l - 0.30) / 0.25))
        else:
            w = min(1.0, max(0.0, (0.995 - l) / 0.095))
        l = min(1.0, max(0.0, l + (tl - bl) * w))
        if light_accent and role == "text" and not dk:
            l = min(l, 0.40)          # 黄色主题的标题字压深一点
    if dk:
        if role == "text":
            if l <= 0.55:
                l, s = 0.90 - l * 0.30, s * 0.55
        else:
            if l >= 0.80:
                # 深色底：接近黑色，带一点点衣服主色的色调
                tint = min(1.0, s) if s > 0.05 else 0.0
                l = 0.12 + (1.0 - l) * 0.55
                h, s = th, 0.10 + 0.12 * tint
            elif l <= 0.30:
                l = 0.80 - l
    rr, gg, bb = colorsys.hls_to_rgb(h, l, s)
    return int(round(rr * 255)), int(round(gg * 255)), int(round(bb * 255))


def theme_hex(color: str, role: str = "bg") -> str:
    r, g, b = map_ui_color(*_hex_rgb(color), role=role)
    return f"#{r:02X}{g:02X}{b:02X}"


def theme_rgba(rgba: Tuple[int, ...], role: str = "bg") -> Tuple[int, ...]:
    r, g, b = map_ui_color(rgba[0], rgba[1], rgba[2], role=role)
    return (r, g, b) + tuple(rgba[3:])


_COLOR_RE = re.compile(r"#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b|rgba?\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*(?:,\s*\d+\s*)?\)")
_DECL_RE = re.compile(r"([A-Za-z\-]+)(\s*:\s*)([^;{}]+)")


@functools.lru_cache(maxsize=512)
def _theme_qss_cached(qss: str, accent: str, dark: bool) -> str:
    def repl_decl(m: "re.Match") -> str:
        prop = m.group(1).lower()
        role = "text" if prop in ("color", "selection-color") else "bg"

        def repl_color(cm: "re.Match") -> str:
            tok = cm.group(0)
            if tok.startswith("#"):
                r, g, b = map_ui_color(*_hex_rgb(tok), role=role, accent=accent, dark=dark)
                return f"#{r:02X}{g:02X}{b:02X}"
            nums = [int(v) for v in re.findall(r"\d+", tok)]
            r, g, b = map_ui_color(nums[0], nums[1], nums[2], role=role, accent=accent, dark=dark)
            if len(nums) == 4:
                return f"rgba({r}, {g}, {b}, {nums[3]})"
            return f"rgb({r}, {g}, {b})"

        return m.group(1) + m.group(2) + _COLOR_RE.sub(repl_color, m.group(3))

    return _DECL_RE.sub(repl_decl, qss)


def theme_qss(qss: str) -> str:
    if not qss or NO_THEME_MARK in qss or (not UI_THEME["accent"] and not UI_THEME["dark"]):
        return qss
    return _theme_qss_cached(qss, str(UI_THEME["accent"]), bool(UI_THEME["dark"]))


_ORIG_SET_STYLESHEET = QWidget.setStyleSheet


def _themed_set_stylesheet(self: QWidget, qss: str) -> None:
    try:
        self._kt_raw_qss = qss
    except Exception:
        pass
    _ORIG_SET_STYLESHEET(self, theme_qss(qss) if qss else qss)


QWidget.setStyleSheet = _themed_set_stylesheet     # type: ignore[assignment]

# 富文本里的内联颜色（每周小结、说明卡片）也一起换
_ORIG_LABEL_SETTEXT = QLabel.setText


def _theme_html(text: str) -> str:
    if not text or "style=" not in text or (not UI_THEME["accent"] and not UI_THEME["dark"]):
        return text
    return _theme_qss_cached(text, str(UI_THEME["accent"]), bool(UI_THEME["dark"]))


def _themed_label_settext(self: QLabel, text: str) -> None:
    if text and "style=" in text:
        try:
            self._kt_raw_html = text
        except Exception:
            pass
        _ORIG_LABEL_SETTEXT(self, _theme_html(text))
    else:
        try:
            self._kt_raw_html = None
        except Exception:
            pass
        _ORIG_LABEL_SETTEXT(self, text)


QLabel.setText = _themed_label_settext     # type: ignore[assignment]


def set_ui_theme(accent: str, dark: bool) -> bool:
    """切换配色并重刷所有已经打开（或藏起来）的窗口。返回是否真的变了。"""
    accent = accent if accent and accent.upper() != THEME_BASE_ACCENT else ""
    if UI_THEME["accent"] == accent and UI_THEME["dark"] == dark:
        return False
    UI_THEME["accent"] = accent
    UI_THEME["dark"] = dark
    app = QApplication.instance()
    if app is not None:
        for w in app.allWidgets():
            raw = getattr(w, "_kt_raw_qss", None)
            if raw:
                try:
                    _ORIG_SET_STYLESHEET(w, theme_qss(raw))
                except RuntimeError:     # 已经销毁的窗口
                    pass
            html = getattr(w, "_kt_raw_html", None)
            if html and isinstance(w, QLabel):
                try:
                    _ORIG_LABEL_SETTEXT(w, _theme_html(html))
                except RuntimeError:
                    pass
            w.update() if isinstance(w, FocusChart) else None
    return True


def system_prefers_dark() -> bool:
    """Windows 读注册表 / Linux 读 GNOME color-scheme；读不到就当浅色。"""
    if IS_LINUX:
        try:
            return bool(_linux.prefers_dark())
        except Exception:
            return False
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            v, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
            return int(v) == 0
    except Exception:
        return False


CHRISTMAS_MENU_QSS = """
QMenu {
    background-color: rgba(255, 251, 248, 246);
    border: 2px solid #E25B67;
    border-radius: 16px;
    margin: 8px;
    padding: 8px 6px;
    color: #5C282C;
    font-family: "Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI", sans-serif;
    font-size: 13px;
    font-weight: 600;
}
QMenu::item {
    padding: 7px 22px 7px 14px;
    margin: 2px 4px;
    border-radius: 10px;
    background-color: transparent;
}
QMenu::item:selected {
    background-color: qlineargradient(
        x1:0, y1:0, x2:1, y2:0,
        stop:0 #FF6B78, stop:1 #E33E4E
    );
    color: #FFFFFF;
}
QMenu::item:disabled {
    color: #B8424F;
    font-size: 12px;
    padding: 5px 14px 6px 14px;
    background-color: rgba(255, 232, 235, 150);
    border-radius: 10px;
}
QMenu::separator {
    height: 1px;
    background: rgba(226, 91, 103, 75);
    margin: 6px 14px;
}
QMenu::right-arrow {
    width: 10px;
    height: 10px;
    padding-right: 8px;
}
"""


def create_styled_menu(parent: Optional[QWidget] = None, title: str = "") -> QMenu:
    """创建带真正透明圆角和柔和圣诞阴影的可爱气泡菜单。"""
    menu = QMenu(title, parent) if title else QMenu(parent)
    menu.setWindowFlags(
        menu.windowFlags()
        | Qt.WindowType.FramelessWindowHint
        | Qt.WindowType.NoDropShadowWindowHint
    )
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    menu.setStyleSheet(CHRISTMAS_MENU_QSS)

    shadow = QGraphicsDropShadowEffect(menu)
    shadow.setBlurRadius(14)
    shadow.setOffset(0, 3)
    shadow.setColor(QColor(165, 38, 52, 72))
    menu.setGraphicsEffect(shadow)
    return menu


# =============================================================================
# 圣诞风格圆角状态面板（显示饱食度 / 心情 / 好感度与解锁等级）
# =============================================================================

STATUS_CARD_QSS = """
QFrame#StatusCard {
    background-color: rgba(255, 251, 248, 248);
    border: 2px solid #E25B67;
    border-radius: 18px;
}
QLabel {
    color: #5C282C;
    font-family: "Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI", sans-serif;
    background: transparent;
}
QLabel#TitleLbl {
    font-size: 14px;
    font-weight: 700;
    color: #C62839;
}
QLabel#TierBadge {
    font-size: 11px;
    font-weight: 700;
    color: #FFFFFF;
    background-color: #E34857;
    border-radius: 9px;
    padding: 2px 8px;
}
QLabel#StatLbl {
    font-size: 12px;
    font-weight: 600;
    color: #6B3136;
}
QLabel#HintLbl {
    font-size: 11px;
    color: #9A555C;
}
QPushButton#CloseBtn {
    border: none;
    background: rgba(226, 91, 103, 35);
    color: #B73240;
    border-radius: 10px;
    font-weight: 700;
    font-size: 12px;
}
QPushButton#CloseBtn:hover {
    background: #E34857;
    color: #FFFFFF;
}
QProgressBar {
    border: 1px solid rgba(226, 91, 103, 90);
    border-radius: 7px;
    background-color: #FFF0F2;
    height: 12px;
    text-align: center;
    font-size: 10px;
    color: transparent;
}
QProgressBar#HungerBar::chunk {
    border-radius: 6px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FFB74D, stop:1 #FF7043);
}
QProgressBar#MoodBar::chunk {
    border-radius: 6px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FFD54F, stop:1 #FF80AB);
}
QProgressBar#AffectionBar::chunk {
    border-radius: 6px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF758F, stop:1 #E33E4E);
}
"""


class StatusCardWidget(QWidget):
    """可爱的圆角圣诞状态卡片，展示 Kotone 的饱食度、心情、好感度与对话解锁进度。"""

    def __init__(self, avatar_pm: QPixmap) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Popup
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)

        card = QFrame(self)
        card.setObjectName("StatusCard")
        card.setStyleSheet(STATUS_CARD_QSS)
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(150, 35, 48, 80))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        # 顶部：小头像 + 名字与好感等级徽章 + 关闭按钮
        header = QHBoxLayout()
        header.setSpacing(8)
        av_lbl = QLabel()
        av_lbl.setFixedSize(40, 40)
        av_lbl.setPixmap(
            avatar_pm.scaled(40, 40, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        )
        av_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(av_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        name_lbl = QLabel("Kotone 小档案")
        name_lbl.setObjectName("TitleLbl")
        self.tier_badge = QLabel("Lv.1 初次相遇")
        self.tier_badge.setObjectName("TierBadge")
        self.tier_badge.setSizePolicy(self.tier_badge.sizePolicy())
        title_col.addWidget(name_lbl)
        title_col.addWidget(self.tier_badge, alignment=Qt.AlignmentFlag.AlignLeft)
        header.addLayout(title_col, 1)

        close_btn = QPushButton("×")
        close_btn.setObjectName("CloseBtn")
        close_btn.setFixedSize(22, 22)
        close_btn.clicked.connect(self.close)
        header.addWidget(close_btn, alignment=Qt.AlignmentFlag.AlignTop)
        lay.addLayout(header)

        # 三项养成进度条
        self.hunger_lbl, self.hunger_bar = self._add_stat_row(lay, "🍙 饱食度", "HungerBar")
        self.mood_lbl, self.mood_bar = self._add_stat_row(lay, "😊 心情值", "MoodBar")
        self.aff_lbl, self.aff_bar = self._add_stat_row(lay, "💕 好感度", "AffectionBar")

        self.hint_lbl = QLabel("")
        self.hint_lbl.setObjectName("HintLbl")
        self.hint_lbl.setWordWrap(True)
        lay.addWidget(self.hint_lbl)

        self.setFixedWidth(268)

    def _add_stat_row(self, parent_lay: QVBoxLayout, title: str, bar_obj_name: str) -> Tuple[QLabel, QProgressBar]:
        row_box = QVBoxLayout()
        row_box.setSpacing(3)
        top = QHBoxLayout()
        left = QLabel(title)
        left.setObjectName("StatLbl")
        val_lbl = QLabel("0 / 100")
        val_lbl.setObjectName("StatLbl")
        top.addWidget(left)
        top.addStretch()
        top.addWidget(val_lbl)
        bar = QProgressBar()
        bar.setObjectName(bar_obj_name)
        bar.setRange(0, 100)
        row_box.addLayout(top)
        row_box.addWidget(bar)
        parent_lay.addLayout(row_box)
        return val_lbl, bar

    def refresh_stats(self, hunger: float, mood: float, affection: int) -> None:
        h_int = int(round(hunger))
        m_int = int(round(mood))
        tier_idx, tier_title, next_req, next_title = get_affection_tier(affection)

        self.tier_badge.setText(tier_title)
        self.hunger_lbl.setText(f"{h_int} / 100")
        self.hunger_bar.setValue(max(0, min(100, h_int)))

        self.mood_lbl.setText(f"{m_int} / 100")
        self.mood_bar.setValue(max(0, min(100, m_int)))

        if next_req is not None:
            cur_base = AFFECTION_TIERS[tier_idx][0]
            pct = int(round(((affection - cur_base) / max(1, next_req - cur_base)) * 100))
            self.aff_lbl.setText(f"{affection} / {next_req}")
            self.aff_bar.setValue(max(0, min(100, pct)))
            self.hint_lbl.setText(f"✨ 再增加 {next_req - affection} 好感解锁「{next_title}」专属对话！")
        else:
            self.aff_lbl.setText(f"{affection} (MAX)")
            self.aff_bar.setValue(100)
            self.hint_lbl.setText("💖 已解锁全部好感度专属甜蜜对话！")

        self.adjustSize()


# =============================================================================
# 节日彩蛋（公历固定节日 + 农历节日对照表）
# =============================================================================

# 公历固定节日：(月, 日) -> (节日名, 问候语, 特效)；特效取值 snow / fireworks / hearts / bubbles / None
FIXED_HOLIDAYS: Dict[Tuple[int, int], Tuple[str, str, Optional[str]]] = {
    (1, 1): ("元旦", "元旦快乐！新的一年也请多多关照🎉", "fireworks"),
    (2, 14): ("情人节", "情人节快乐♡ 今天也最喜欢你啦💝", "hearts"),
    (4, 1): ("愚人节", "愚人节快乐！不过说喜欢你可不是玩笑哦♡", None),
    (5, 1): ("劳动节", "劳动节快乐！辛苦啦，今天要好好休息哦~", None),
    (6, 1): ("儿童节", "儿童节快乐！今天我们都当小朋友吧🎈", "bubbles"),
    (10, 1): ("国庆节", "国庆节快乐！假期要玩得开开心心哦🎉", "fireworks"),
    (10, 31): ("万圣节", "万圣节快乐！不给糖就捣蛋🎃", None),
    (12, 24): ("平安夜", "平安夜快乐呀！记得吃个苹果哦🍎", "snow"),
    (12, 25): ("圣诞节", "圣诞快乐！！今天是属于我们的节日🎄✨", "snow"),
    (12, 31): ("跨年夜", "今年最后一天啦，谢谢你一整年的陪伴♡", None),
}

# 农历节日对应的公历日期 (月, 日)：春节、端午、七夕、中秋。除夕 = 春节前一天，元宵 = 春节后第 14 天。
LUNAR_HOLIDAY_DATES: Dict[int, Dict[str, Tuple[int, int]]] = {
    2026: {"spring": (2, 17), "duanwu": (6, 19), "qixi": (8, 19), "midautumn": (9, 25)},
    2027: {"spring": (2, 6), "duanwu": (6, 9), "qixi": (8, 8), "midautumn": (9, 15)},
    2028: {"spring": (1, 26), "duanwu": (5, 28), "qixi": (8, 26), "midautumn": (10, 3)},
    2029: {"spring": (2, 13), "duanwu": (6, 16), "qixi": (8, 16), "midautumn": (9, 22)},
    2030: {"spring": (2, 3), "duanwu": (6, 5), "qixi": (8, 5), "midautumn": (9, 12)},
    2031: {"spring": (1, 23), "duanwu": (6, 24), "qixi": (8, 24), "midautumn": (10, 1)},
    2032: {"spring": (2, 11), "duanwu": (6, 12), "qixi": (8, 12), "midautumn": (9, 19)},
    2033: {"spring": (1, 31), "duanwu": (6, 1), "qixi": (8, 1), "midautumn": (9, 8)},
    2034: {"spring": (2, 19), "duanwu": (6, 20), "qixi": (8, 20), "midautumn": (9, 27)},
    2035: {"spring": (2, 8), "duanwu": (6, 10), "qixi": (8, 10), "midautumn": (9, 16)},
}

LUNAR_HOLIDAY_INFO: Dict[str, Tuple[str, str, Optional[str]]] = {
    "eve": ("除夕", "除夕快乐！一起守岁等新年吧🧧", "fireworks"),
    "spring": ("春节", "新年快乐！恭喜发财，红包拿来🧧", "fireworks"),
    "lantern": ("元宵节", "元宵节快乐！吃汤圆了吗？团团圆圆🏮", None),
    "duanwu": ("端午节", "端午安康！今天要记得吃粽子哦~", None),
    "qixi": ("七夕", "七夕快乐♡ 我也想一直一直陪着你💕", "hearts"),
    "midautumn": ("中秋节", "中秋快乐！月亮好圆，一起赏月吃月饼吧🥮", None),
}


def get_holiday(day: Optional[datetime.date] = None) -> Optional[Tuple[str, str, Optional[str]]]:
    """返回 (节日名, 问候语, 特效) 或 None。农历节日只覆盖对照表里的年份。"""
    day = day or datetime.date.today()
    table = LUNAR_HOLIDAY_DATES.get(day.year)
    if table:
        spring = datetime.date(day.year, *table["spring"])
        lunar_days = {
            "eve": spring - datetime.timedelta(days=1),
            "spring": spring,
            "lantern": spring + datetime.timedelta(days=14),
            "duanwu": datetime.date(day.year, *table["duanwu"]),
            "qixi": datetime.date(day.year, *table["qixi"]),
            "midautumn": datetime.date(day.year, *table["midautumn"]),
        }
        for key, d in lunar_days.items():
            if d == day:
                return LUNAR_HOLIDAY_INFO[key]
    return FIXED_HOLIDAYS.get((day.month, day.day))


# =============================================================================
# 系统小工具：用户空闲时长、开机自启动
# =============================================================================

_idle_api = None  # (GetLastInputInfo, GetTickCount, LASTINPUTINFO 结构体类)


def _get_idle_api():
    global _idle_api
    if _idle_api is None:
        from ctypes import wintypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        u = ctypes.WinDLL("user32")
        u.GetLastInputInfo.restype = wintypes.BOOL
        u.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
        k = ctypes.WinDLL("kernel32")
        k.GetTickCount.restype = wintypes.DWORD
        k.GetTickCount.argtypes = []
        _idle_api = (u.GetLastInputInfo, k.GetTickCount, LASTINPUTINFO)
    return _idle_api


def user_idle_seconds() -> float:
    """距离用户上一次动鼠标/敲键盘过去了多少秒（用于判断人是否离开了电脑）。"""
    if IS_LINUX:
        try:
            return float(_linux.idle_seconds())
        except Exception:
            return 0.0
    if sys.platform != "win32":
        return 0.0
    try:
        get_last_input, get_tick, lii_cls = _get_idle_api()
        lii = lii_cls()
        lii.cbSize = ctypes.sizeof(lii_cls)
        if not get_last_input(ctypes.byref(lii)):
            return 0.0
        elapsed_ms = (get_tick() - lii.dwTime) & 0xFFFFFFFF
        return elapsed_ms / 1000.0
    except Exception:
        return 0.0


# --- 听歌律动：读取系统正在播放的声音大小（Windows Core Audio 的音量表，只读音量，不录音）---

class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort),
                ("Data3", ctypes.c_ushort), ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, text: str) -> "_GUID":
        import uuid
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


_AUDIO: Dict[str, object] = {"meter": None, "fn": None, "opened": 0.0, "retry_at": 0.0, "logged": False}


def _com_method(ptr: int, index: int, restype, *argtypes):
    """取 COM 对象虚表里第 index 个方法（第一个参数是 this）。"""
    vtbl = ctypes.cast(ctypes.c_void_p(ptr), ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[index])


def _com_release(ptr: Optional[int]) -> None:
    if ptr:
        try:
            _com_method(ptr, 2, ctypes.c_ulong)(ptr)
        except Exception:
            pass


def _close_audio_meter() -> None:
    _com_release(_AUDIO.get("meter"))  # type: ignore[arg-type]
    _AUDIO["meter"] = None
    _AUDIO["fn"] = None


def _open_audio_meter() -> bool:
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoInitializeEx(None, 0x2)   # 主线程 Qt 已经初始化过 COM，这里返回什么都没关系
    ole32.CoCreateInstance.argtypes = [ctypes.POINTER(_GUID), ctypes.c_void_p, ctypes.c_ulong,
                                       ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
    ole32.CoCreateInstance.restype = ctypes.c_long
    clsid = _GUID.parse("BCDE0395-E52F-467C-8E3D-C4579291692E")      # MMDeviceEnumerator
    iid_enum = _GUID.parse("A95664D2-9614-4F35-A746-DE8DB63617E6")   # IMMDeviceEnumerator
    iid_meter = _GUID.parse("C02216F6-8C67-4B5B-9D00-D008E73E0064")  # IAudioMeterInformation
    enum = ctypes.c_void_p()
    if ole32.CoCreateInstance(ctypes.byref(clsid), None, 0x1, ctypes.byref(iid_enum), ctypes.byref(enum)) != 0 or not enum.value:
        return False
    dev = ctypes.c_void_p()
    try:
        get_default = _com_method(enum.value, 4, ctypes.c_long, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))
        if get_default(enum.value, 0, 1, ctypes.byref(dev)) != 0 or not dev.value:   # eRender, eMultimedia
            return False   # 没有播放设备
        activate = _com_method(dev.value, 3, ctypes.c_long, ctypes.POINTER(_GUID), ctypes.c_ulong,
                               ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
        meter = ctypes.c_void_p()
        if activate(dev.value, ctypes.byref(iid_meter), 0x17, None, ctypes.byref(meter)) != 0 or not meter.value:
            return False
        _AUDIO["meter"] = meter.value
        _AUDIO["fn"] = _com_method(meter.value, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_float))
        return True
    finally:
        _com_release(dev.value)
        _com_release(enum.value)


def audio_peak() -> Optional[float]:
    """系统默认播放设备当前的音量峰值 0~1；读不到时返回 None。每分钟重连一次，换耳机也能跟上。"""
    if IS_LINUX:
        try:
            return _linux.audio_peak()
        except Exception:
            return None
    if sys.platform != "win32":
        return None
    now = time.time()
    if _AUDIO["meter"] is not None and now - float(_AUDIO["opened"]) > 60.0:
        _close_audio_meter()
    if _AUDIO["meter"] is None:
        if now < float(_AUDIO["retry_at"]):
            return None
        try:
            ok = _open_audio_meter()
        except Exception:
            ok = False
            if not _AUDIO["logged"]:
                _AUDIO["logged"] = True
                log.warning("读取系统音量失败，听歌律动暂时不可用:\n%s", traceback.format_exc())
        if not ok:
            _AUDIO["retry_at"] = now + 30.0
            return None
        _AUDIO["opened"] = now
    val = ctypes.c_float(0.0)
    try:
        if _AUDIO["fn"](_AUDIO["meter"], ctypes.byref(val)) != 0:   # type: ignore[operator]
            _close_audio_meter()
            return None
    except Exception:
        _close_audio_meter()
        return None
    return float(min(1.0, max(0.0, val.value)))


def open_local_folder(path: str) -> bool:
    """在文件管理器里打开一个目录。Linux 用 xdg-open，找不到再退到 gio。"""
    if IS_LINUX:
        for cmd in (["xdg-open", path], ["gio", "open", path]):
            try:
                subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
            except Exception:
                continue
        return False
    return False


def open_local_url(url: str) -> bool:
    if IS_LINUX:
        try:
            subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:
            return False
    return False


def autostart_command() -> str:
    """开机自启动要执行的命令：打包版直接启动 exe，源码版用无黑框的 pythonw 启动 main.py。"""
    if IS_LINUX:
        try:
            return _linux.autostart_command()
        except Exception:
            return ""
    if IS_FROZEN:
        return f'"{os.path.abspath(sys.executable)}"'
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.isfile(pyw):
        exe = pyw
    return f'"{exe}" "{os.path.abspath(__file__)}"'


def read_autostart_value() -> Optional[str]:
    if IS_LINUX:
        try:
            return _linux.read_autostart_value()
        except Exception:
            return None
    if sys.platform != "win32":
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, AUTOSTART_VALUE_NAME)
            return str(value)
    except OSError:
        return None


def set_autostart(enabled: bool) -> bool:
    """开启/关闭开机自启动，成功返回 True。"""
    if IS_LINUX:
        try:
            return bool(_linux.set_autostart(enabled))
        except Exception as exc:
            log.warning("设置开机自启动失败: %s", exc)
            return False
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, AUTOSTART_VALUE_NAME, 0, winreg.REG_SZ, autostart_command())
            else:
                try:
                    winreg.DeleteValue(key, AUTOSTART_VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError as exc:
        log.warning("设置开机自启动失败: %s", exc)
        return False


def refresh_autostart_path() -> None:
    """已开启自启动但程序被挪了位置时，自动把注册表里的路径更新成现在的位置。"""
    current = read_autostart_value()
    if current is not None and current != autostart_command():
        log.info("程序位置变化，更新开机自启动路径")
        set_autostart(True)


# =============================================================================
# 全局快捷键（RegisterHotKey：在任何程序里按下都能叫她）
# =============================================================================

IS_LINUX = _linux is not None and getattr(_linux, "IS_LINUX", False)


DEFAULT_HOTKEY_TOGGLE = "Ctrl+Alt+K"   # 显示 / 隐藏桌宠
DEFAULT_HOTKEY_TODO = "Ctrl+Alt+D"     # 打开待办小本本（D = 待办；Ctrl+Alt+T 常被终端等程序占用）
HOTKEY_ID_TOGGLE = 0xB101
HOTKEY_ID_TODO = 0xB102
WM_HOTKEY = 0x0312
_MOD_ALT, _MOD_CONTROL, _MOD_SHIFT, _MOD_WIN, _MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000


def parse_hotkey(text: str) -> Optional[Tuple[int, int]]:
    """
    把 "Ctrl+Alt+K" 这样的文字转成 (Win32 修饰键, 虚拟键码)。
    必须带 Ctrl / Alt / Win 中至少一个，避免把普通打字的按键占掉；支持字母、数字、F1~F24。
    """
    if not text:
        return None
    parts = [p.strip() for p in text.replace(" ", "").split("+") if p.strip()]
    if len(parts) < 2:
        return None
    mods = 0
    for p in parts[:-1]:
        low = p.lower()
        if low in ("ctrl", "control"):
            mods |= _MOD_CONTROL
        elif low == "alt":
            mods |= _MOD_ALT
        elif low == "shift":
            mods |= _MOD_SHIFT
        elif low in ("meta", "win", "windows"):
            mods |= _MOD_WIN
        else:
            return None
    if not mods & (_MOD_CONTROL | _MOD_ALT | _MOD_WIN):
        return None
    key = parts[-1].upper()
    if len(key) == 1 and ("A" <= key <= "Z" or "0" <= key <= "9"):
        vk = ord(key)
    elif key.startswith("F") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    else:
        return None
    return mods, vk


def register_hotkey(hwnd: int, hotkey_id: int, text: str) -> bool:
    if IS_LINUX:
        try:
            return bool(_linux.register_hotkey_listener(text, lambda: _linux_hotkey_callback(hotkey_id)))
        except Exception:
            return False
    if sys.platform != "win32":
        return False
    parsed = parse_hotkey(text)
    if parsed is None:
        return False
    mods, vk = parsed
    try:
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.RegisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
        u.RegisterHotKey.restype = ctypes.c_int
        return bool(u.RegisterHotKey(hwnd, hotkey_id, mods | _MOD_NOREPEAT, vk))
    except Exception:
        return False


class HotkeyEventFilter(QAbstractNativeEventFilter):
    """
    在整个程序的 Windows 消息里接住 WM_HOTKEY。
    注意：不能改写 QWidget.nativeEvent —— 当前 PyQt6 版本里只要改写它（哪怕原样转交）就会直接崩溃。
    """

    def __init__(self, hwnd: int, callback) -> None:
        super().__init__()
        self._hwnd = hwnd
        self._callback = callback

    def nativeEventFilter(self, eventType, message):
        try:
            if bytes(eventType) == b"windows_generic_MSG":
                from ctypes import wintypes

                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and int(msg.hWnd or 0) == self._hwnd:
                    hid = int(msg.wParam)
                    QTimer.singleShot(0, lambda: self._callback(hid))
                    return True, 0
        except Exception:
            pass
        return False, 0


def unregister_hotkey(hwnd: int, hotkey_id: int) -> None:
    if IS_LINUX:
        try:
            _linux.unregister_all_hotkeys()
        except Exception:
            pass
        return
    if sys.platform != "win32":
        return
    try:
        u = ctypes.WinDLL("user32")
        u.UnregisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int]
        u.UnregisterHotKey(hwnd, hotkey_id)
    except Exception:
        pass


# Linux 的全局热键监听在非 Qt 线程里触发，通过队列切回 Qt 主线程执行（子线程里绝不能碰 Qt 对象）
import collections as _collections
_LINUX_HOTKEY_HANDLER = None
_LINUX_HOTKEY_QUEUE: "_collections.deque[int]" = _collections.deque()
_LINUX_HOTKEY_DRAIN = None


def _linux_hotkey_callback(hotkey_id: int) -> None:
    """Linux 热键触发（子线程）：只把事件放进队列，由主线程定时器取走执行。"""
    _LINUX_HOTKEY_QUEUE.append(hotkey_id)


def _linux_hotkey_drain() -> None:
    """主线程定时器：把队列里攒着的热键事件交给桌宠处理。"""
    handler = _LINUX_HOTKEY_HANDLER
    while _LINUX_HOTKEY_QUEUE:
        hid = _LINUX_HOTKEY_QUEUE.popleft()
        if handler is not None:
            try:
                handler(hid)
            except Exception:
                log.exception("处理 Linux 热键失败")


# =============================================================================
# 称呼与生日
# =============================================================================

def clean_user_name(text: str) -> str:
    return " ".join((text or "").split())[:12]


def parse_birthday(text: str) -> Optional[Tuple[int, int]]:
    try:
        mm, dd = (int(v) for v in (text or "").split("-"))
        datetime.date(2024, mm, dd)   # 2024 是闰年，2 月 29 日也合法
        return mm, dd
    except (ValueError, TypeError):
        return None


def is_birthday(birthday: str, day: datetime.date) -> bool:
    """生日是否就是 day；2 月 29 日生日在平年按 2 月 28 日过。"""
    bd = parse_birthday(birthday)
    if bd is None:
        return False
    mm, dd = bd
    if (mm, dd) == (2, 29) and not (day.year % 4 == 0 and (day.year % 100 != 0 or day.year % 400 == 0)):
        return (day.month, day.day) == (2, 28)
    return (day.month, day.day) == (mm, dd)


# =============================================================================
# 🏅 成就徽章（含隐藏成就）与每周小结的统计数据
# =============================================================================

@dataclass
class Achievement:
    id: str
    icon: str
    name: str
    desc: str
    hidden: bool
    goal: int
    value: "object"          # Callable[[KotonePet], float]：当前进度


def _st(key: str):
    return lambda p: p.stats.get(key, 0)


ACHIEVEMENTS: List[Achievement] = [
    # ---- 普通成就（一开始就能看到目标和进度）----
    Achievement("first_meet", "🤝", "初次见面", "第一次和她签到", False, 1, lambda p: p.checkin_total),
    Achievement("poke100", "👆", "戳戳戳", "摸摸戳戳她 100 次", False, 100, _st("pokes")),
    Achievement("poke1000", "💯", "千次触碰", "摸摸戳戳她 1000 次", False, 1000, _st("pokes")),
    Achievement("foodie", "🍪", "小吃货", "7 种零食都喂她吃过", False, 7, lambda p: len(p.stats.get("feeds", {}))),
    Achievement("playmate", "🎮", "最佳玩伴", "6 种游戏都陪她玩过", False, 6, lambda p: len(p.stats.get("plays", {}))),
    Achievement("streak7", "📅", "不见不散", "连续签到 7 天", False, 7, _st("best_streak")),
    Achievement("streak30", "🗓️", "一个月的约定", "连续签到 30 天", False, 30, _st("best_streak")),
    Achievement("todo10", "✅", "行动派", "完成 10 项待办", False, 10, _st("todos_done")),
    Achievement("todo100", "🏆", "效率达人", "完成 100 项待办", False, 100, _st("todos_done")),
    Achievement("pomo1", "🍅", "第一个番茄", "完成 1 个番茄钟", False, 1, _st("pomodoros")),
    Achievement("pomo50", "🔥", "番茄大师", "累计完成 50 个番茄钟", False, 50, _st("pomodoros")),
    Achievement("love", "💕", "心心相印", "好感度达到 Lv.5", False, 300, lambda p: p.affection),
    Achievement("window", "🪟", "窗边的风景", "让她坐到窗口上", False, 1, _st("perches")),
    Achievement("together24", "⏳", "形影不离", "一起度过 24 小时", False, 24, lambda p: int(p.stats.get("minutes", 0) // 60)),
    Achievement("snow", "❄️", "初雪", "和她一起看一场雪", False, 1, _st("snow")),
    Achievement("birthday", "🎂", "生日快乐", "和她一起过一次生日", False, 1, _st("birthdays")),
    Achievement("first_buy", "🛍️", "第一次购物", "在小卖部买一件东西", False, 1, _st("purchases")),
    Achievement("rich", "💰", "小富翁", "累计赚到 1000 金币", False, 1000, _st("coins_earned")),
    Achievement("gacha", "🎰", "扭蛋初体验", "转一次扭蛋机", False, 1, _st("gacha_pulls")),
    # ---- 隐藏成就（解锁前只显示 ❓）----
    Achievement("angry", "💢", "惹毛她了", "把她戳到生气", True, 1, _st("angry")),
    Achievement("rocket", "🚀", "人形飞行器", "把她甩飞出去", True, 1, _st("throws")),
    Achievement("hattrick", "🎩", "帽子戏法", "把她的帽子戳掉", True, 1, _st("hat_knocks")),
    Achievement("wall10", "🧱", "铁头娃", "甩飞时让她撞墙 10 次", True, 10, _st("wall_hits")),
    Achievement("nightowl", "🌙", "夜猫子", "凌晨 2 点到 4 点还在陪她", True, 1, _st("night_owl")),
    Achievement("ride", "🚕", "兜风", "她坐在窗口上时，拖着窗口带她兜风", True, 1, _st("rides")),
    Achievement("longrub", "🧸", "撸到停不下来", "一口气蹭她的头 10 秒以上", True, 1, _st("long_rubs")),
    Achievement("mail", "📮", "小邮差", "把文字或文件拖给她", True, 1, _st("drops")),
    Achievement("xmas", "🎄", "一起过圣诞", "圣诞节当天和她在一起", True, 1, _st("xmas")),
    Achievement("wakeup", "😪", "叫醒服务", "把睡着的她戳醒", True, 1, _st("wake_clicks")),
    Achievement("lucky", "🍀", "欧皇附体", "从扭蛋机里抽到 SSR", True, 1, _st("gacha_ssr")),
    Achievement("groove", "🎧", "音乐搭子", "和她一起听歌摇摆 30 分钟", True, 30, _st("groove_min")),
    Achievement("daikichi", "🎋", "天选之人", "今日运势抽到大吉", True, 1, _st("omikuji_daikichi")),
]
# 普通成就放在隐藏成就前面
ACHIEVEMENTS.insert(next(i for i, a in enumerate(ACHIEVEMENTS) if a.hidden),
                    Achievement("omikuji7", "⛩️", "求签达人", "抽 7 天今日运势", False, 7, _st("omikuji_draws")))
ACHIEVEMENTS.insert(next(i for i, a in enumerate(ACHIEVEMENTS) if a.hidden),
                    Achievement("wardrobe3", "👗", "衣橱小达人", "拥有 3 套衣服", False, 3,
                                lambda p: p.owned_outfit_count()))
ACHIEVEMENT_BY_ID = {a.id: a for a in ACHIEVEMENTS}

STAT_DEFAULTS: Dict[str, object] = {
    "pokes": 0, "pats": 0, "tickles": 0, "rubs": 0, "long_rubs": 0, "throws": 0, "wall_hits": 0,
    "angry": 0, "hat_knocks": 0, "perches": 0, "rides": 0, "window_hops": 0, "snow": 0, "todos_done": 0,
    "pomodoros": 0, "focus_min": 0, "drops": 0, "welcomes": 0, "wake_clicks": 0, "birthdays": 0,
    "xmas": 0, "night_owl": 0, "best_streak": 0, "minutes": 0.0, "feeds": {}, "plays": {},
    "purchases": 0, "coins_earned": 0, "quests_done": 0, "gacha_pulls": 0, "gacha_ssr": 0, "groove_min": 0,
    "omikuji_draws": 0, "omikuji_daikichi": 0, "omikuji_ties": 0, "wheel_spins": 0, "outfit_changes": 0,
}
# 每天记录这些，用来做每周小结
DAILY_KEYS = ("minutes", "checkin", "pokes", "feeds", "plays", "todos_done", "pomodoros", "focus_min", "achievements")


def week_start(day: datetime.date) -> datetime.date:
    return day - datetime.timedelta(days=day.weekday())   # 周一


def week_key(day: datetime.date) -> str:
    y, w, _ = day.isocalendar()
    return f"{y}-W{w:02d}"


def sum_week(daily: Dict[str, Dict[str, float]], start: datetime.date) -> Dict[str, float]:
    out = {k: 0.0 for k in DAILY_KEYS}
    for i in range(7):
        d = daily.get((start + datetime.timedelta(days=i)).isoformat(), {})
        for k in DAILY_KEYS:
            out[k] += float(d.get(k, 0) or 0)
    return out


def format_minutes(m: float) -> str:
    m = int(round(m))
    if m < 60:
        return f"{m} 分钟"
    return f"{m // 60} 小时 {m % 60} 分" if m % 60 else f"{m // 60} 小时"


def weekly_comment(w: Dict[str, float], name: str) -> str:
    you = name or "你"
    if w["minutes"] < 30 and w["checkin"] <= 1:
        return f"这周{you}好像很忙呀…下周要多来看看我哦♡"
    if w["pomodoros"] >= 10:
        return f"这周专注了 {int(w['pomodoros'])} 个番茄，{you}超厉害的！🍅"
    if w["todos_done"] >= 10:
        return f"完成了这么多待办，{you}是行动派呢✨"
    if w["checkin"] >= 7:
        return "七天都来看我了，好开心♡ 下周也要每天见面哦！"
    if w["pokes"] >= 200:
        return "这周被摸摸戳戳了好多次，脸都要戳圆啦~"
    return f"这周也辛苦啦，{you}！下周继续一起加油♪"


# =============================================================================
# 金币 / 商店 / 任务
# =============================================================================

@dataclass
class ShopItem:
    id: str
    icon: str
    name: str
    desc: str
    price: int
    kind: str          # food 零食(消耗) / item 道具(消耗) / toy 玩具(永久解锁) / title 称号 / theme 气泡主题
    hunger: int = 0    # 零食：饱食度
    mood: int = 0      # 零食：心情
    gacha: bool = False   # 扭蛋限定：商店里买不到，只能抽


SHOP_ITEMS: List[ShopItem] = [
    # ---- 零食（买了放进背包，右键“递给她”才能喂）----
    ShopItem("cocoa", "☕", "热可可", "暖呼呼的基础款", 6, "food", 20, 12),
    ShopItem("apple", "🍎", "平安夜红苹果", "脆脆甜甜", 6, "food", 22, 14),
    ShopItem("milktea", "🧋", "珍珠奶茶", "全糖去冰最棒啦", 10, "food", 25, 16),
    ShopItem("pudding", "🍮", "焦糖布丁", "duang~ 好Q弹", 10, "food", 24, 16),
    ShopItem("gingerbread", "🍪", "姜饼人", "咔嚓咔嚓", 12, "food", 28, 10),
    ShopItem("gift", "🎁", "小礼盒", "拆开有惊喜（心情超级加倍）", 15, "food", 0, 22),
    ShopItem("cake", "🍰", "草莓圣诞蛋糕", "奶油入口即化", 18, "food", 32, 18),
    ShopItem("chocolate", "🍫", "圣诞巧克力", "甜到心里，心情大涨", 12, "food", 18, 22),
    ShopItem("icecream", "🍦", "雪顶冰淇淋", "冬天吃冰淇淋才快乐", 14, "food", 12, 28),
    ShopItem("pie", "🥧", "热乎苹果派", "刚出炉的，好顶饱", 20, "food", 36, 14),
    ShopItem("turkey", "🍗", "圣诞烤火鸡腿", "超大份，一口气吃饱", 30, "food", 48, 16),
    # ---- 功能道具（消耗品）----
    ShopItem("candy", "🍭", "心情棒棒糖", "用了立刻心情 +30", 12, "item"),
    ShopItem("double", "💰", "双倍金币卡", "使用后 1 小时内赚的金币翻倍", 60, "item"),
    ShopItem("makeup", "📅", "补签卡", "漏签了自动帮你补上，连续签到不断", 40, "item"),
    # ---- 玩具和特效（买一次永久解锁，出现在“陪她玩耍”里）----
    ShopItem("wand", "🪄", "魔法棒", "挥一挥，满天星星雨", 120, "toy"),
    ShopItem("snowman", "⛄", "堆雪人", "下雪天和她一起堆个雪人", 150, "toy"),
    ShopItem("bigfire", "🎇", "豪华烟花", "六连发超大烟花，比普通烟花更开心", 200, "toy"),
    # ---- 称号（显示在右键菜单顶部）----
    ShopItem("t_angel", "😇", "「圣诞小天使」", "右键菜单顶部显示这个称号", 80, "title"),
    ShopItem("t_pat", "🤲", "「摸头专家」", "右键菜单顶部显示这个称号", 100, "title"),
    ShopItem("t_tomato", "🍅", "「番茄骑士」", "右键菜单顶部显示这个称号", 120, "title"),
    ShopItem("t_rich", "👑", "「人生赢家」", "右键菜单顶部显示这个称号", 300, "title"),
    ShopItem("t_friend", "💞", "「Kotone 的挚友」", "右键菜单顶部显示这个称号", 500, "title"),
    # ---- 气泡主题（她说话的对话框颜色）----
    ShopItem("th_mint", "🌿", "薄荷绿气泡", "清清爽爽的绿色对话框", 60, "theme"),
    ShopItem("th_night", "🌙", "夜空蓝气泡", "安静的深夜蓝对话框", 60, "theme"),
    ShopItem("th_sakura", "🌸", "樱花粉气泡", "软乎乎的粉色对话框", 60, "theme"),
    ShopItem("th_gold", "✨", "金色气泡", "闪闪发光的土豪金对话框", 150, "theme"),
    # ---- 扭蛋限定（只能从扭蛋机里抽到）----
    ShopItem("g_lucky", "🍀", "「欧皇本皇」", "扭蛋限定称号：SSR 才有", 0, "title", gacha=True),
    ShopItem("g_master", "🎰", "「扭蛋大师」", "扭蛋限定称号：SSR 才有", 0, "title", gacha=True),
    ShopItem("g_star", "🌟", "「星星收集家」", "扭蛋限定称号：SR 就有机会", 0, "title", gacha=True),
    ShopItem("th_aurora", "🔮", "极光紫气泡", "扭蛋限定气泡：神秘的极光紫", 0, "theme", gacha=True),
    ShopItem("th_candy", "🍬", "糖果橙气泡", "扭蛋限定气泡：甜甜的橘子糖色", 0, "theme", gacha=True),
]
SHOP_BY_ID: Dict[str, ShopItem] = {it.id: it for it in SHOP_ITEMS}
FOOD_IDS = [it.id for it in SHOP_ITEMS if it.kind == "food"]
SHOP_TABS = [("food", "🍪 零食"), ("item", "🎒 道具"), ("toy", "🪄 玩具"), ("deco", "🎀 装饰"), ("bag", "🧺 背包")]

# 气泡主题配色：(描边, 底色 RGBA, 首行文字, 正文文字, 底影 RGBA)
BUBBLE_THEMES: Dict[str, Tuple[str, Tuple[int, int, int, int], str, str, Tuple[int, int, int, int]]] = {
    "": ("#E25B67", (255, 251, 248, 246), "#C62839", "#7A2832", (150, 40, 52, 34)),
    "th_mint": ("#43A87A", (244, 255, 249, 246), "#2E7D57", "#2F5D47", (40, 120, 80, 34)),
    "th_night": ("#5C7CC9", (240, 245, 255, 246), "#3A57A6", "#2F3F66", (40, 60, 130, 34)),
    "th_sakura": ("#F07FA8", (255, 244, 249, 246), "#D9487D", "#8A3558", (200, 70, 120, 34)),
    "th_gold": ("#D4A017", (255, 250, 232, 248), "#B07F00", "#6B4E00", (180, 130, 20, 40)),
    "th_aurora": ("#8E5BD6", (247, 242, 255, 248), "#6A3BB5", "#46307A", (110, 60, 180, 40)),
    "th_candy": ("#F28C28", (255, 246, 236, 248), "#D86A00", "#7A4310", (220, 120, 30, 38)),
}

# =============================================================================
# 扭蛋机：单抽 / 十连，十连必出 SR 以上，60 抽内必出 SSR
# =============================================================================

GACHA_SINGLE_COST = 30
GACHA_TEN_COST = 270          # 十连九折
GACHA_PITY = 60               # 连续这么多抽没出 SSR，下一抽必出
GACHA_RATES = [("N", 60.0), ("R", 30.0), ("SR", 8.5), ("SSR", 1.5)]
GACHA_RARITY_STYLE = {        # (描边, 底色上, 底色下, 文字)
    "N": ("#B8AFAF", "#FFFFFF", "#F6F2F2", "#8A7F7F"),
    "R": ("#5AA9F0", "#F4FAFF", "#E3F1FF", "#2F78C4"),
    "SR": ("#B565D9", "#FBF4FF", "#EEDDFB", "#8A3DB0"),
    "SSR": ("#E8B400", "#FFFBE6", "#FFE8A0", "#B07F00"),
}
GACHA_DUP_COINS = {"SR": 60, "SSR": 150}   # 抽到已经有的永久奖励，换成金币


@dataclass
class GachaPrize:
    rarity: str
    kind: str          # item 进背包 / coins 金币 / unlock 永久解锁（称号、气泡、玩具）
    ref: str = ""      # item / unlock 时对应 SHOP_ITEMS 的 id
    amount: int = 1
    weight: float = 1.0


GACHA_POOL: Dict[str, List[GachaPrize]] = {
    "N": [
        GachaPrize("N", "item", "cocoa", 2), GachaPrize("N", "item", "apple", 2),
        GachaPrize("N", "item", "milktea"), GachaPrize("N", "item", "pudding"),
        GachaPrize("N", "item", "gingerbread"),
        GachaPrize("N", "coins", amount=10, weight=1.2), GachaPrize("N", "coins", amount=20, weight=0.8),
    ],
    "R": [
        GachaPrize("R", "item", "cake"), GachaPrize("R", "item", "chocolate"),
        GachaPrize("R", "item", "icecream"), GachaPrize("R", "item", "pie"),
        GachaPrize("R", "item", "gift"), GachaPrize("R", "item", "candy"),
        GachaPrize("R", "coins", amount=50),
    ],
    "SR": [
        GachaPrize("SR", "item", "turkey", 2), GachaPrize("SR", "item", "double"),
        GachaPrize("SR", "item", "makeup", 2), GachaPrize("SR", "item", "candy", 3),
        GachaPrize("SR", "coins", amount=120),
        GachaPrize("SR", "unlock", "g_star", weight=0.6), GachaPrize("SR", "unlock", "th_candy", weight=0.6),
    ],
    "SSR": [
        GachaPrize("SSR", "unlock", "g_lucky"), GachaPrize("SSR", "unlock", "g_master"),
        GachaPrize("SSR", "unlock", "th_aurora"), GachaPrize("SSR", "unlock", "bigfire"),
        GachaPrize("SSR", "coins", amount=500),
    ],
}


def gacha_roll_rarity(rng: random.Random, pity_hit: bool = False, min_sr: bool = False) -> str:
    """按概率抽一个稀有度；保底时直接给 SSR，十连保底时至少 SR。"""
    if pity_hit:
        return "SSR"
    rates = [(r, w) for r, w in GACHA_RATES if not (min_sr and r in ("N", "R"))]
    total = sum(w for _r, w in rates)
    x = rng.uniform(0.0, total)
    for r, w in rates:
        x -= w
        if x <= 0.0:
            return r
    return rates[-1][0]

# 新零食（没有手绘素材，用 emoji 当道具图）：三口的台词 + 碎屑颜色
EXTRA_FOOD_CFG: Dict[str, Tuple[str, str, str, List[str]]] = {
    "chocolate": ("咔嚓~浓浓可可味🍫", "甜到心里啦♡", "最喜欢巧克力了✨", ["#5D3A1A", "#8B5A2B", "#F3D9B1"]),
    "icecream": ("啊呜~好冰好冰🍦", "冬天吃冰淇淋最棒啦♡", "脑袋冻住了…但好开心✨", ["#FFF8E7", "#FFD1DC", "#C8E6FF"]),
    "pie": ("呼呼~好烫好香🥧", "苹果馅甜甜的♡", "吃得饱饱的✨", ["#E0A458", "#B5651D", "#FFE0A3"]),
    "turkey": ("啊呜！好大一只🍗", "外酥里嫩♡", "吃撑啦~幸福✨", ["#C1692E", "#8B4513", "#FFD39B"]),
}

STARTER_COINS = 50
STARTER_BAG = {"cocoa": 3, "apple": 2, "cake": 1}       # 第一次用上金币系统时送的
CHECKIN_GIFT = {"cocoa": 2, "apple": 1}                  # 每天签到送的基础零食，保证不会饿着她
COIN_TODO = 8              # 完成一项待办（每天前 TODO_COIN_DAILY_CAP 项有金币）
TODO_COIN_DAILY_CAP = 10
COIN_POMODORO = 10         # 完成一个番茄钟
COIN_ACH, COIN_ACH_HIDDEN = 20, 50
DAILY_ALL_BONUS = 20       # 每日任务全部领完的额外奖励
DOUBLE_COIN_SECONDS = 3600


@dataclass
class Quest:
    id: str
    icon: str
    text: str
    key: str      # 对应每日统计 daily 里的字段
    goal: int
    reward: int


# 每组随机抽一个；每天抽 3 组 / 每周抽 3 组，同一组不会同时出现两个
DAILY_QUEST_GROUPS: List[List[Quest]] = [
    [Quest("d_feed", "🍪", "喂她吃 2 次零食", "feeds", 2, 15)],
    [Quest("d_play", "🎮", "陪她玩 1 次游戏", "plays", 1, 15)],
    [Quest("d_todo1", "✅", "完成 1 项待办", "todos_done", 1, 20),
     Quest("d_todo3", "📝", "完成 3 项待办", "todos_done", 3, 30)],
    [Quest("d_pomo", "🍅", "专注完成 1 个番茄钟", "pomodoros", 1, 25)],
    [Quest("d_poke", "👆", "摸摸戳戳她 20 次", "pokes", 20, 15)],
    [Quest("d_time", "⏳", "一起度过 60 分钟", "minutes", 60, 20)],
]
WEEKLY_QUEST_GROUPS: List[List[Quest]] = [
    [Quest("w_todo10", "✅", "本周完成 10 项待办", "todos_done", 10, 70),
     Quest("w_todo20", "🏆", "本周完成 20 项待办", "todos_done", 20, 110)],
    [Quest("w_pomo5", "🍅", "本周专注 5 个番茄钟", "pomodoros", 5, 80),
     Quest("w_pomo10", "🔥", "本周专注 10 个番茄钟", "pomodoros", 10, 130)],
    [Quest("w_time", "⏳", "本周一起度过 10 小时", "minutes", 600, 70)],
    [Quest("w_checkin", "📅", "本周签到 5 天", "checkin", 5, 60)],
    [Quest("w_feed", "🍪", "本周喂她 10 次", "feeds", 10, 50)],
    [Quest("w_play", "🎮", "本周陪她玩 8 次", "plays", 8, 50)],
    [Quest("w_poke", "👆", "本周摸摸戳戳 200 次", "pokes", 200, 50)],
]
QUEST_BY_ID: Dict[str, Quest] = {q.id: q for g in DAILY_QUEST_GROUPS + WEEKLY_QUEST_GROUPS for q in g}


def pick_quests(groups: List[List[Quest]], seed: str, n: int = 3) -> List[Quest]:
    """同一天/同一周抽到的任务固定不变（用日期当随机种子），重启也一样。"""
    rng = random.Random(seed)
    chosen = rng.sample(groups, min(n, len(groups)))
    return [rng.choice(g) for g in chosen]


def daily_quests(day: datetime.date) -> List[Quest]:
    return pick_quests(DAILY_QUEST_GROUPS, f"kotone-daily-{day.isoformat()}")


def weekly_quests(day: datetime.date) -> List[Quest]:
    return pick_quests(WEEKLY_QUEST_GROUPS, f"kotone-weekly-{week_key(day)}")


_EMOJI_PIXMAP_CACHE: Dict[str, QPixmap] = {}


# =============================================================================
# 🎋 今日运势（神社御神签）：大吉 → 中吉 → 小吉 → 吉 → 末吉 → 凶 → 大凶
# =============================================================================

TIANGAN = "甲乙丙丁戊己庚辛壬癸"
DIZHI = "子丑寅卯辰巳午未申酉戌亥"
SHENGXIAO = "鼠牛虎兔龙蛇马羊猴鸡狗猪"
WEEKDAY_CN = "一二三四五六日"
# 每个月“节”的大致日期（小寒、立春、惊蛰……大雪），干支月从“节”那天换；个别年份会差一天
_JIE_DAY = {1: 6, 2: 4, 3: 6, 4: 5, 5: 6, 6: 6, 7: 7, 8: 8, 9: 8, 10: 8, 11: 7, 12: 7}
SHICHEN = [("子时", "23~1 点"), ("丑时", "1~3 点"), ("寅时", "3~5 点"), ("卯时", "5~7 点"),
           ("辰时", "7~9 点"), ("巳时", "9~11 点"), ("午时", "11~13 点"), ("未时", "13~15 点"),
           ("申时", "15~17 点"), ("酉时", "17~19 点"), ("戌时", "19~21 点"), ("亥时", "21~23 点")]


def _gz(i: int) -> str:
    return TIANGAN[i % 10] + DIZHI[i % 12]


def ganzhi_date(day: datetime.date) -> Tuple[str, str, str, str]:
    """返回 (年干支, 月干支, 日干支, 生肖)，年份从立春算起，比如 2026 年是丙午年（马年）。"""
    y = day.year if (day.month, day.day) >= (2, _JIE_DAY[2]) else day.year - 1
    yi = (y - 4) % 60
    m = day.month if day.day >= _JIE_DAY[day.month] else day.month - 1   # 过了这个月的“节”才算新月
    mi = (m - 2) % 12                       # 0 = 寅月（立春后）
    month = TIANGAN[((yi % 10) * 2 + 2 + mi) % 10] + DIZHI[(mi + 2) % 12]
    di = ((day - datetime.date(1900, 1, 1)).days + 10) % 60      # 1900-01-01 是甲戌日
    return _gz(yi), month, _gz(di), SHENGXIAO[yi % 12]


def cn_number(n: int) -> str:
    digits = "零一二三四五六七八九"
    if n < 10:
        return digits[n]
    if n < 20:
        return "十" + (digits[n % 10] if n % 10 else "")
    if n < 100:
        return digits[n // 10] + "十" + (digits[n % 10] if n % 10 else "")
    return "百"


@dataclass
class OmikujiLevel:
    name: str
    weight: float
    tier: str          # good / mid / bad
    color: str
    coins: int


OMIKUJI_LEVELS: List[OmikujiLevel] = [
    OmikujiLevel("大吉", 16, "good", "#D4202C", 30),
    OmikujiLevel("中吉", 18, "good", "#E0483C", 20),
    OmikujiLevel("小吉", 18, "mid", "#E8743C", 15),
    OmikujiLevel("吉", 20, "mid", "#C98A12", 12),
    OmikujiLevel("末吉", 13, "mid", "#7F9A3A", 10),
    OmikujiLevel("凶", 10, "bad", "#5B6C8F", 0),
    OmikujiLevel("大凶", 5, "bad", "#3E4A66", 0),
]
OMIKUJI_TIE_COINS = 15        # 抽到凶 / 大凶，系上签绳化解后给的“御守”金币

OMIKUJI_ADVICE: Dict[str, List[str]] = {
    "大吉": ["万事顺遂，心想事成。正是把想做的事付诸行动的好日子，但别忘了谦虚与感谢。",
            "好运如春风满面。把这份好心情分给身边的人，福气会加倍回到你身上。",
            "天时地利人和俱全。大胆迈出第一步吧，今天的你做什么都闪闪发光。"],
    "中吉": ["运势稳中有升，踏实努力就会有好结果。小小的坚持，会开出大大的花。",
            "贵人就在身边，遇到难题时不妨开口求助，会有意想不到的收获。",
            "心情明朗，适合推进计划。按部就班，今天会比昨天更好一点。"],
    "小吉": ["小确幸会悄悄降临，留意身边的小事，一杯热饮、一句问候都是好运。",
            "不必追求一步登天，一点一点往前走，好运也在一点一点累积。",
            "平稳中带着小惊喜。把今天的小目标完成，就是最棒的一天。"],
    "吉": ["平平安安就是福。保持平常心，做好眼前的事，福气自然来。",
          "运势平稳，适合整理与准备。今天打好的基础，会在之后派上大用场。",
          "不急不躁，顺其自然。多喝水、早点睡，好运就藏在规律的生活里。"],
    "末吉": ["好运在后头，现在是蓄力的时候。越到后面越顺，别着急。",
            "起步慢一点也没关系，末吉是“渐入佳境”的意思，耐心会被回报。",
            "先苦后甜。把难的事情先做完，傍晚之后运势会慢慢好起来。"],
    "凶": ["今日宜静不宜动，重要决定可以缓一缓。小心说话，温柔待人，坏运会悄悄走开。",
          "也许会遇到些小波折，但这只是提醒你放慢脚步。照顾好自己最重要。",
          "运势低谷正是向上的起点。今天少冒险、多休息，明天就会转好。"],
    "大凶": ["物极必反，大凶之后便是转机。今天谨言慎行，把能做好的小事做好就够了。",
            "抽到大凶反而难得！坏运气已经在今天用完了，接下来只会越来越好。",
            "风雨之后见彩虹。今天多一分小心、多一分耐心，你会比想象中更坚强。"],
}

# 各项运势（好 / 平 / 差 三档，各几句随机挑）
OMIKUJI_FIELDS: List[Tuple[str, Dict[str, List[str]]]] = [
    ("愿望", {"good": ["心诚则灵，会如愿以偿", "比预想的更早实现", "有贵人相助，可成"],
            "mid": ["稍晚些会实现，耐心等待", "努力一下就能达成", "一半如愿，一半还要加油"],
            "bad": ["时机未到，先放一放", "不宜强求，换个方式试试", "先打好基础，来日方长"]}),
    ("学业·工作", {"good": ["专注力满分，效率很高", "努力会被看见，有好评", "适合挑战新任务"],
               "mid": ["稳扎稳打，按计划推进", "多复习一遍会更稳妥", "和人商量会有新思路"],
               "bad": ["容易分心，记得番茄钟", "小心粗心，多检查一遍", "别熬夜赶工，明天更顺"]}),
    ("恋爱·人缘", {"good": ["桃花朵朵开，人缘超好", "心意相通，适合表达心意", "会收到温暖的问候"],
               "mid": ["细水长流，真诚最重要", "主动关心一下身边的人", "一句谢谢会拉近距离"],
               "bad": ["言多必失，温柔说话", "小误会别放心上，多沟通", "先好好爱自己"]}),
    ("健康", {"good": ["元气满满，精神很好", "身体轻盈，适合运动一下", "睡眠质量会很好"],
            "mid": ["多喝水，注意休息眼睛", "起来走走，活动筋骨", "饮食清淡些更舒服"],
            "bad": ["注意保暖，别着凉", "早点睡觉，别熬夜", "久坐伤身，记得起来动动"]}),
    ("财运", {"good": ["有意外之财，金币多多", "投入会有回报", "适合犒劳一下自己"],
            "mid": ["收支平衡，稳稳当当", "小钱也要好好规划", "货比三家会更划算"],
            "bad": ["小心冲动消费", "钱包要看好", "今天适合存钱，不宜大花"]}),
    ("失物", {"good": ["很快就能找到", "就在眼前，再看一眼", "有人会帮你找到"],
            "mid": ["在柔软的地方，比如床边沙发", "在包里或口袋里", "过两天会自己出现"],
            "bad": ["一时难找，先别着急", "放下之后反而会出现", "下次记得放回原位"]}),
    ("出行", {"good": ["一路顺风，适合出门", "会遇到好风景", "适合约朋友见面"],
            "mid": ["近处走走就好", "出门前看看天气", "早点出发更从容"],
            "bad": ["宜宅家，不宜远行", "出门多留些时间", "注意路况，慢慢走"]}),
]
OMIKUJI_GOOD = ["整理桌面", "早点睡觉", "给朋友发消息", "出门散步", "学点新东西", "喝杯热饮", "听喜欢的歌",
                "做个小计划", "晒晒太阳", "好好吃一顿", "拍张照片", "打扫房间", "读几页书", "运动十分钟",
                "对人说谢谢", "完成一项待办", "伸个懒腰", "写写日记"]
OMIKUJI_BAD = ["熬夜", "冲动购物", "拖延", "生闷气", "空腹喝咖啡", "久坐不动", "和人争吵", "乱发脾气",
               "零食吃太多", "把事情堆到明天", "边走边看手机", "钻牛角尖"]
OMIKUJI_COLORS = ["樱花粉", "圣诞红", "薄荷绿", "奶油白", "天空蓝", "琥珀金", "薰衣草紫", "暖橙色", "森林绿", "珍珠灰"]
OMIKUJI_ITEMS = ["热可可☕", "红苹果🍎", "姜饼人🍪", "小蛋糕🍰", "围巾🧣", "小铃铛🔔", "手帐本📒", "耳机🎧",
                 "暖手宝🧤", "钥匙扣🔑", "便利贴📝", "毛绒玩具🧸", "保温杯🥤", "小镜子🪞"]
OMIKUJI_DIRS = ["东", "南", "西", "北", "东南", "西南", "东北", "西北"]

OMIKUJI_DRAW_LINES: Dict[str, List[str]] = {
    "good": ["哇！是{lv}！\n今天一定超顺利✨", "{lv}耶！\n好运气要分我一半哦♡", "是{lv}！\n神明大人在保佑你呢🎋"],
    "mid": ["是{lv}~\n稳稳的小幸运♪", "{lv}！\n平平安安就是福气~", "是{lv}，慢慢来，\n好运在路上哦"],
    "bad": ["呜…是{lv}。别担心，\n把签系在签绳上\n就能化解哦！", "{lv}…没关系！\n点「系上签绳化解」，\n坏运气就留给神明啦",
            "是{lv}…不过有我在！\n我们一起把它化解掉吧🎀"],
}
OMIKUJI_TIE_LINES = [
    "签已经系好啦🎀\n坏运气留给神明大人保管，\n今天由我来守护你♡",
    "化解成功✨\n凶只是“还有上升空间”，\n接下来会越来越好！",
    "系好啦！\n听说抽到凶的人，\n运气会加倍回来哦🍀",
    "呼~坏运气飞走啦！\n给你一个小小的御守，\n今天也要平平安安♡",
]


def roll_omikuji(day: datetime.date, rng: Optional[random.Random] = None) -> dict:
    """抽一支签，返回要保存的签文内容。"""
    rng = rng or random.Random()
    idx = rng.choices(range(len(OMIKUJI_LEVELS)), weights=[lv.weight for lv in OMIKUJI_LEVELS])[0]
    lv = OMIKUJI_LEVELS[idx]
    fields = []
    for name, pools in OMIKUJI_FIELDS:
        tier = lv.tier
        if tier == "mid" and rng.random() < 0.25:
            tier = "good"              # 平签里偶尔也有一两项特别好
        elif tier == "bad" and rng.random() < 0.3:
            tier = "mid"               # 凶签也不是样样都坏
        fields.append([name, rng.choice(pools[tier])])
    hour_name, hour_range = rng.choice(SHICHEN)
    return {
        "date": day.isoformat(),
        "no": rng.randint(1, 99),
        "level": idx,
        "advice": rng.choice(OMIKUJI_ADVICE[lv.name]),
        "fields": fields,
        "good": rng.sample(OMIKUJI_GOOD, 2),
        "bad": rng.sample(OMIKUJI_BAD, 3 if lv.tier == "bad" else 2),
        "color": rng.choice(OMIKUJI_COLORS),
        "item": rng.choice(OMIKUJI_ITEMS),
        "dir": rng.choice(OMIKUJI_DIRS),
        "hour": f"{hour_name}（{hour_range}）",
        "tied": False,
    }


def emoji_pixmap(emoji: str, px: int = 128) -> QPixmap:
    """把 emoji 画成透明底图片（新零食没有手绘素材时当道具图用）。"""
    key = f"{emoji}@{px}"
    if key in _EMOJI_PIXMAP_CACHE:
        return _EMOJI_PIXMAP_CACHE[key]
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    font = QFont("Segoe UI Emoji")
    font.setPixelSize(int(px * 0.78))
    p.setFont(font)
    p.drawText(QRectF(0, 0, px, px), Qt.AlignmentFlag.AlignCenter, emoji)
    p.end()
    _EMOJI_PIXMAP_CACHE[key] = pm
    return pm


# =============================================================================
# 待办事项：数据存储与重复规则
# =============================================================================

TODO_TIME_FMT = "%Y-%m-%dT%H:%M"
REPEAT_OPTIONS: List[Tuple[str, str]] = [
    ("不重复", "none"),
    ("每天", "daily"),
    ("工作日（周一至周五）", "weekdays"),
    ("每周（同一天）", "weekly"),
]
REPEAT_TAGS = {"daily": "每天", "weekdays": "工作日", "weekly": "每周"}


def _parse_todo_time(s: Optional[str]) -> Optional[datetime.datetime]:
    if not s:
        return None
    try:
        return datetime.datetime.strptime(s, TODO_TIME_FMT)
    except (TypeError, ValueError):
        return None


def _fmt_todo_time(dt: datetime.datetime) -> str:
    return dt.strftime(TODO_TIME_FMT)


def friendly_time(dt: datetime.datetime, now: Optional[datetime.datetime] = None) -> str:
    """把时间写成「今天 15:00」「明天 09:00」「12/18(周五) 15:00」这样好读的样子。"""
    now = now or datetime.datetime.now()
    days = (dt.date() - now.date()).days
    hm = dt.strftime("%H:%M")
    if days == 0:
        return f"今天 {hm}"
    if days == 1:
        return f"明天 {hm}"
    if days == -1:
        return f"昨天 {hm}"
    return f"{dt.month}/{dt.day}({WEEKDAY_CN[dt.weekday()]}) {hm}"


def normalize_repeat_start(dt: datetime.datetime, repeat: str) -> datetime.datetime:
    """“工作日”重复的起点若落在周末，顺延到下一个周一。"""
    if repeat == "weekdays":
        while dt.weekday() >= 5:
            dt += datetime.timedelta(days=1)
    return dt


def next_occurrence(prev: datetime.datetime, repeat: str, after: datetime.datetime) -> datetime.datetime:
    """按重复规则，从 prev 往后找第一个晚于 after 的提醒时间（电脑关机多天也只会跳到下一次）。"""
    d = prev
    if d <= after:
        gap_days = (after - d).days
        if repeat == "weekly":
            d += datetime.timedelta(weeks=gap_days // 7)
        else:
            d += datetime.timedelta(days=gap_days)
    step = datetime.timedelta(days=7 if repeat == "weekly" else 1)
    guard = 0
    while d <= after or (repeat == "weekdays" and d.weekday() >= 5):
        d += step
        guard += 1
        if guard > 4000:
            break
    return d


class TodoStore:
    """
    待办列表，存为 kotone_todos.json（同样原子写入 + 备份）。
    每条：id / title / due(下次提醒时间) / repeat / status(pending|ringing) / snooze(稍后提醒时间)。
    """

    def __init__(self, path: str) -> None:
        self.path = path
        self.bak_path = path + ".bak"
        self.items: List[dict] = []
        self.load()

    def load(self) -> None:
        data = KotonePet._read_save_json(self.path)
        if data is None and os.path.isfile(self.path):
            corrupt = f"{self.path}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}"
            try:
                os.replace(self.path, corrupt)
                log.warning("待办文件损坏，已另存为 %s", corrupt)
            except Exception:
                pass
        if data is None:
            data = KotonePet._read_save_json(self.bak_path)
        items = data.get("items", []) if data else []
        self.items = [
            it for it in items
            if isinstance(it, dict) and it.get("id") and _parse_todo_time(it.get("due")) is not None
        ]

    def save(self) -> None:
        data = {"version": 1, "items": self.items}
        try:
            KotonePet._write_json_atomic(self.path, data)
            KotonePet._write_json_atomic(self.bak_path, data)
        except Exception as exc:
            log.warning("保存待办失败: %s", exc)

    def get(self, item_id: str) -> Optional[dict]:
        for it in self.items:
            if it["id"] == item_id:
                return it
        return None

    def add(self, title: str, due: datetime.datetime, repeat: str, now: Optional[datetime.datetime] = None) -> dict:
        import uuid

        now = now or datetime.datetime.now()
        due = due.replace(second=0, microsecond=0)
        if repeat != "none":
            due = normalize_repeat_start(due, repeat)
            if due <= now:
                due = next_occurrence(due, repeat, now)
        item = {
            "id": uuid.uuid4().hex[:12],
            "title": title.strip()[:80],
            "due": _fmt_todo_time(due),
            "repeat": repeat,
            "status": "pending",
            "snooze": None,
            "created": _fmt_todo_time(now),
        }
        self.items.append(item)
        self.save()
        return item

    def remove(self, item_id: str) -> None:
        self.items = [it for it in self.items if it["id"] != item_id]
        self.save()

    def complete(self, item_id: str, from_ring: bool) -> Optional[dict]:
        """
        完成一条待办：不重复的直接删掉；重复的清掉“稍后提醒”，
        若是提前在列表里点完成（不是响铃时点的），就跳过即将到来的这一次。
        """
        it = self.get(item_id)
        if it is None:
            return None
        if it["repeat"] == "none":
            self.remove(item_id)
            return it
        it["snooze"] = None
        it["status"] = "pending"
        if not from_ring:
            due = _parse_todo_time(it["due"])
            if due is not None:
                it["due"] = _fmt_todo_time(next_occurrence(due, it["repeat"], due))
        self.save()
        return it

    def snooze(self, item_id: str, minutes: int, now: Optional[datetime.datetime] = None) -> None:
        it = self.get(item_id)
        if it is None:
            return
        now = now or datetime.datetime.now()
        it["snooze"] = _fmt_todo_time((now + datetime.timedelta(minutes=minutes)).replace(second=0, microsecond=0))
        if it["repeat"] == "none":
            it["status"] = "pending"
        self.save()

    def effective_time(self, it: dict) -> datetime.datetime:
        snooze = _parse_todo_time(it.get("snooze"))
        due = _parse_todo_time(it["due"]) or datetime.datetime.max
        if snooze is not None and (it["repeat"] == "none" or snooze < due):
            return snooze
        return due

    def collect_due(self, now: Optional[datetime.datetime] = None) -> List[Tuple[dict, bool, datetime.datetime]]:
        """找出到点的待办：返回 [(条目, 是否错过超过 2 分钟, 原定时间)]，并推进重复条目的下次时间。"""
        now = now or datetime.datetime.now()
        fired: List[Tuple[dict, bool, datetime.datetime]] = []
        changed = False
        for it in self.items:
            if it.get("status") == "ringing":
                continue
            snooze = _parse_todo_time(it.get("snooze"))
            due = _parse_todo_time(it["due"])
            if due is None:
                continue
            if it["repeat"] == "none":
                when = snooze or due
                if when <= now:
                    it["status"] = "ringing"
                    it["snooze"] = None
                    fired.append((it, (now - when).total_seconds() > 120, when))
                    changed = True
            else:
                if snooze is not None and snooze <= now:
                    it["snooze"] = None
                    fired.append((it, (now - snooze).total_seconds() > 120, snooze))
                    changed = True
                if due <= now:
                    it["due"] = _fmt_todo_time(next_occurrence(due, it["repeat"], now))
                    if not any(f[0] is it for f in fired):
                        fired.append((it, (now - due).total_seconds() > 120, due))
                    changed = True
        if changed:
            self.save()
        return fired

    def ringing_items(self) -> List[dict]:
        return [it for it in self.items if it.get("status") == "ringing"]

    def sorted_items(self) -> List[dict]:
        return sorted(
            self.items,
            key=lambda it: (0 if it.get("status") == "ringing" else 1, self.effective_time(it)),
        )

    def next_upcoming(self) -> Optional[dict]:
        pending = [it for it in self.items if it.get("status") != "ringing"]
        if not pending:
            return None
        return min(pending, key=self.effective_time)


# =============================================================================
# 待办小本本窗口 & 到点提醒卡片（与状态卡片同一套圣诞配色）
# =============================================================================

TODO_UI_QSS = STATUS_CARD_QSS + """
QFrame#TodoCard {
    background-color: rgba(255, 251, 248, 250);
    border: 2px solid #E25B67;
    border-radius: 18px;
}
QLineEdit, QDateTimeEdit, QComboBox {
    border: 1px solid rgba(226, 91, 103, 130);
    border-radius: 8px;
    padding: 4px 8px;
    background: #FFFFFF;
    color: #5C282C;
    font-family: "Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI", sans-serif;
    font-size: 12px;
    min-height: 20px;
}
QLineEdit:focus, QDateTimeEdit:focus, QComboBox:focus {
    border: 1px solid #E33E4E;
}
QComboBox QAbstractItemView {
    background: #FFFFFF;
    color: #5C282C;
    selection-background-color: #FFE4E8;
    selection-color: #5C282C;
}
QPushButton#PrimaryBtn {
    border: none;
    border-radius: 10px;
    padding: 6px 14px;
    color: #FFFFFF;
    font-family: "Microsoft YaHei UI", "Noto Sans CJK SC", sans-serif;
    font-size: 12px;
    font-weight: 700;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF6B78, stop:1 #E33E4E);
}
QPushButton#PrimaryBtn:hover {
    background: #C62839;
}
QPushButton#ChipBtn, QPushButton#SecondaryBtn {
    border: none;
    border-radius: 9px;
    padding: 4px 9px;
    color: #B73240;
    font-family: "Microsoft YaHei UI", "Noto Sans CJK SC", sans-serif;
    font-size: 11px;
    font-weight: 700;
    background: rgba(226, 91, 103, 32);
}
QPushButton#SecondaryBtn {
    font-size: 12px;
    padding: 6px 12px;
}
QPushButton#ChipBtn:hover, QPushButton#SecondaryBtn:hover {
    background: #E34857;
    color: #FFFFFF;
}
QListWidget {
    border: 1px solid rgba(226, 91, 103, 100);
    border-radius: 10px;
    background: #FFFFFF;
    color: #5C282C;
    font-family: "Microsoft YaHei UI", "Noto Sans CJK SC", sans-serif;
    font-size: 12px;
    padding: 4px;
    outline: none;
}
QListWidget::item {
    padding: 6px 6px;
    border-radius: 8px;
}
QListWidget::item:selected {
    background: #FFE4E8;
    color: #5C282C;
}
QLabel#ReminderTitle {
    font-size: 16px;
    font-weight: 700;
    color: #5C282C;
}
QLabel#ErrorLbl {
    font-size: 11px;
    color: #D32F2F;
}
"""


_UI_ICON_DIR: Optional[str] = None


def _ui_arrow_icon(name: str, color: str, up: bool = False) -> str:
    """画一个圆头小箭头 PNG（2 倍分辨率，高分屏也清晰），返回给样式表用的路径。"""
    global _UI_ICON_DIR
    if _UI_ICON_DIR is None:
        _UI_ICON_DIR = os.path.join(tempfile.gettempdir(), "KotonePet_ui")
        os.makedirs(_UI_ICON_DIR, exist_ok=True)
    path = os.path.join(_UI_ICON_DIR, name)
    if not os.path.isfile(path):
        pm = QPixmap(24, 16)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(color), 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        if up:
            p.drawPolyline([QPointF(6.5, 10.5), QPointF(12.0, 5.0), QPointF(17.5, 10.5)])
        else:
            p.drawPolyline([QPointF(6.5, 5.5), QPointF(12.0, 11.0), QPointF(17.5, 5.5)])
        p.end()
        pm.save(path, "PNG")
    return path.replace("\\", "/")


def _ui_check_icon() -> str:
    global _UI_ICON_DIR
    _ui_arrow_icon("arrow_down.png", "#E0566A")   # 确保目录已建好
    path = os.path.join(_UI_ICON_DIR, "check_white.png")
    if not os.path.isfile(path):
        pm = QPixmap(32, 32)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#FFFFFF"), 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPolyline([QPointF(8.5, 16.5), QPointF(14.0, 22.0), QPointF(24.0, 10.5)])
        p.end()
        pm.save(path, "PNG")
    return path.replace("\\", "/")


def dropdown_qss() -> str:
    """下拉框 / 日期选择的“圆润版”下拉按钮：去掉方形分隔线，换成粉色圆头小箭头 + 柔和圆角高亮。"""
    arrow = _ui_arrow_icon("arrow_down.png", "#E0566A")
    arrow_hover = _ui_arrow_icon("arrow_down_hover.png", "#C62839")
    return f"""
QComboBox, QDateTimeEdit {{
    padding-right: 26px;
}}
QComboBox:hover, QDateTimeEdit:hover {{
    border: 1px solid #E8798A;
    background: #FFFBFC;
}}
QComboBox::drop-down, QDateTimeEdit::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 20px;
    height: 20px;
    right: 4px;
    border: none;
    border-radius: 10px;
    background: rgba(226, 91, 103, 22);
}}
QComboBox::drop-down:hover, QDateTimeEdit::drop-down:hover,
QComboBox::drop-down:on {{
    background: rgba(226, 91, 103, 55);
}}
QComboBox::down-arrow, QDateTimeEdit::down-arrow {{
    image: url("{arrow}");
    width: 12px;
    height: 8px;
}}
QComboBox::down-arrow:hover, QDateTimeEdit::down-arrow:hover,
QComboBox::down-arrow:on {{
    image: url("{arrow_hover}");
}}
QComboBox QAbstractItemView {{
    border: 1px solid rgba(226, 91, 103, 140);
    border-radius: 10px;
    padding: 4px;
    background: #FFFFFF;
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    min-height: 24px;
    padding: 2px 8px;
    border-radius: 7px;
}}
QComboBox QAbstractItemView::item:selected, QComboBox QAbstractItemView::item:hover {{
    background: #FFE4E8;
    color: #5C282C;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 5px;
    border: 1px solid rgba(226, 91, 103, 160);
    background: #FFFFFF;
}}
QCheckBox::indicator:hover {{
    border: 1px solid #E33E4E;
    background: #FFF0F2;
}}
QCheckBox::indicator:checked {{
    border: 1px solid #E33E4E;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #FF6B78, stop:1 #E33E4E);
    image: url("{_ui_check_icon()}");
}}
"""


def card_qss(extra: str = "") -> str:
    return TODO_UI_QSS + extra + dropdown_qss()


def _make_card_frame(owner: QWidget, object_name: str) -> Tuple[QFrame, QVBoxLayout]:
    outer = QVBoxLayout(owner)
    outer.setContentsMargins(10, 10, 10, 10)
    card = QFrame(owner)
    card.setObjectName(object_name)
    card.setStyleSheet(card_qss())
    shadow = QGraphicsDropShadowEffect(card)
    shadow.setBlurRadius(18)
    shadow.setOffset(0, 4)
    shadow.setColor(QColor(150, 35, 48, 80))
    card.setGraphicsEffect(shadow)
    outer.addWidget(card)
    lay = QVBoxLayout(card)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(8)
    return card, lay


class TodoWindow(QWidget):
    """📝 待办小本本：添加定时/重复提醒，查看、完成、删除。"""

    def __init__(self, store: TodoStore, avatar_pm: QPixmap, on_added, on_completed, on_deleted) -> None:
        super().__init__(None)
        self.store = store
        self._on_added = on_added
        self._on_completed = on_completed
        self._on_deleted = on_deleted
        self._drag_offset: Optional[QPoint] = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("Kotone 的待办小本本")

        _, lay = _make_card_frame(self, "TodoCard")

        # 标题栏（按住可拖动窗口）
        header = QHBoxLayout()
        av = QLabel()
        av.setFixedSize(34, 34)
        av.setPixmap(avatar_pm.scaled(34, 34, Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation))
        header.addWidget(av)
        title = QLabel("📝 Kotone 的待办小本本")
        title.setObjectName("TitleLbl")
        header.addWidget(title, 1)
        close_btn = QPushButton("×")
        close_btn.setObjectName("CloseBtn")
        close_btn.setFixedSize(22, 22)
        close_btn.clicked.connect(self.close)
        header.addWidget(close_btn, alignment=Qt.AlignmentFlag.AlignTop)
        lay.addLayout(header)

        # 输入：要做什么
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("要做什么？例如：开会、取快递、喝药…")
        self.title_edit.setMaxLength(80)
        self.title_edit.returnPressed.connect(self._add)
        lay.addWidget(self.title_edit)

        # 时间 + 重复 + 添加
        row = QHBoxLayout()
        row.setSpacing(6)
        self.dt_edit = QDateTimeEdit()
        self.dt_edit.setCalendarPopup(True)
        self.dt_edit.setDisplayFormat("yyyy-MM-dd  HH:mm")
        row.addWidget(self.dt_edit, 1)
        self.repeat_combo = QComboBox()
        for label, key in REPEAT_OPTIONS:
            self.repeat_combo.addItem(label, key)
        row.addWidget(self.repeat_combo)
        lay.addLayout(row)

        # 快捷时间
        chips = QHBoxLayout()
        chips.setSpacing(5)
        for label, fn in (
            ("+10分钟", lambda: self._set_relative(10)),
            ("+30分钟", lambda: self._set_relative(30)),
            ("+1小时", lambda: self._set_relative(60)),
            ("今晚 20:00", lambda: self._set_clock(0, 20, 0)),
            ("明早 9:00", lambda: self._set_clock(1, 9, 0)),
        ):
            b = QPushButton(label)
            b.setObjectName("ChipBtn")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(fn)
            chips.addWidget(b)
        chips.addStretch()
        lay.addLayout(chips)

        add_row = QHBoxLayout()
        self.error_lbl = QLabel("")
        self.error_lbl.setObjectName("ErrorLbl")
        add_row.addWidget(self.error_lbl, 1)
        add_btn = QPushButton("➕ 添加提醒")
        add_btn.setObjectName("PrimaryBtn")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self._add)
        add_row.addWidget(add_btn)
        lay.addLayout(add_row)

        # 列表
        self.list_widget = QListWidget()
        self.list_widget.setMinimumHeight(170)
        self.list_widget.itemDoubleClicked.connect(lambda _it: self._complete_selected())
        lay.addWidget(self.list_widget, 1)

        bottom = QHBoxLayout()
        self.count_lbl = QLabel("")
        self.count_lbl.setObjectName("HintLbl")
        bottom.addWidget(self.count_lbl, 1)
        done_btn = QPushButton("✓ 完成")
        done_btn.setObjectName("SecondaryBtn")
        done_btn.clicked.connect(self._complete_selected)
        del_btn = QPushButton("🗑 删除")
        del_btn.setObjectName("SecondaryBtn")
        del_btn.clicked.connect(self._delete_selected)
        bottom.addWidget(done_btn)
        bottom.addWidget(del_btn)
        lay.addLayout(bottom)

        self.setFixedWidth(410)
        self._reset_inputs()
        self.refresh()

    # --- 拖动无边框窗口 ---
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 64:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() == Qt.Key.Key_Delete and self.list_widget.hasFocus():
            self._delete_selected()
        else:
            super().keyPressEvent(event)

    # --- 输入辅助 ---
    def _set_dt(self, dt: datetime.datetime) -> None:
        self.dt_edit.setDateTime(QDateTime(QDate(dt.year, dt.month, dt.day), QTime(dt.hour, dt.minute)))

    def _set_relative(self, minutes: int) -> None:
        self._set_dt(datetime.datetime.now() + datetime.timedelta(minutes=minutes))
        self.error_lbl.setText("")

    def _set_clock(self, day_offset: int, hour: int, minute: int) -> None:
        d = datetime.date.today() + datetime.timedelta(days=day_offset)
        target = datetime.datetime(d.year, d.month, d.day, hour, minute)
        if target <= datetime.datetime.now():  # 比如晚上 9 点点“今晚 20:00”，自动改成明天
            target += datetime.timedelta(days=1)
        self._set_dt(target)
        self.error_lbl.setText("")

    def _reset_inputs(self) -> None:
        now = datetime.datetime.now()
        # 默认 30 分钟后，并取整到 5 分钟
        t = now + datetime.timedelta(minutes=30)
        t = t.replace(second=0, microsecond=0) + datetime.timedelta(minutes=(5 - t.minute % 5) % 5)
        self._set_dt(t)
        self.repeat_combo.setCurrentIndex(0)
        self.title_edit.clear()
        self.error_lbl.setText("")

    def _add(self) -> None:
        title = self.title_edit.text().strip()
        if not title:
            self.error_lbl.setText("先写下要做什么哦~")
            self.title_edit.setFocus()
            return
        due = self.dt_edit.dateTime().toPyDateTime().replace(second=0, microsecond=0)
        repeat = self.repeat_combo.currentData()
        now = datetime.datetime.now()
        if repeat == "none" and due <= now:
            self.error_lbl.setText("这个时间已经过去啦，换一个吧~")
            return
        item = self.store.add(title, due, repeat, now=now)
        self._reset_inputs()
        self.refresh()
        self.title_edit.setFocus()
        if self._on_added:
            self._on_added(item)

    def _selected_id(self) -> Optional[str]:
        it = self.list_widget.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it is not None else None

    def _complete_selected(self) -> None:
        item_id = self._selected_id()
        if item_id is None:
            self.error_lbl.setText("先在列表里选中一条哦~")
            return
        item = self.store.complete(item_id, from_ring=False)
        self.refresh()
        if item is not None and self._on_completed:
            self._on_completed(item)

    def _delete_selected(self) -> None:
        item_id = self._selected_id()
        if item_id is None:
            self.error_lbl.setText("先在列表里选中一条哦~")
            return
        self.store.remove(item_id)
        self.refresh()
        if self._on_deleted:
            self._on_deleted(item_id)

    def refresh(self) -> None:
        keep = self._selected_id()
        self.list_widget.clear()
        now = datetime.datetime.now()
        items = self.store.sorted_items()
        for it in items:
            if it.get("status") == "ringing":
                icon, when = "🔔", "到时间啦"
            elif it.get("snooze") and self.store.effective_time(it) == _parse_todo_time(it.get("snooze")):
                icon, when = "💤", "稍后 " + friendly_time(self.store.effective_time(it), now)
            else:
                icon, when = "⏰", friendly_time(self.store.effective_time(it), now)
            tag = REPEAT_TAGS.get(it["repeat"], "")
            text = f"{icon} {when}   {it['title']}" + (f"   🔁{tag}" if tag else "")
            row = QListWidgetItem(text)
            row.setData(Qt.ItemDataRole.UserRole, it["id"])
            self.list_widget.addItem(row)
            if it["id"] == keep:
                self.list_widget.setCurrentItem(row)
        if items:
            self.count_lbl.setText(f"共 {len(items)} 项 · 双击或选中后点“完成”")
        else:
            self.count_lbl.setText("还没有待办，写一条试试吧♪")

    def open_at(self, x: int, y: int) -> None:
        self.refresh()
        self.adjustSize()
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()
        self.title_edit.setFocus()


class ReminderCard(QWidget):
    """到点时在桌宠旁弹出的提醒卡片：必须点“完成”或“稍后提醒”才会消失，不会一闪而过错过。"""

    def __init__(self, avatar_pm: QPixmap, on_done, on_snooze) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        # 弹出时不抢键盘焦点，避免打断正在打字
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._on_done = on_done
        self._on_snooze = on_snooze

        _, lay = _make_card_frame(self, "TodoCard")
        header = QHBoxLayout()
        av = QLabel()
        av.setFixedSize(36, 36)
        av.setPixmap(avatar_pm.scaled(36, 36, Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation))
        header.addWidget(av)
        self.head_lbl = QLabel("⏰ 到时间啦！")
        self.head_lbl.setObjectName("TitleLbl")
        header.addWidget(self.head_lbl, 1)
        lay.addLayout(header)

        self.title_lbl = QLabel("")
        self.title_lbl.setObjectName("ReminderTitle")
        self.title_lbl.setWordWrap(True)
        lay.addWidget(self.title_lbl)

        self.sub_lbl = QLabel("")
        self.sub_lbl.setObjectName("HintLbl")
        self.sub_lbl.setWordWrap(True)
        lay.addWidget(self.sub_lbl)

        btns = QHBoxLayout()
        done_btn = QPushButton("✓ 完成了")
        done_btn.setObjectName("PrimaryBtn")
        done_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        done_btn.clicked.connect(lambda: self._on_done())
        snooze_btn = QPushButton("⏰ 10 分钟后再提醒")
        snooze_btn.setObjectName("SecondaryBtn")
        snooze_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        snooze_btn.clicked.connect(lambda: self._on_snooze())
        btns.addWidget(done_btn)
        btns.addWidget(snooze_btn)
        lay.addLayout(btns)

        self.queue_lbl = QLabel("")
        self.queue_lbl.setObjectName("HintLbl")
        lay.addWidget(self.queue_lbl)
        self.setFixedWidth(300)

    def show_reminder(self, entry: dict, remaining: int) -> None:
        self.title_lbl.setText(entry["title"])
        parts = []
        if entry.get("missed"):
            self.head_lbl.setText("⏰ 刚才错过了一个提醒！")
            parts.append(f"原定 {entry['when_text']}")
        else:
            self.head_lbl.setText("⏰ 到时间啦！")
            parts.append(entry["when_text"])
        tag = REPEAT_TAGS.get(entry.get("repeat", "none"))
        if tag:
            parts.append(f"🔁 {tag}重复")
        self.sub_lbl.setText(" · ".join(parts))
        self.queue_lbl.setText(f"后面还有 {remaining} 条提醒" if remaining > 0 else "")
        self.queue_lbl.setVisible(remaining > 0)
        self.adjustSize()


# =============================================================================
# 首次见面（称呼 + 生日）对话框 & ⚙️ 设置面板
# =============================================================================

SETTINGS_EXTRA_QSS = """
QCheckBox {
    color: #5C282C;
    font-family: "Microsoft YaHei UI", "Noto Sans CJK SC", sans-serif;
    font-size: 12px;
    spacing: 6px;
}
QSpinBox, QTimeEdit, QKeySequenceEdit {
    border: 1px solid rgba(226, 91, 103, 130);
    border-radius: 8px;
    padding: 3px 6px;
    background: #FFFFFF;
    color: #5C282C;
    font-family: "Microsoft YaHei UI", "Noto Sans CJK SC", sans-serif;
    font-size: 12px;
    min-height: 20px;
}
QLabel#SectionLbl {
    font-size: 12px;
    font-weight: 700;
    color: #C62839;
    padding-top: 4px;
}
QLabel#FieldLbl {
    font-size: 12px;
    color: #6B3136;
}
QLabel#BigHello {
    font-size: 15px;
    font-weight: 700;
    color: #5C282C;
}
"""


class _DraggableCard(QWidget):
    """无边框卡片窗口：按住顶部标题区域可以拖动。"""

    def __init__(self) -> None:
        super().__init__(None)
        self._drag_offset: Optional[QPoint] = None
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 64:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


def _card_header(lay: QVBoxLayout, avatar_pm: QPixmap, title: str, on_close=None) -> QLabel:
    header = QHBoxLayout()
    av = QLabel()
    av.setFixedSize(34, 34)
    av.setPixmap(avatar_pm.scaled(34, 34, Qt.AspectRatioMode.KeepAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation))
    header.addWidget(av)
    title_lbl = QLabel(title)
    title_lbl.setObjectName("TitleLbl")
    header.addWidget(title_lbl, 1)
    if on_close is not None:
        close_btn = QPushButton("×")
        close_btn.setObjectName("CloseBtn")
        close_btn.setFixedSize(22, 22)
        close_btn.clicked.connect(on_close)
        header.addWidget(close_btn, alignment=Qt.AlignmentFlag.AlignTop)
    lay.addLayout(header)
    return title_lbl


class BirthdayPicker(QWidget):
    """生日选择：月 + 日两个下拉框，“--”表示不设置。"""

    def __init__(self, birthday: str = "") -> None:
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.month = QComboBox()
        self.month.addItem("--", 0)
        for mm in range(1, 13):
            self.month.addItem(f"{mm} 月", mm)
        self.day = QComboBox()
        row.addWidget(self.month)
        row.addWidget(self.day)
        row.addStretch()
        self.month.currentIndexChanged.connect(self._refill_days)
        self._refill_days()
        self.set_value(birthday)

    def _refill_days(self) -> None:
        keep = self.day.currentData()
        mm = self.month.currentData() or 0
        n = {2: 29, 4: 30, 6: 30, 9: 30, 11: 30}.get(mm, 31)
        self.day.blockSignals(True)
        self.day.clear()
        self.day.addItem("--", 0)
        for dd in range(1, n + 1):
            self.day.addItem(f"{dd} 日", dd)
        idx = self.day.findData(keep) if keep else 0
        self.day.setCurrentIndex(max(0, idx))
        self.day.blockSignals(False)

    def set_value(self, birthday: str) -> None:
        bd = parse_birthday(birthday)
        mm, dd = bd if bd else (0, 0)
        self.month.setCurrentIndex(max(0, self.month.findData(mm)))
        self._refill_days()
        self.day.setCurrentIndex(max(0, self.day.findData(dd)))

    def value(self) -> Optional[str]:
        """返回 "MM-DD"；都没选返回 ""；只选了一半返回 None（视为没填完整）。"""
        mm, dd = self.month.currentData() or 0, self.day.currentData() or 0
        if not mm and not dd:
            return ""
        if not mm or not dd:
            return None
        return f"{mm:02d}-{dd:02d}"


class WelcomeDialog(_DraggableCard):
    """第一次见面时问称呼和生日；之后也用它来改称呼。"""

    def __init__(self, avatar_pm: QPixmap, name: str, birthday: str, first_time: bool, on_save, on_later) -> None:
        super().__init__()
        self._on_save = on_save
        self._on_later = on_later
        self.setWindowTitle("Kotone")
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS))
        _card_header(lay, avatar_pm, "🎀 初次见面！" if first_time else "✏️ 修改称呼和生日",
                     None if first_time else self._later)

        hello = QLabel("我是 Kotone，以后就请多多关照啦♡\n我该怎么称呼你呢？" if first_time
                       else "想让我换个称呼叫你吗？")
        hello.setObjectName("BigHello")
        hello.setWordWrap(True)
        lay.addWidget(hello)

        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText("比如：小明、阿杰、学姐…")
        self.name_edit.setMaxLength(12)
        self.name_edit.returnPressed.connect(self._save)
        lay.addWidget(self.name_edit)

        bd_lbl = QLabel("🎂 你的生日（可以不填，填了那天会有惊喜哦）")
        bd_lbl.setObjectName("FieldLbl")
        lay.addWidget(bd_lbl)
        self.birthday = BirthdayPicker(birthday)
        lay.addWidget(self.birthday)

        self.error_lbl = QLabel("")
        self.error_lbl.setObjectName("ErrorLbl")
        lay.addWidget(self.error_lbl)

        btns = QHBoxLayout()
        later = QPushButton("以后再说" if first_time else "取消")
        later.setObjectName("SecondaryBtn")
        later.clicked.connect(self._later)
        ok = QPushButton("就这么叫你啦♡" if first_time else "保存")
        ok.setObjectName("PrimaryBtn")
        ok.setCursor(Qt.CursorShape.PointingHandCursor)
        ok.clicked.connect(self._save)
        btns.addStretch()
        btns.addWidget(later)
        btns.addWidget(ok)
        lay.addLayout(btns)
        self.setFixedWidth(330)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._later()
        else:
            super().keyPressEvent(event)

    def _save(self) -> None:
        name = clean_user_name(self.name_edit.text())
        if not name:
            self.error_lbl.setText("写一个称呼吧~（不想填可以点“以后再说”）")
            self.name_edit.setFocus()
            return
        bd = self.birthday.value()
        if bd is None:
            self.error_lbl.setText("生日要选完整的月和日哦~（或者都选 --）")
            return
        self.close()
        self._on_save(name, bd)

    def _later(self) -> None:
        self.close()
        if self._on_later:
            self._on_later()

    def open_at(self, x: int, y: int) -> None:
        self.adjustSize()
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()
        self.name_edit.setFocus()
        self.name_edit.selectAll()


CHATTER_LEVELS: List[Tuple[str, str, Optional[Tuple[float, float]]]] = [
    ("关闭（不主动说话）", "off", None),
    ("少（约半分钟一句）", "low", (25.0, 45.0)),
    ("正常", "normal", (11.0, 20.0)),
    ("多（话痨模式）", "high", (6.0, 12.0)),
]
INTERVAL_CHOICES = [("关闭", 0), ("每 30 分钟", 30), ("每 45 分钟", 45), ("每 60 分钟", 60), ("每 90 分钟", 90)]


class SettingsWindow(_DraggableCard):
    """⚙️ 设置：把称呼、番茄钟、提醒、勿扰、闲聊、快捷键等集中在一起。"""

    def __init__(self, avatar_pm: QPixmap, values: dict, on_save) -> None:
        super().__init__()
        self._on_save = on_save
        self.setWindowTitle("Kotone 设置")
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS))
        _card_header(lay, avatar_pm, "⚙️ Kotone 的设置", self.close)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)
        lay.addLayout(grid)
        row = 0

        def section(title: str) -> None:
            nonlocal row
            lbl = QLabel(title)
            lbl.setObjectName("SectionLbl")
            grid.addWidget(lbl, row, 0, 1, 2)
            row += 1

        def field(label: str, widget) -> None:
            nonlocal row
            lbl = QLabel(label)
            lbl.setObjectName("FieldLbl")
            grid.addWidget(lbl, row, 0)
            grid.addWidget(widget, row, 1)
            row += 1

        def combo(options, current):
            c = QComboBox()
            for text, val, *_ in options:
                c.addItem(text, val)
            c.setCurrentIndex(max(0, c.findData(current)))
            return c

        def time_combo(hhmm: str) -> QComboBox:
            """半小时一档的时间下拉框（比带上下小箭头的输入框好点，也和其他选项风格统一）。"""
            c = QComboBox()
            for i in range(48):
                t = f"{i // 2:02d}:{(i % 2) * 30:02d}"
                c.addItem(t, t)
            if c.findData(hhmm) < 0:
                c.addItem(hhmm, hhmm)
            c.setCurrentIndex(c.findData(hhmm))
            c.setMaxVisibleItems(12)
            return c

        def minutes_combo(choices, current: int) -> QComboBox:
            c = QComboBox()
            vals = sorted(set(choices) | {current})
            for v in vals:
                c.addItem(f"{v} 分钟", v)
            c.setCurrentIndex(c.findData(current))
            return c

        section("👤 称呼与生日")
        self.name_edit = QLineEdit(values.get("user_name", ""))
        self.name_edit.setPlaceholderText("她会这样叫你")
        self.name_edit.setMaxLength(12)
        field("称呼", self.name_edit)
        self.birthday = BirthdayPicker(values.get("birthday", ""))
        field("生日", self.birthday)

        section("🍅 番茄钟")
        self.focus_combo = minutes_combo((15, 20, 25, 30, 35, 40, 45, 50, 60, 75, 90), int(values.get("pomo_focus_min", 25)))
        field("专注时长", self.focus_combo)
        self.break_combo = minutes_combo((3, 5, 10, 15, 20, 30), int(values.get("pomo_break_min", 5)))
        field("休息时长", self.break_combo)

        section("💧 健康提醒")
        self.water_combo = combo(INTERVAL_CHOICES, int(values.get("water_interval_min", 45)))
        field("喝水提醒", self.water_combo)
        self.sit_combo = combo(INTERVAL_CHOICES, int(values.get("sit_interval_min", 60)))
        field("久坐提醒", self.sit_combo)

        section("🌙 勿扰时段（不闲聊、不提醒喝水久坐，待办照常提醒）")
        self.quiet_check = QCheckBox("开启勿扰时段")
        self.quiet_check.setChecked(bool(values.get("quiet_enabled", False)))
        grid.addWidget(self.quiet_check, row, 0, 1, 2)
        row += 1
        quiet_row = QWidget()
        qr = QHBoxLayout(quiet_row)
        qr.setContentsMargins(0, 0, 0, 0)
        self.quiet_start = time_combo(values.get("quiet_start", "22:00"))
        self.quiet_end = time_combo(values.get("quiet_end", "08:00"))
        to_lbl = QLabel("到")
        to_lbl.setObjectName("FieldLbl")
        qr.addWidget(self.quiet_start)
        qr.addWidget(to_lbl)
        qr.addWidget(self.quiet_end)
        qr.addStretch()
        field("时间段", quiet_row)

        section("💬 闲聊")
        self.chatter_combo = combo(CHATTER_LEVELS, values.get("chatter_level", "normal"))
        field("说话频率", self.chatter_combo)

        section("⌨️ 全局快捷键（在任何程序里都能用）")
        self.hotkey_check = QCheckBox("启用快捷键")
        self.hotkey_check.setChecked(bool(values.get("hotkeys_enabled", True)))
        grid.addWidget(self.hotkey_check, row, 0, 1, 2)
        row += 1
        self.hk_toggle = QKeySequenceEdit(QKeySequence(values.get("hotkey_toggle", DEFAULT_HOTKEY_TOGGLE)))
        self.hk_toggle.setMaximumSequenceLength(1)
        field("显示 / 隐藏", self.hk_toggle)
        self.hk_todo = QKeySequenceEdit(QKeySequence(values.get("hotkey_todo", DEFAULT_HOTKEY_TODO)))
        self.hk_todo.setMaximumSequenceLength(1)
        field("打开待办", self.hk_todo)
        hk_hint = QLabel("点一下输入框，再按下想要的组合键（需要带 Ctrl / Alt / Win）"
                         + ("" if sys.platform == "win32" else "\nLinux 下全局快捷键由后台监听实现，右键菜单/设置里修改后立即生效"))
        hk_hint.setObjectName("HintLbl")
        hk_hint.setWordWrap(True)
        grid.addWidget(hk_hint, row, 0, 1, 2)
        row += 1

        section("🖥️ 其他")
        self.fs_check = QCheckBox("全屏看视频 / 玩游戏时自动隐藏")
        self.fs_check.setChecked(bool(values.get("auto_hide_fullscreen", True)))
        grid.addWidget(self.fs_check, row, 0, 1, 2)
        row += 1
        self.auto_check = QCheckBox("开机自动启动")
        self.auto_check.setChecked(bool(values.get("autostart", False)))
        grid.addWidget(self.auto_check, row, 0, 1, 2)
        row += 1
        if IS_LINUX:
            tray_hint = QLabel("Linux 提示：系统托盘需要 GNOME 的 AppIndicator 扩展；"
                               "没有托盘时用右键菜单或快捷键（Ctrl+Alt+K / Ctrl+Alt+D）")
            tray_hint.setObjectName("HintLbl")
            tray_hint.setWordWrap(True)
            grid.addWidget(tray_hint, row, 0, 1, 2)
            row += 1

        self.error_lbl = QLabel("")
        self.error_lbl.setObjectName("ErrorLbl")
        self.error_lbl.setWordWrap(True)
        lay.addWidget(self.error_lbl)

        btns = QHBoxLayout()
        cancel = QPushButton("取消")
        cancel.setObjectName("SecondaryBtn")
        cancel.clicked.connect(self.close)
        ok = QPushButton("保存设置")
        ok.setObjectName("PrimaryBtn")
        ok.setCursor(Qt.CursorShape.PointingHandCursor)
        ok.clicked.connect(self._save)
        btns.addStretch()
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)
        self.setFixedWidth(400)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and not (self.hk_toggle.hasFocus() or self.hk_todo.hasFocus()):
            self.close()
        else:
            super().keyPressEvent(event)

    @staticmethod
    def _seq_text(edit: QKeySequenceEdit) -> str:
        return edit.keySequence().toString(QKeySequence.SequenceFormat.PortableText)

    def collect(self) -> Tuple[Optional[dict], str]:
        """读出界面上的设置；有问题时返回 (None, 错误说明)。"""
        bd = self.birthday.value()
        if bd is None:
            return None, "生日要选完整的月和日（或者都选 --）"
        hk_toggle = self._seq_text(self.hk_toggle)
        hk_todo = self._seq_text(self.hk_todo)
        if self.hotkey_check.isChecked():
            for label, seq in (("显示 / 隐藏", hk_toggle), ("打开待办", hk_todo)):
                if parse_hotkey(seq) is None:
                    return None, f"“{label}”的快捷键“{seq or '空'}”不能用：要带 Ctrl / Alt / Win，再加一个字母、数字或 F1~F24"
                if IS_LINUX and _linux is not None and not _linux.hotkey_supported_by_poller(seq):
                    return None, (f"“{label}”的快捷键“{seq}”在 Linux 下不支持："
                                  "需要 Ctrl / Alt / Windows（Super）之一，再加字母、数字或 F1~F24")
            if hk_toggle == hk_todo:
                return None, "两个快捷键不能一样哦"
        return {
            "user_name": clean_user_name(self.name_edit.text()),
            "birthday": bd,
            "pomo_focus_min": self.focus_combo.currentData(),
            "pomo_break_min": self.break_combo.currentData(),
            "water_interval_min": self.water_combo.currentData(),
            "sit_interval_min": self.sit_combo.currentData(),
            "quiet_enabled": self.quiet_check.isChecked(),
            "quiet_start": self.quiet_start.currentData(),
            "quiet_end": self.quiet_end.currentData(),
            "chatter_level": self.chatter_combo.currentData(),
            "hotkeys_enabled": self.hotkey_check.isChecked(),
            "hotkey_toggle": hk_toggle,
            "hotkey_todo": hk_todo,
            "auto_hide_fullscreen": self.fs_check.isChecked(),
            "autostart": self.auto_check.isChecked(),
        }, ""

    def _save(self) -> None:
        values, err = self.collect()
        if values is None:
            self.error_lbl.setText(err)
            return
        problems = self._on_save(values)
        if problems:
            self.error_lbl.setText("其他设置已保存，但是：" + "；".join(problems))
        else:
            self.close()

    def open_at(self, x: int, y: int) -> None:
        self.adjustSize()
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()


# =============================================================================
# 🏅 解锁成就小卡片 / 徽章墙 / 📈 每周小结
# =============================================================================

BADGE_QSS = """
QFrame#BadgeOn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFF6F7, stop:1 #FFE4E8);
    border: 1.5px solid #E8798A;
    border-radius: 12px;
}
QFrame#BadgeOff {
    background: #FAF6F5;
    border: 1px dashed rgba(160, 120, 120, 110);
    border-radius: 12px;
}
QLabel#BadgeIcon { font-family: "Segoe UI Emoji"; font-size: 26px; background: transparent; }
QLabel#BadgeName { font-size: 12px; font-weight: 700; color: #5C282C; background: transparent; }
QLabel#BadgeNameOff { font-size: 12px; font-weight: 700; color: #9A8585; background: transparent; }
QLabel#BadgeDesc { font-size: 10px; color: #8A5A5F; background: transparent; }
QLabel#BadgeDate { font-size: 10px; color: #C62839; background: transparent; }
QProgressBar#BadgeBar {
    border: none; border-radius: 3px; background: #EFE3E3; max-height: 6px; min-height: 6px;
}
QProgressBar#BadgeBar::chunk { border-radius: 3px; background: #F08C9B; }
QLabel#WeekBig { font-size: 13px; color: #5C282C; }
QPushButton#TabOn, QPushButton#TabOff {
    border-radius: 10px; padding: 4px 14px; font-family: "Microsoft YaHei UI", "Noto Sans CJK SC"; font-size: 12px; font-weight: 700;
}
QPushButton#TabOn { background: #E34857; color: #FFFFFF; border: none; }
QPushButton#TabOff { background: rgba(226, 91, 103, 30); color: #B73240; border: none; }
QPushButton#TabOff:hover { background: rgba(226, 91, 103, 70); }
"""


class AchievementToast(QWidget):
    """解锁成就时在桌宠旁弹出的小卡片，几秒后自动消失；点一下打开徽章墙。"""

    def __init__(self, on_click) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._on_click = on_click
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS + BADGE_QSS))
        row = QHBoxLayout()
        self.icon = QLabel("🏅")
        self.icon.setObjectName("BadgeIcon")
        self.icon.setFixedWidth(42)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.icon)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.head = QLabel("🏅 解锁成就！")
        self.head.setObjectName("SectionLbl")
        self.name = QLabel("")
        self.name.setObjectName("BigHello")
        self.desc = QLabel("")
        self.desc.setObjectName("HintLbl")
        self.desc.setWordWrap(True)
        for w in (self.head, self.name, self.desc):
            col.addWidget(w)
        row.addLayout(col, 1)
        lay.addLayout(row)
        self.setFixedWidth(290)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def show_text(self, icon: str, head: str, name: str, desc: str, x_y, ms: int = 4500) -> None:
        self.icon.setText(icon)
        self.head.setText(head)
        self.name.setText(name)
        self.desc.setText(desc)
        self.adjustSize()
        self.move(*x_y(self.width(), self.height()))
        self.show()
        self.raise_()
        self._hide_timer.start(ms)

    def mousePressEvent(self, event) -> None:
        self.hide()
        if self._on_click:
            self._on_click()


class AchievementsWindow(_DraggableCard):
    """🏅 徽章墙：已解锁的亮着，没解锁的显示进度；隐藏成就解锁前只是一个 ❓。"""

    COLS = 3

    def __init__(self, avatar_pm: QPixmap) -> None:
        super().__init__()
        self.setWindowTitle("Kotone 成就徽章")
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS + BADGE_QSS + """
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
QScrollBar:vertical { width: 8px; background: transparent; margin: 2px; }
QScrollBar::handle:vertical { background: rgba(226, 91, 103, 110); border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""))
        self.title = _card_header(lay, avatar_pm, "🏅 成就徽章", self.close)
        self.summary = QLabel("")
        self.summary.setObjectName("FieldLbl")
        lay.addWidget(self.summary)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(8)
        self.grid.setContentsMargins(0, 0, 4, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.grid_host)
        lay.addWidget(scroll, 1)
        self.setFixedWidth(470)

    def refresh(self, pet: "KotonePet") -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        unlocked = pet.achievements
        n_on = sum(1 for a in ACHIEVEMENTS if a.id in unlocked)
        n_hidden_on = sum(1 for a in ACHIEVEMENTS if a.hidden and a.id in unlocked)
        n_hidden = sum(1 for a in ACHIEVEMENTS if a.hidden)
        self.summary.setText(f"已解锁 {n_on} / {len(ACHIEVEMENTS)}　·　隐藏成就 {n_hidden_on} / {n_hidden}")
        # 已解锁的排前面，其次普通未解锁，隐藏未解锁放最后
        order = sorted(ACHIEVEMENTS, key=lambda a: (a.id not in unlocked, a.hidden and a.id not in unlocked))
        for i, a in enumerate(order):
            self.grid.addWidget(self._tile(a, pet), i // self.COLS, i % self.COLS)

    def _tile(self, a: Achievement, pet: "KotonePet") -> QFrame:
        on = a.id in pet.achievements
        secret = a.hidden and not on
        tile = QFrame()
        tile.setObjectName("BadgeOn" if on else "BadgeOff")
        tile.setFixedSize(126, 120)   # 3 列 + 间距 + 滚动条正好放得下
        v = QVBoxLayout(tile)
        v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(2)
        icon = QLabel("❓" if secret else a.icon)
        icon.setObjectName("BadgeIcon")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if not on:
            eff = QGraphicsOpacityEffect(icon)
            eff.setOpacity(0.35)
            icon.setGraphicsEffect(eff)
        v.addWidget(icon)
        name = QLabel("隐藏成就" if secret else a.name)
        name.setObjectName("BadgeName" if on else "BadgeNameOff")
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(name)
        desc = QLabel("继续和她相处，也许会发现…" if secret else a.desc)
        desc.setObjectName("BadgeDesc")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setWordWrap(True)
        v.addWidget(desc)
        if on:
            d = pet.achievements[a.id]
            date = QLabel(("🌟 " if a.hidden else "✔ ") + f"{d[5:].replace('-', '/')} 达成")
            date.setObjectName("BadgeDate")
            date.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(date)
        elif not secret and a.goal > 1:
            cur = min(a.goal, int(a.value(pet)))
            bar = QProgressBar()
            bar.setObjectName("BadgeBar")
            bar.setRange(0, a.goal)
            bar.setValue(cur)
            bar.setTextVisible(False)
            v.addWidget(bar)
            prog = QLabel(f"{cur} / {a.goal}")
            prog.setObjectName("BadgeDesc")
            prog.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(prog)
        v.addStretch()
        tile.setToolTip(f"{a.name}：{a.desc}" if not secret else "隐藏成就：解锁后才知道是什么")
        return tile

    def open_at(self, x: int, y: int, max_h: int) -> None:
        self.setFixedHeight(min(max_h, 560))
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()


class FocusChart(QWidget):
    """一周 7 天的专注柱状图：柱子是专注时长，上面标番茄钟个数，下面标完成的待办。"""

    def __init__(self, width: int = 312) -> None:
        super().__init__()
        self.setFixedSize(width, 162)
        self.days: List[Tuple[datetime.date, float, int, int]] = []
        self.today = datetime.date.today()

    def set_days(self, days: List[Tuple[datetime.date, float, int, int]], today: datetime.date) -> None:
        self.days = list(days)
        self.today = today
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        top, bottom = 34.0, 34.0      # 顶上留出标题行 + 最高那根柱子的数字，两者不重叠
        plot_h = h - top - bottom
        text_c = QColor(theme_hex("#7A2832", "text"))
        soft_c = QColor(theme_hex("#9A555C", "text"))
        grid_c = QColor(theme_hex("#F3D9DC"))
        bar_c = QColor(theme_hex("#F29AA6"))
        today_c = QColor(theme_hex("#E33E4E"))
        green = QColor("#2E9D5B") if not UI_THEME["dark"] else QColor("#7CD6A0")
        if not self.days:
            p.end()
            return
        maxv = max(30.0, max(d[1] for d in self.days))
        # 网格线：0 和最大值的一半
        p.setPen(QPen(grid_c, 1, Qt.PenStyle.DashLine))
        for frac in (0.5, 1.0):
            y = top + plot_h * (1 - frac)
            p.drawLine(QPointF(4, y), QPointF(w - 4, y))
        f = p.font()
        f.setFamily("Microsoft YaHei UI")
        if sys.platform != "win32":
            f.setFamilies(["Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI"])
        f.setPixelSize(10)
        p.setFont(f)
        p.setPen(soft_c)
        p.drawText(QRectF(4, 0, w - 8, 14), Qt.AlignmentFlag.AlignLeft, "专注时长（分钟）")
        p.drawText(QRectF(4, 0, w - 8, 14), Qt.AlignmentFlag.AlignRight, f"最高 {format_minutes(maxv)}")
        slot = (w - 8) / 7.0
        bw = min(24.0, slot * 0.55)
        for i, (d, mins, pomos, todos) in enumerate(self.days):
            cx = 4 + slot * (i + 0.5)
            bh = plot_h * (mins / maxv) if mins > 0 else 0.0
            y0 = top + plot_h
            if bh > 0:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(today_c if d == self.today else bar_c)
                p.drawRoundedRect(QRectF(cx - bw / 2, y0 - max(3.0, bh), bw, max(3.0, bh)), 5, 5)
                p.setPen(text_c)
                lbl = f"{int(round(mins))}" if mins < 600 else f"{mins / 60:.0f}h"
                p.drawText(QRectF(cx - slot / 2, y0 - max(3.0, bh) - 15, slot, 14), Qt.AlignmentFlag.AlignCenter, lbl)
            else:
                p.setPen(QPen(grid_c, 2))
                p.drawLine(QPointF(cx - bw / 2, y0), QPointF(cx + bw / 2, y0))
            f.setBold(d == self.today)
            p.setFont(f)
            p.setPen(today_c if d == self.today else text_c)
            wd = "一二三四五六日"[d.weekday()]
            p.drawText(QRectF(cx - slot / 2, y0 + 3, slot, 14), Qt.AlignmentFlag.AlignCenter,
                       "今天" if d == self.today else f"周{wd}")
            f.setBold(False)
            p.setFont(f)
            marks = []
            if pomos:
                marks.append(f"🍅{pomos}")
            if todos:
                marks.append(f"✓{todos}")
            if marks:
                p.setPen(green if not pomos else text_c)
                p.drawText(QRectF(cx - slot / 2, y0 + 17, slot, 14), Qt.AlignmentFlag.AlignCenter, " ".join(marks))
        p.end()


class WeeklySummaryWindow(_DraggableCard):
    """📈 每周小结：本周 / 上周切换，和再上一周对比涨跌。"""

    ROWS = [
        ("⏳", "一起度过", "minutes"),
        ("📅", "签到", "checkin"),
        ("👆", "摸摸戳戳", "pokes"),
        ("🍪", "投喂", "feeds"),
        ("🎮", "陪她玩", "plays"),
        ("✅", "完成待办", "todos_done"),
        ("🍅", "番茄钟", "pomodoros"),
        ("🏅", "新成就", "achievements"),
    ]

    BODY_W = 312

    def __init__(self, avatar_pm: QPixmap, get_week, get_days=None, get_streak=None) -> None:
        super().__init__()
        self._get_week = get_week   # (offset) -> (start_date, stats, prev_stats, comment)
        self._get_days = get_days   # (start_date) -> [(日期, 专注分钟, 番茄钟, 完成待办)] × 7
        self._get_streak = get_streak
        self.setWindowTitle("Kotone 每周小结")
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS + BADGE_QSS))
        _card_header(lay, avatar_pm, "📈 每周小结", self.close)
        tabs = QHBoxLayout()
        self.btn_this = QPushButton("本周")
        self.btn_last = QPushButton("上周")
        for b, off in ((self.btn_this, 0), (self.btn_last, -1)):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, o=off: self.show_week(o))
            tabs.addWidget(b)
        tabs.addStretch()
        lay.addLayout(tabs)
        self.body = QLabel("")
        self.body.setTextFormat(Qt.TextFormat.RichText)
        self.body.setWordWrap(True)
        self.body.setFixedWidth(self.BODY_W)
        lay.addWidget(self.body)
        self.focus_title = QLabel("📊 专注统计")
        self.focus_title.setObjectName("SectionLbl")
        self.chart = FocusChart(self.BODY_W)
        self.focus_lbl = QLabel("")
        self.focus_lbl.setObjectName("HintLbl")
        self.focus_lbl.setWordWrap(True)
        self.focus_lbl.setFixedWidth(self.BODY_W)
        for w in (self.focus_title, self.chart, self.focus_lbl):
            lay.addWidget(w)
            w.setVisible(get_days is not None)
        btns = QHBoxLayout()
        btns.addStretch()
        ok = QPushButton("好哒♪")
        ok.setObjectName("PrimaryBtn")
        ok.clicked.connect(self.close)
        btns.addWidget(ok)
        lay.addLayout(btns)
        self.setFixedWidth(self.BODY_W + 48)
        self.offset = 0

    def show_week(self, offset: int) -> None:
        self.offset = offset
        self.btn_this.setObjectName("TabOn" if offset == 0 else "TabOff")
        self.btn_last.setObjectName("TabOn" if offset == -1 else "TabOff")
        for b in (self.btn_this, self.btn_last):
            b.style().unpolish(b)
            b.style().polish(b)
        start, w, prev, comment = self._get_week(offset)
        end = start + datetime.timedelta(days=6)
        rows = []
        for icon, label, key in self.ROWS:
            val = w[key]
            text = format_minutes(val) if key == "minutes" else (
                f"{int(val)} 天" if key == "checkin" else f"{int(val)} 个" if key in ("pomodoros", "achievements")
                else f"{int(val)} 次" if key in ("pokes", "feeds", "plays") else f"{int(val)} 项")
            diff = val - prev[key]
            if key == "minutes":
                diff = round(diff)
            arrow = ""
            if prev[key] > 0 or val > 0:
                if diff > 0:
                    arrow = f"<span style='color:#2E7D32'>↑{format_minutes(diff) if key == 'minutes' else int(diff)}</span>"
                elif diff < 0:
                    arrow = f"<span style='color:#9A8585'>↓{format_minutes(-diff) if key == 'minutes' else int(-diff)}</span>"
            extra = f"（专注 {format_minutes(w['focus_min'])}）" if key == "pomodoros" and w["focus_min"] else ""
            rows.append(
                f"<tr><td style='padding:3px 6px 3px 0'>{icon} {label}</td>"
                f"<td style='padding:3px 6px; font-weight:700'>{text}{extra}</td>"
                f"<td style='padding:3px 0; font-size:11px'>{arrow}</td></tr>"
            )
        title = "本周" if offset == 0 else "上周"
        self.body.setText(
            f"<div style='font-family:\"Microsoft YaHei UI\"; font-size:12px; color:#5C282C'>"
            f"<p style='margin:2px 0 6px 0; color:#9A555C'>{title} {start.month}/{start.day} – {end.month}/{end.day}"
            f"（箭头是和前一周比）</p>"
            f"<table cellspacing='0'>{''.join(rows)}</table>"
            f"<p style='margin:10px 0 0 0; padding:8px; background:#FFE8EB; border-radius:8px'>💬 {comment}</p></div>"
        )
        # 自动换行的富文本 QLabel 不会自己长高，按宽度算出需要的高度
        self.body.setFixedHeight(self.body.heightForWidth(self.BODY_W) + 6)
        if self._get_days is not None:
            days = self._get_days(start)
            self.chart.set_days(days, datetime.date.today())
            total = sum(d[1] for d in days)
            pomos = sum(d[2] for d in days)
            todos = sum(d[3] for d in days)
            active = [d for d in days if d[1] > 0]
            if total <= 0:
                txt = "这周还没有番茄钟专注记录~ 右键「⏰ 小助手 → 🍅 番茄钟」开始吧"
            else:
                best = max(days, key=lambda d: d[1])
                txt = (f"专注 {format_minutes(total)} · 🍅 {pomos} 个 · ✅ 待办 {todos} 项\n"
                       f"专注的 {len(active)} 天里平均每天 {format_minutes(total / max(1, len(active)))}，"
                       f"最认真的是星期{'一二三四五六日'[best[0].weekday()]}（{format_minutes(best[1])}）")
            if offset == 0 and self._get_streak is not None:
                streak = self._get_streak()
                if streak >= 2:
                    txt += f"\n🔥 已经连续专注 {streak} 天啦！"
            self.focus_lbl.setText(txt)
            self.focus_lbl.setFixedHeight(self.focus_lbl.heightForWidth(self.BODY_W) + 4)
        self.adjustSize()

    def open_at(self, x_y, offset: int) -> None:
        self.show_week(offset)
        self.adjustSize()
        self.move(*x_y(self.width(), self.height()))
        self.show()
        self.raise_()
        self.activateWindow()


# =============================================================================
# ⓘ “她能做什么” 功能说明卡片
# =============================================================================

SHOP_QSS = """
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
QScrollBar:vertical { width: 8px; background: transparent; margin: 2px; }
QScrollBar::handle:vertical { background: rgba(226, 91, 103, 110); border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QFrame#ShopRow { background: #FFFFFF; border: 1px solid rgba(226, 91, 103, 70); border-radius: 12px; }
QFrame#ShopRowOn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFF6F7, stop:1 #FFE4E8);
    border: 1.5px solid #E8798A; border-radius: 12px;
}
QLabel#ShopIcon { font-family: "Segoe UI Emoji"; font-size: 24px; background: transparent; }
QLabel#ShopName { font-size: 13px; font-weight: 700; color: #5C282C; background: transparent; }
QLabel#ShopDesc { font-size: 11px; color: #8A5A5F; background: transparent; }
QLabel#ShopPrice { font-size: 12px; font-weight: 700; color: #B07F00; background: transparent; }
QLabel#CoinLbl { font-size: 15px; font-weight: 800; color: #B07F00; }
QLabel#ShopMsg { font-size: 12px; color: #C62839; min-height: 16px; }
QPushButton#PrimaryBtn:disabled { background: #E9D9DA; color: #FFFFFF; }
QPushButton#OwnedBtn {
    border: none; border-radius: 10px; padding: 6px 10px; background: #F3ECEC; color: #9A8585;
    font-family: "Microsoft YaHei UI", "Noto Sans CJK SC"; font-size: 12px; font-weight: 700;
}
"""


def _shop_row(icon: str, name: str, desc: str, on: bool = False) -> Tuple[QFrame, QHBoxLayout]:
    """商店 / 任务列表里的一行：图标 + 名字 + 说明，右边留给价格和按钮。"""
    row = QFrame()
    row.setObjectName("ShopRowOn" if on else "ShopRow")
    h = QHBoxLayout(row)
    h.setContentsMargins(10, 6, 10, 6)
    h.setSpacing(8)
    ic = QLabel(icon)
    ic.setObjectName("ShopIcon")
    ic.setFixedWidth(36)
    ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
    h.addWidget(ic)
    col = QVBoxLayout()
    col.setSpacing(1)
    nm = QLabel(name)
    nm.setObjectName("ShopName")
    col.addWidget(nm)
    if desc:
        ds = QLabel(desc)
        ds.setObjectName("ShopDesc")
        ds.setWordWrap(True)
        col.addWidget(ds)
    h.addLayout(col, 1)
    return row, h


def _shop_btn(text: str, enabled: bool = True, primary: bool = True, on_click=None) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("PrimaryBtn" if primary else "OwnedBtn")
    b.setEnabled(enabled)
    b.setCursor(Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor)
    b.setMinimumWidth(78)
    if on_click is not None:
        b.clicked.connect(lambda _c=False: on_click())
    return b


class _ListCard(_DraggableCard):
    """带标题、顶部信息栏、可滚动列表的卡片窗口（商店和任务共用）。"""

    def __init__(self, avatar_pm: QPixmap, title: str, width: int) -> None:
        super().__init__()
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS + BADGE_QSS + SHOP_QSS))
        _card_header(lay, avatar_pm, title, self.close)
        top = QHBoxLayout()
        self.coin_lbl = QLabel("")
        self.coin_lbl.setObjectName("CoinLbl")
        top.addWidget(self.coin_lbl)
        top.addStretch()
        self.info_lbl = QLabel("")
        self.info_lbl.setObjectName("HintLbl")
        top.addWidget(self.info_lbl)
        lay.addLayout(top)
        self.extra_bar = QHBoxLayout()
        self.extra_bar.setSpacing(6)
        lay.addLayout(self.extra_bar)
        self.msg = QLabel("")
        self.msg.setObjectName("ShopMsg")
        self.msg.hide()     # 有提示时才显示，平时不占位置
        lay.addWidget(self.msg)
        self.list_host = QWidget()
        self.list_host.setObjectName("ListHost")
        self.list_host.setStyleSheet("QWidget#ListHost { background: transparent; }")
        self.list_lay = QVBoxLayout(self.list_host)
        self.list_lay.setContentsMargins(0, 0, 4, 0)
        self.list_lay.setSpacing(6)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.list_host)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.viewport().setAutoFillBackground(False)
        self.scroll.viewport().setObjectName("ListViewport")
        self.scroll.viewport().setStyleSheet("QWidget#ListViewport { background: transparent; }")
        lay.addWidget(self.scroll, 1)
        self.setFixedWidth(width)

    def set_msg(self, text: str) -> None:
        self.msg.setText(text)
        self.msg.setVisible(bool(text))

    def _clear_list(self) -> int:
        pos = self.scroll.verticalScrollBar().value()
        while self.list_lay.count():
            it = self.list_lay.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        return pos

    def _restore_scroll(self, pos: int) -> None:
        self.list_lay.addStretch()
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(pos))

    def _section(self, text: str) -> None:
        lbl = QLabel(text)
        lbl.setObjectName("SectionLbl")
        self.list_lay.addWidget(lbl)

    def _act(self, fn) -> None:
        """按钮回调：执行后把结果写在顶部提示里。"""
        ok, msg = fn()
        self.set_msg(("✔ " if ok else "✖ ") + msg)
        self.refresh()

    def refresh(self) -> None:
        raise NotImplementedError

    def open_at(self, x: int, y: int, max_h: int) -> None:
        self.setFixedHeight(min(max_h, 560))
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()


class ShopWindow(_ListCard):
    """🛒 小卖部：零食 / 道具 / 玩具 / 装饰 / 背包。"""

    def __init__(self, avatar_pm: QPixmap, pet: "KotonePet") -> None:
        super().__init__(avatar_pm, "🛒 Kotone 的小卖部", 450)
        self.setWindowTitle("Kotone 小卖部")
        self.pet = pet
        self.tab = "food"
        self.tab_btns: Dict[str, QPushButton] = {}
        for key, label in SHOP_TABS:
            b = QPushButton(label)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, k=key: self._switch(k))
            self.extra_bar.addWidget(b)
            self.tab_btns[key] = b
        self.extra_bar.addStretch()
        gacha_btn = QPushButton("🎰")
        gacha_btn.setObjectName("TabOff")
        gacha_btn.setToolTip("扭蛋机")
        gacha_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        gacha_btn.clicked.connect(lambda _c=False: self.pet.open_gacha())
        self.extra_bar.addWidget(gacha_btn)

    def _switch(self, tab: str) -> None:
        self.tab = tab
        self.set_msg("")
        self.scroll.verticalScrollBar().setValue(0)
        self.refresh()

    def refresh(self) -> None:
        pet = self.pet
        self.coin_lbl.setText(f"🪙 {pet.coins} 金币")
        if pet._double_coin_active():
            self.info_lbl.setText(f"💰 双倍金币中，到 {datetime.datetime.fromtimestamp(pet.double_coin_until):%H:%M}")
        else:
            self.info_lbl.setText("做任务、完成待办可以赚金币")
        for key, b in self.tab_btns.items():
            b.setObjectName("TabOn" if key == self.tab else "TabOff")
            b.style().unpolish(b)
            b.style().polish(b)
        pos = self._clear_list()
        if self.tab == "bag":
            self._fill_bag()
        elif self.tab == "deco":
            self._section("👗 衣服（买下来马上换上，右键「换衣服」随时切换）")
            refresh_custom_outfits()
            for o in OUTFITS:
                if outfit_available(o):
                    self._add_outfit(o)
            self._section("🏷️ 称号（显示在右键菜单顶部）")
            for it in SHOP_ITEMS:
                if it.kind == "title":
                    self._add_item(it)
            self._section("💬 气泡主题（她说话的对话框颜色）")
            row, h = _shop_row("🎄", "圣诞红气泡（默认）", "最初的样子", on=pet.bubble_theme == "")
            h.addWidget(_shop_btn("使用中", False, False) if pet.bubble_theme == "" else
                        _shop_btn("换回", on_click=lambda: self._act(lambda: pet.toggle_equip("th_default"))))
            self.list_lay.addWidget(row)
            for it in SHOP_ITEMS:
                if it.kind == "theme":
                    self._add_item(it)
        else:
            for it in SHOP_ITEMS:
                if it.kind == self.tab:
                    self._add_item(it)
        self._restore_scroll(pos)

    def _add_item(self, it: ShopItem) -> None:
        pet = self.pet
        desc = it.desc
        if it.kind == "food":
            gain = []
            if it.hunger:
                gain.append(f"饱食+{it.hunger}")
            if it.mood:
                gain.append(f"心情+{it.mood}")
            desc = f"{it.desc}\n{' '.join(gain)}"
        owned = it.id in pet.owned
        equipped = it.id in (pet.equipped_title, pet.bubble_theme) and owned
        if it.kind in ("food", "item"):
            have = pet.inventory.get(it.id, 0)
            if have:
                desc += f"{'　· ' if it.kind == 'food' else chr(10)}背包里 ×{have}"
        row, h = _shop_row(it.icon, it.name, desc, on=equipped)
        if it.kind in ("title", "theme") and owned:
            h.addWidget(_shop_btn("卸下" if equipped else "装备", primary=not equipped,
                                  on_click=lambda: self._act(lambda: pet.toggle_equip(it.id))))
        elif it.kind == "toy" and owned:
            h.addWidget(_shop_btn("玩一下", on_click=lambda: self._act(lambda: self._play(it))))
        elif it.gacha:
            btn = _shop_btn("🎰 去扭蛋", on_click=lambda: self.pet.open_gacha())
            btn.setToolTip("扭蛋限定：商店里买不到，只能从扭蛋机里抽")
            h.addWidget(btn)
        else:
            price = QLabel(f"🪙{it.price}")
            price.setObjectName("ShopPrice")
            h.addWidget(price)
            afford = pet.coins >= it.price
            btn = _shop_btn("购买", afford, on_click=lambda: self._act(lambda: pet.buy_item(it.id)))
            if not afford:
                btn.setToolTip(f"还差 🪙{it.price - pet.coins}")
            h.addWidget(btn)
        self.list_lay.addWidget(row)

    def _play(self, it: ShopItem) -> Tuple[bool, str]:
        self.pet._play_toy(it.id)
        return True, f"和她玩{it.name}"

    def _add_outfit(self, o: "Outfit") -> None:
        pet = self.pet
        wearing = o.id == pet.outfit
        owned = pet.outfit_owned(o.id)
        desc = o.look if len(o.look) <= 26 else o.look[:25] + "…"
        if o.custom:
            desc += "\n（你自己加的衣服）"
        elif o.price <= 0 and not wearing:
            desc += "\n免费"
        row, h = _shop_row(o.icon, o.name, desc, on=wearing)
        if wearing:
            h.addWidget(_shop_btn("穿着中", False, False))
        elif owned:
            h.addWidget(_shop_btn("穿上", on_click=lambda: self._act(lambda: self._wear(o))))
        else:
            price = QLabel(f"🪙{o.price}")
            price.setObjectName("ShopPrice")
            h.addWidget(price)
            afford = pet.coins >= o.price
            btn = _shop_btn("购买", afford, on_click=lambda: self._act(lambda: pet.buy_outfit(o.id)))
            if not afford:
                btn.setToolTip(f"还差 🪙{o.price - pet.coins}")
            h.addWidget(btn)
        self.list_lay.addWidget(row)

    def _wear(self, o: "Outfit") -> Tuple[bool, str]:
        ok = self.pet.set_outfit(o.id)
        return ok, (f"换上{o.name}啦" if ok else "没换成…")

    def _fill_bag(self) -> None:
        pet = self.pet
        items = [SHOP_BY_ID[k] for k, n in pet.inventory.items() if n > 0 and k in SHOP_BY_ID]
        items.sort(key=lambda it: (it.kind != "food", SHOP_ITEMS.index(it)))
        if not items:
            empty = QLabel("背包空空的~去别的分类逛逛吧🛒\n（每天签到也会送热可可和苹果哦）")
            empty.setObjectName("FieldLbl")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.list_lay.addWidget(empty)
            return
        for it in items:
            n = pet.inventory[it.id]
            row, h = _shop_row(it.icon, f"{it.name} ×{n}", it.desc)
            if it.id == "makeup":
                h.addWidget(_shop_btn("漏签自动用", False, False))
            else:
                label = "喂她" if it.kind == "food" else "使用"
                h.addWidget(_shop_btn(label, on_click=lambda it=it: self._act(lambda: pet.use_item(it.id))))
            self.list_lay.addWidget(row)


class QuestWindow(_ListCard):
    """📜 任务：每日任务（每天 0 点刷新）+ 每周任务（每周一刷新），完成后手动领金币。"""

    def __init__(self, avatar_pm: QPixmap, pet: "KotonePet") -> None:
        super().__init__(avatar_pm, "📜 任务", 430)
        self.setWindowTitle("Kotone 任务")
        self.pet = pet

    @staticmethod
    def _fmt(q: Quest, v: int) -> str:
        if q.key == "minutes" and q.goal >= 120:
            return f"{v / 60:.1f} / {q.goal // 60} 小时"
        if q.key == "minutes":
            return f"{v} / {q.goal} 分钟"
        return f"{v} / {q.goal}"

    def refresh(self) -> None:
        pet = self.pet
        self.coin_lbl.setText(f"🪙 {pet.coins} 金币")
        n = pet.quests_claimable()
        self.info_lbl.setText(f"有 {n} 个奖励可以领取" if n else "完成任务就能领金币")
        pos = self._clear_list()
        self._section("☀️ 每日任务 · 每天 0 点刷新")
        for q, prog, status in pet.quest_list("daily"):
            self._quest_row("daily", q, prog, status)
        bonus = pet.daily_bonus_status()
        row, h = _shop_row("🎉", "全部完成奖励", "今天的每日任务都领完后，再送一份", on=bonus == "ready")
        self._reward_and_btn(h, DAILY_ALL_BONUS, bonus, lambda: self._act(pet.claim_daily_bonus))
        self.list_lay.addWidget(row)
        self._section("📅 每周任务 · 每周一刷新")
        for q, prog, status in pet.quest_list("weekly"):
            self._quest_row("weekly", q, prog, status)
        self._restore_scroll(pos)

    def _quest_row(self, scope: str, q: Quest, prog: int, status: str) -> None:
        row, h = _shop_row(q.icon, q.text, "", on=status == "ready")
        col = h.itemAt(1).layout()
        bar_row = QHBoxLayout()
        bar = QProgressBar()
        bar.setObjectName("BadgeBar")
        bar.setRange(0, q.goal)
        bar.setValue(prog)
        bar.setTextVisible(False)
        bar_row.addWidget(bar, 1)
        lbl = QLabel(self._fmt(q, prog))
        lbl.setObjectName("ShopDesc")
        bar_row.addWidget(lbl)
        col.addLayout(bar_row)
        self._reward_and_btn(h, q.reward, status, lambda: self._act(lambda: self.pet.claim_quest(scope, q.id)))
        self.list_lay.addWidget(row)

    @staticmethod
    def _reward_and_btn(h: QHBoxLayout, reward: int, status: str, on_claim) -> None:
        price = QLabel(f"🪙{reward}")
        price.setObjectName("ShopPrice")
        h.addWidget(price)
        if status == "ready":
            h.addWidget(_shop_btn("领取", on_click=on_claim))
        elif status == "claimed":
            h.addWidget(_shop_btn("已领取", False, False))
        else:
            h.addWidget(_shop_btn("进行中", False, False))


def _gacha_tile_qss(rarity: str) -> str:
    border, top, bottom, text = GACHA_RARITY_STYLE[rarity]
    width = "2px" if rarity in ("SR", "SSR") else "1px"
    return (f"QFrame#GachaTile {{ border: {width} solid {border}; border-radius: 10px;"
            f" background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {top}, stop:1 {bottom}); }}"
            f" QLabel {{ background: transparent; }}"
            f" QLabel#GRarity {{ color: {text}; font-size: 10px; font-weight: 800; }}"
            f" QLabel#GIcon {{ font-family: 'Segoe UI Emoji'; font-size: 22px; }}"
            f" QLabel#GName {{ color: #5C282C; font-size: 10px; font-weight: 700; }}"
            f" QLabel#GNote {{ color: {text}; font-size: 9px; }}")


class GachaWindow(_ListCard):
    """🎰 扭蛋机：单抽 / 十连按钮、保底进度、上次扭到的东西、概率说明。"""

    def __init__(self, avatar_pm: QPixmap, pet: "KotonePet") -> None:
        super().__init__(avatar_pm, "🎰 圣诞扭蛋机", 430)
        self.setWindowTitle("Kotone 扭蛋机")
        self.pet = pet
        self.last_results: List[Dict[str, object]] = []
        self.btn_one = _shop_btn(f"单抽 🪙{GACHA_SINGLE_COST}", on_click=lambda: self._pull(1))
        self.btn_ten = _shop_btn(f"十连 🪙{GACHA_TEN_COST}", on_click=lambda: self._pull(10))
        for b in (self.btn_one, self.btn_ten):
            b.setMinimumHeight(34)
            self.extra_bar.addWidget(b, 1)

    def _pull(self, n: int) -> None:
        ok, msg, results = self.pet.gacha_pull(n)
        if not ok:
            self.set_msg("✖ " + msg)
            return
        self.set_msg("")
        if self.pet.start_gacha_show(results, n, on_done=lambda: self.show_results(results)):
            self.hide()        # 先让你看她转扭蛋机，开完蛋再回来显示结果
        else:
            self.show_results(results)

    def show_results(self, results: List[Dict[str, object]]) -> None:
        self.last_results = list(results)
        self.refresh()
        if not self.isVisible():
            work = self.pet._current_work_area()
            max_h = work.height() - 40
            self.open_at(*self.pet._popup_pos(self.width(), min(max_h, 560)), max_h)

    def refresh(self) -> None:
        pet = self.pet
        self.coin_lbl.setText(f"🪙 {pet.coins} 金币")
        left = GACHA_PITY - pet.gacha_pity
        self.info_lbl.setText(f"再抽 {left} 次必出 SSR")
        self.btn_one.setEnabled(pet.coins >= GACHA_SINGLE_COST)
        self.btn_ten.setEnabled(pet.coins >= GACHA_TEN_COST)
        pos = self._clear_list()
        if self.last_results:
            self._section("🎁 刚刚扭到的")
            grid_host = QWidget()
            grid = QGridLayout(grid_host)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(6)
            for i, r in enumerate(self.last_results):
                grid.addWidget(self._tile(r), i // 5, i % 5)
            self.list_lay.addWidget(grid_host)
        else:
            hint = QLabel("🎰\n点「单抽」或「十连」，她会去拍一下扭蛋机~\n扭蛋的颜色越稀有越不一样哦")
            hint.setObjectName("FieldLbl")
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hint.setStyleSheet("font-size: 13px; padding: 18px 0;")
            self.list_lay.addWidget(hint)
        self._section("📊 概率")
        rates = QLabel("　".join(f"{r} {w:g}%" for r, w in GACHA_RATES)
                       + f"\n十连必出 SR 以上 · 连续 {GACHA_PITY} 抽没出 SSR 下一抽必出"
                       + "\n抽到已经有的称号/气泡会自动换成金币")
        rates.setObjectName("ShopDesc")
        rates.setWordWrap(True)
        self.list_lay.addWidget(rates)
        self._section("🌟 SSR 奖励")
        ssr = QLabel("　".join(
            (SHOP_BY_ID[p.ref].icon + SHOP_BY_ID[p.ref].name) if p.kind == "unlock" else f"🪙{p.amount}"
            for p in GACHA_POOL["SSR"]))
        ssr.setObjectName("ShopDesc")
        ssr.setWordWrap(True)
        self.list_lay.addWidget(ssr)
        self._restore_scroll(pos)

    @staticmethod
    def _tile(r: Dict[str, object]) -> QFrame:
        rarity = str(r["rarity"])
        tile = QFrame()
        tile.setObjectName("GachaTile")
        tile.setStyleSheet(_gacha_tile_qss(rarity))
        tile.setFixedSize(66, 96)   # 5 列 + 间距 + 滚动条正好放得下
        v = QVBoxLayout(tile)
        v.setContentsMargins(4, 3, 4, 3)
        v.setSpacing(0)
        for text, name in ((rarity, "GRarity"), (str(r["icon"]), "GIcon"), (str(r["name"]), "GName"), (str(r.get("note", "")), "GNote")):
            lbl = QLabel(text)
            lbl.setObjectName(name)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setWordWrap(name in ("GName", "GNote"))
            v.addWidget(lbl)
        tile.setToolTip(f"{rarity} · {r['name']} {r.get('note', '')}")
        return tile


class GachaStage(QWidget):
    """桌面上的扭蛋机表演：扭蛋机冒出来 → 她跳过去拍一下 → 转转转 → 滚出一个扭蛋 → 打开，奖励飞出来。

    十连也只出一个扭蛋，打开后飞出 10 件；扭蛋的颜色看这一轮里最稀有的那件。
    这个窗口不挡鼠标，演完自己消失。
    """

    BALL_COLORS = ["#FF6B78", "#FFD54F", "#64B5F6", "#81C784", "#BA68C8", "#FF8A65", "#4DD0E1", "#F06292", "#AED581"]

    def __init__(self, pet: "KotonePet", results: List[Dict[str, object]], side: int,
                 on_bump, on_reveal, on_finished) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.results = results
        self.count = len(results)
        self.side = 1 if side >= 0 else -1
        self._on_bump, self._on_reveal, self._on_finished = on_bump, on_reveal, on_finished
        rank = {"N": 0, "R": 1, "SR": 2, "SSR": 3}
        self.best = max((str(r["rarity"]) for r in results), key=lambda x: rank[x])
        self.s = s = pet.display_height / 180.0

        # ---- 布局（全局坐标）----
        gx_pet, g_ground = pet.anchor_x, pet.anchor_y
        self.mw, self.mh = 112.0 * s, 168.0 * s
        self.cr = (21.0 if self.count > 1 else 17.0) * s
        mx = gx_pet + self.side * (pet.display_height * 0.34 + self.mw * 0.5 + 6.0 * s)
        cx = mx + self.side * (self.mw * 0.5 + self.cr + 10.0 * s)
        if self.count > 1:
            self.card_w, self.card_h, gap = 56.0 * s, 74.0 * s, 6.0 * s
            grid_w = 5 * self.card_w + 4 * gap
            grid_cx = (gx_pet + cx) * 0.5
            top_y = g_ground - 266.0 * s - 2 * self.card_h - gap   # 放在她的说话气泡上面，不挡字
            self.slots_g = [(grid_cx - grid_w * 0.5 + (i % 5) * (self.card_w + gap) + self.card_w * 0.5,
                             top_y + (i // 5) * (self.card_h + gap) + self.card_h * 0.5) for i in range(self.count)]
        else:
            self.card_w, self.card_h = 86.0 * s, 110.0 * s
            self.slots_g = [(cx - self.side * 10.0 * s, g_ground - 150.0 * s)]
        xs = [gx_pet - 70.0 * s, gx_pet + 70.0 * s, mx - self.mw * 0.6, mx + self.mw * 0.6, cx - 30 * s, cx + 30 * s]
        xs += [x - self.card_w * 0.7 for x, _y in self.slots_g] + [x + self.card_w * 0.7 for x, _y in self.slots_g]
        ys = [g_ground - self.mh - 20 * s] + [y - self.card_h * 0.75 for _x, y in self.slots_g]
        if self.best in ("SR", "SSR"):     # 稀有扭蛋背后的光芒
            xs += [cx - self.cr * 3.3, cx + self.cr * 3.3]
            ys += [g_ground - self.cr * 4.4]
        for r, (x, y) in zip(results, self.slots_g):
            if r["rarity"] == "SSR":       # SSR 卡片背后的光芒
                ray = self.card_h * 0.95
                xs += [x - ray, x + ray]
                ys += [y - ray]
        left, right = min(xs) - 10, max(xs) + 10
        top, bottom = min(ys) - 10, g_ground + 12 * s
        self.ox, self.oy = int(left), int(top)
        self.setGeometry(self.ox, self.oy, int(right - left), int(bottom - top))
        # 本地坐标
        self.mx, self.gy = mx - self.ox, g_ground - self.oy
        self.cx_land = cx - self.ox
        self.slots = [(x - self.ox, y - self.oy) for x, y in self.slots_g]

        rng = random.Random(len(results) * 7 + int(time.time()))
        self.balls = []
        for i in range(10):
            ang = rng.uniform(0.0, math.tau)
            rad = rng.uniform(0.0, 0.55)
            self.balls.append((math.cos(ang) * rad, abs(math.sin(ang)) * rad * 0.8 + 0.15,
                               self.BALL_COLORS[i % len(self.BALL_COLORS)], rng.uniform(0, math.tau)))

        # ---- 时间轴（秒）----
        self.T_JUMP = 0.40
        self.T_HIT = 0.74
        self.T_SPIN_END = self.T_HIT + (1.8 if self.best == "SSR" else 1.3)
        self.T_LAND = self.T_SPIN_END + 0.75
        self.T_OPEN = self.T_LAND + (0.9 if self.best in ("SR", "SSR") else 0.55)
        self.card_start = [self.T_OPEN + 0.18 + i * (0.12 if self.count > 1 else 0.0) for i in range(self.count)]
        self.T_REVEALED = self.card_start[-1] + 0.4
        self.T_END = self.T_REVEALED + (6.5 if self.count > 1 else 3.8)
        self.T_FADE = 0.5
        self.t = 0.0
        self._fired = set()
        self.sparks: List[List[float]] = []    # [x, y, vx, vy, life, max_life, size, r, g, b, is_star]
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._step)
        self._timer.start(16)

    # --- 时间推进 ---

    def _once(self, key: str, t: float, fn) -> None:
        if self.t >= t and key not in self._fired:
            self._fired.add(key)
            fn()

    def _step(self) -> None:
        dt = min(0.05, self._clock.restart() / 1000.0)
        self.t += dt
        self._once("bump", self.T_JUMP, self._on_bump)
        self._once("hit", self.T_HIT, lambda: play_sound_if_exists("squish.wav"))
        self._once("out", self.T_SPIN_END, lambda: play_sound_if_exists("bell.wav"))
        self._once("land", self.T_LAND, lambda: play_sound_if_exists("squish.wav"))
        self._once("open", self.T_OPEN, self._burst)
        self._once("reveal", self.T_REVEALED, self._on_reveal)
        for p in self.sparks:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[3] += 260.0 * self.s * dt
            p[4] += dt
        self.sparks = [p for p in self.sparks if p[4] < p[5]]
        if self.best == "SSR" and self.T_HIT + 0.6 < self.t < self.T_SPIN_END and random.random() < 0.5:
            self._spark(self.mx + random.uniform(-0.5, 0.5) * self.mw, self.gy - self.mh * random.uniform(0.4, 0.95),
                        QColor("#FFD54F"), speed=60.0, star=True)
        self.update()
        if self.t >= self.T_END + self.T_FADE:
            self.finish()

    def finish(self) -> None:
        if not self._timer.isActive():
            return
        self._timer.stop()
        self._once("reveal", -1.0, self._on_reveal)
        self.hide()
        self.deleteLater()
        if self._on_finished is not None:
            self._on_finished()

    def _spark(self, x: float, y: float, col: QColor, speed: float = 160.0, star: bool = False) -> None:
        ang = random.uniform(0.0, math.tau)
        sp = random.uniform(0.4, 1.0) * speed * self.s
        self.sparks.append([x, y, math.cos(ang) * sp, math.sin(ang) * sp - 60.0 * self.s, 0.0,
                            random.uniform(0.6, 1.1), random.uniform(3.0, 6.0) * self.s,
                            col.red(), col.green(), col.blue(), 1.0 if star else 0.0])

    def _burst(self) -> None:
        col = QColor(GACHA_RARITY_STYLE[self.best][0])
        cx, cy = self.cx_land, self.gy - self.cr
        n = {"N": 14, "R": 18, "SR": 26, "SSR": 40}[self.best]
        for i in range(n):
            c = col if i % 3 else QColor("#FFFFFF")
            self._spark(cx, cy, c, speed=220.0 if self.best == "SSR" else 170.0, star=i % 2 == 0)
        play_sound_if_exists("happy.wav" if self.best in ("SR", "SSR") else "bell.wav")

    # --- 绘制 ---

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        t = self.t
        fade = 1.0
        if t > self.T_END:
            fade = max(0.0, 1.0 - (t - self.T_END) / self.T_FADE)
        p.setOpacity(fade)
        # 扭蛋机：弹出来，开完蛋一段时间后缩回去
        appear = min(1.0, t / 0.35)
        pop = 1.0 + 0.18 * math.sin(appear * math.pi) if appear < 1.0 else 1.0
        scale = (1.0 - (1.0 - appear) ** 3) * pop
        if t > self.T_REVEALED + 1.2:
            scale *= max(0.0, 1.0 - (t - self.T_REVEALED - 1.2) / 0.4)
        if scale > 0.01:
            self._paint_machine(p, scale)
        self._paint_capsule(p)
        self._paint_sparks(p)
        self._paint_cards(p)
        p.end()

    def _paint_machine(self, p: QPainter, scale: float) -> None:
        s, mx, gy, mw, mh = self.s, self.mx, self.gy, self.mw, self.mh
        t = self.t
        shake = 0.0
        if self.T_HIT <= t < self.T_HIT + 0.35:
            k = (t - self.T_HIT) / 0.35
            shake = math.sin(k * 40.0) * 6.0 * s * (1.0 - k)
        elif self.T_HIT + 0.35 <= t < self.T_SPIN_END:
            shake = math.sin(t * 50.0) * 1.6 * s
        p.save()
        p.translate(mx + shake, gy)
        p.scale(scale, scale)
        # 影子
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(80, 30, 30, 45))
        p.drawEllipse(QRectF(-mw * 0.55, -5 * s, mw * 1.1, 10 * s))
        base_h = 72.0 * s
        # 底座
        grad = QLinearGradient(-mw / 2, -base_h, mw / 2, 0)
        grad.setColorAt(0.0, QColor("#F25563"))
        grad.setColorAt(1.0, QColor("#B71C2C"))
        p.setBrush(grad)
        p.setPen(QPen(QColor("#8E1422"), 2.0 * s))
        p.drawRoundedRect(QRectF(-mw / 2, -base_h, mw, base_h), 10 * s, 10 * s)
        # 积雪边
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        snow = QPainterPath()
        snow.addRoundedRect(QRectF(-mw / 2 - 3 * s, -base_h - 4 * s, mw + 6 * s, 11 * s), 5 * s, 5 * s)
        p.drawPath(snow)
        for i in range(5):
            p.drawEllipse(QPointF(-mw / 2 + 10 * s + i * (mw - 20 * s) / 4, -base_h + 7 * s), 4.5 * s, 4.0 * s)
        # 出口
        p.setBrush(QColor("#4A1016"))
        p.drawRoundedRect(QRectF(-20 * s, -26 * s, 40 * s, 20 * s), 7 * s, 7 * s)
        p.setBrush(QColor(255, 255, 255, 50))
        p.drawRoundedRect(QRectF(-18 * s, -25 * s, 36 * s, 6 * s), 3 * s, 3 * s)
        # 投币口
        p.setBrush(QColor("#FFD54F"))
        p.drawRoundedRect(QRectF(mw / 2 - 26 * s, -base_h + 16 * s, 14 * s, 18 * s), 3 * s, 3 * s)
        p.setBrush(QColor("#5C3A00"))
        p.drawRoundedRect(QRectF(mw / 2 - 20.5 * s, -base_h + 19 * s, 3 * s, 12 * s), 1.5 * s, 1.5 * s)
        # 旋钮（转动中会转圈）
        knob_c = QPointF(-8 * s, -base_h + 27 * s)
        spin = 0.0
        if self.T_HIT <= t < self.T_SPIN_END:
            k = (t - self.T_HIT) / (self.T_SPIN_END - self.T_HIT)
            spin = 360.0 * 2.0 * (1.0 - (1.0 - k) ** 2)
        elif t >= self.T_SPIN_END:
            spin = 720.0
        p.setBrush(QColor("#FFFFFF"))
        p.setPen(QPen(QColor("#D9B44A"), 2.0 * s))
        p.drawEllipse(knob_c, 14 * s, 14 * s)
        p.save()
        p.translate(knob_c)
        p.rotate(spin)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#E0A800"))
        p.drawRoundedRect(QRectF(-12 * s, -3.2 * s, 24 * s, 6.4 * s), 3 * s, 3 * s)
        p.restore()
        # 玻璃球罩
        r = 47.0 * s
        dome_c = QPointF(0, -base_h - r + 8 * s)
        p.setPen(Qt.PenStyle.NoPen)
        glass = QRadialGradient(dome_c.x() - r * 0.3, dome_c.y() - r * 0.3, r * 1.3)
        glass.setColorAt(0.0, QColor(255, 255, 255, 150))
        glass.setColorAt(1.0, QColor(190, 225, 255, 110))
        p.setBrush(glass)
        p.drawEllipse(dome_c, r, r)
        # 里面的小扭蛋（转的时候会跳动）
        stir = 0.0
        if self.T_HIT <= t < self.T_SPIN_END:
            stir = 1.0
        p.save()
        clip = QPainterPath()
        clip.addEllipse(dome_c, r - 2 * s, r - 2 * s)
        p.setClipPath(clip)
        br = 11.0 * s
        for bx, by, col, ph in self.balls:
            jx = math.sin(t * 23.0 + ph) * 5.0 * s * stir
            jy = -abs(math.sin(t * 17.0 + ph * 1.7)) * 14.0 * s * stir
            c = QPointF(dome_c.x() + bx * r, dome_c.y() + by * r + jy * 0.6 + r * 0.25)
            c.setX(c.x() + jx)
            p.setBrush(QColor(col))
            p.drawEllipse(c, br, br)
            p.setBrush(QColor(255, 255, 255, 230))
            p.drawChord(QRectF(c.x() - br, c.y() - br, br * 2, br * 2), 0, 180 * 16)
            p.setBrush(QColor(255, 255, 255, 120))
            p.drawEllipse(QPointF(c.x() - br * 0.4, c.y() - br * 0.45), br * 0.22, br * 0.18)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 220), 2.5 * s))
        p.drawEllipse(dome_c, r, r)
        p.setPen(QPen(QColor(255, 255, 255, 200), 3.0 * s, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(dome_c.x() - r * 0.75, dome_c.y() - r * 0.75, r * 1.5, r * 1.5), 100 * 16, 50 * 16)
        # 顶盖 + 小铃铛
        p.setPen(QPen(QColor("#8E1422"), 2.0 * s))
        p.setBrush(QColor("#E53946"))
        p.drawRoundedRect(QRectF(-22 * s, dome_c.y() - r - 9 * s, 44 * s, 13 * s), 5 * s, 5 * s)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFD54F"))
        p.drawEllipse(QPointF(0, dome_c.y() - r - 13 * s), 6 * s, 6 * s)
        # SSR：转的时候整台机器发金光
        if self.best == "SSR" and self.T_HIT + 0.5 < t < self.T_LAND:
            glow_a = int(110 * (0.6 + 0.4 * math.sin(t * 12.0)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 213, 79, glow_a), 5 * s))
            p.drawEllipse(dome_c, r + 5 * s, r + 5 * s)
        p.restore()

    def _capsule_pos(self) -> Optional[Tuple[float, float, float]]:
        """扭蛋当前位置 (x, y, 旋转角度)；还没出来时返回 None。"""
        t = self.t
        if t < self.T_SPIN_END:
            return None
        sx, sy = self.mx, self.gy - 16 * self.s
        ex, ey = self.cx_land, self.gy - self.cr
        if t < self.T_LAND:
            k = (t - self.T_SPIN_END) / (self.T_LAND - self.T_SPIN_END)
            x = sx + (ex - sx) * k
            y = sy + (ey - sy) * k - 70.0 * self.s * 4.0 * k * (1.0 - k)
            return x, y, self.side * 540.0 * k
        k = t - self.T_LAND
        bounce = abs(math.sin(k * 9.0)) * 10.0 * self.s * math.exp(-k * 5.0)
        wob = 0.0
        if t < self.T_OPEN:
            pre = (t - self.T_LAND) / max(0.01, self.T_OPEN - self.T_LAND)
            wob = math.sin(t * (18.0 + 30.0 * pre)) * 12.0 * pre
        return ex, ey - bounce, wob

    def _paint_capsule(self, p: QPainter) -> None:
        pos = self._capsule_pos()
        if pos is None:
            return
        x, y, rot = pos
        cr, s = self.cr, self.s
        border, _top, _bottom, _text = GACHA_RARITY_STYLE[self.best]
        shell = {"N": "#F4F0F0", "R": "#64B5F6", "SR": "#B26BDB", "SSR": "#FFC928"}[self.best]
        t = self.t
        opened = t >= self.T_OPEN
        fade_cap = 1.0
        if opened:
            fade_cap = max(0.0, 1.0 - (t - self.T_OPEN) / 0.9)
            if fade_cap <= 0.0:
                return
        p.save()
        p.setOpacity(p.opacity() * fade_cap)
        # 稀有扭蛋背后的光
        if self.best in ("SR", "SSR"):
            p.save()
            p.translate(x, y)
            p.rotate(t * 40.0)
            ray = QColor(border)
            ray.setAlpha(70 if self.best == "SR" else 110)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ray)
            for i in range(10):
                p.rotate(36.0)
                path = QPainterPath()
                path.moveTo(0, 0)
                path.lineTo(-5 * s, -cr * 3.2)
                path.lineTo(5 * s, -cr * 3.2)
                path.closeSubpath()
                p.drawPath(path)
            p.restore()
        p.translate(x, y)
        p.rotate(rot)
        lift = 0.0
        tilt = 0.0
        if opened:
            k = min(1.0, (t - self.T_OPEN) / 0.5)
            lift = 26.0 * s * (1.0 - (1.0 - k) ** 2)
            tilt = -35.0 * k * self.side
        # 下半（白色）
        p.setPen(QPen(QColor(border), 1.6 * s))
        p.setBrush(QColor("#FFFFFF"))
        p.drawChord(QRectF(-cr, -cr, cr * 2, cr * 2), 180 * 16, 180 * 16)
        # 上半（稀有度颜色）
        p.save()
        p.translate(0, -lift)
        p.rotate(tilt)
        grad = QLinearGradient(0, -cr, 0, 0)
        grad.setColorAt(0.0, QColor(shell).lighter(125))
        grad.setColorAt(1.0, QColor(shell))
        p.setBrush(grad)
        p.drawChord(QRectF(-cr, -cr, cr * 2, cr * 2), 0, 180 * 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 150))
        p.drawEllipse(QPointF(-cr * 0.35, -cr * 0.5), cr * 0.25, cr * 0.16)
        p.restore()
        if self.count > 1 and not opened:
            p.setPen(QColor("#FFFFFF") if self.best != "N" else QColor("#9A8585"))
            f = QFont("Microsoft YaHei UI", max(7, int(8 * s)), QFont.Weight.Black)
            if sys.platform != "win32":
                f.setFamilies(["Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI"])
            p.setFont(f)
            p.drawText(QRectF(-cr, -cr * 0.95, cr * 2, cr * 0.9), Qt.AlignmentFlag.AlignCenter, "×10")
        p.restore()

    def _paint_sparks(self, p: QPainter) -> None:
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        base = p.opacity()
        for x, y, _vx, _vy, life, max_life, size, r, g, b, star in self.sparks:
            a = max(0.0, 1.0 - life / max_life)
            p.setOpacity(base * a)
            p.setBrush(QColor(int(r), int(g), int(b)))
            if star:
                path = QPainterPath()
                for i in range(10):
                    rad = size * (1.0 if i % 2 == 0 else 0.45)
                    ang = -math.pi / 2 + i * math.pi / 5
                    pt = QPointF(x + math.cos(ang) * rad, y + math.sin(ang) * rad)
                    path.moveTo(pt) if i == 0 else path.lineTo(pt)
                path.closeSubpath()
                p.drawPath(path)
            else:
                p.drawEllipse(QPointF(x, y), size * 0.6, size * 0.6)
        p.restore()

    def _paint_cards(self, p: QPainter) -> None:
        t = self.t
        s = self.s
        src_x, src_y = self.cx_land, self.gy - self.cr
        for i, r in enumerate(self.results):
            t0 = self.card_start[i]
            if t < t0:
                continue
            k = min(1.0, (t - t0) / 0.38)
            e = 1.0 - (1.0 - k) ** 3
            tx, ty = self.slots[i]
            x = src_x + (tx - src_x) * e
            y = src_y + (ty - src_y) * e - 40.0 * s * math.sin(math.pi * k)
            sc = 0.3 + 0.7 * e + (0.12 * math.sin(math.pi * k) if k < 1.0 else 0.0)
            self._paint_card(p, r, x, y, sc)

    def _paint_card(self, p: QPainter, r: Dict[str, object], x: float, y: float, sc: float) -> None:
        rarity = str(r["rarity"])
        border, top, bottom, text = GACHA_RARITY_STYLE[rarity]
        w, h, s = self.card_w, self.card_h, self.s
        big = self.count == 1
        p.save()
        p.translate(x, y)
        p.scale(sc, sc)
        if rarity == "SSR":
            p.save()
            p.rotate(self.t * 50.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 213, 79, 90))
            for _ in range(8):
                p.rotate(45.0)
                path = QPainterPath()
                path.moveTo(0, 0)
                path.lineTo(-6 * s, -h * 0.95)
                path.lineTo(6 * s, -h * 0.95)
                path.closeSubpath()
                p.drawPath(path)
            p.restore()
        rect = QRectF(-w / 2, -h / 2, w, h)
        grad = QLinearGradient(0, -h / 2, 0, h / 2)
        grad.setColorAt(0.0, QColor(top))
        grad.setColorAt(1.0, QColor(bottom))
        p.setBrush(grad)
        p.setPen(QPen(QColor(border), (2.4 if rarity in ("SR", "SSR") else 1.4) * s))
        p.drawRoundedRect(rect, 9 * s, 9 * s)
        p.setPen(QColor(text))
        _f = QFont("Microsoft YaHei UI", max(6, int((10 if big else 7) * s)), QFont.Weight.Black)
        if sys.platform != "win32":
            _f.setFamilies(["Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI"])
        p.setFont(_f)
        p.drawText(QRectF(-w / 2, -h / 2 + 2 * s, w, h * 0.2), Qt.AlignmentFlag.AlignCenter, rarity)
        ef = QFont("Segoe UI Emoji")
        ef.setPixelSize(max(10, int((34 if big else 22) * s)))
        p.setFont(ef)
        p.drawText(QRectF(-w / 2, -h * 0.28, w, h * 0.4), Qt.AlignmentFlag.AlignCenter, str(r["icon"]))
        p.setPen(QColor("#5C282C"))
        nf = QFont("Microsoft YaHei UI", max(6, int((9 if big else 6.5) * s)), QFont.Weight.Bold)
        if sys.platform != "win32":
            nf.setFamilies(["Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI"])
        p.setFont(nf)
        name = p.fontMetrics().elidedText(str(r["name"]), Qt.TextElideMode.ElideRight, int(w - 4 * s))
        p.drawText(QRectF(-w / 2 + 2 * s, h * 0.13, w - 4 * s, h * 0.18), Qt.AlignmentFlag.AlignCenter, name)
        note = str(r.get("note", ""))
        if note:
            p.setPen(QColor(text))
            _f5 = QFont("Microsoft YaHei UI", max(5, int((8 if big else 5.5) * s)))
            if sys.platform != "win32":
                _f5.setFamilies(["Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI"])
            p.setFont(_f5)
            p.drawText(QRectF(-w / 2, h * 0.31, w, h * 0.16), Qt.AlignmentFlag.AlignCenter, note)
        p.restore()


# =============================================================================
# 🎡 幸运转盘：自己写问题和选项（最多 10 个），可以调比重，纯随机转
# =============================================================================

WHEEL_MAX_ITEMS = 10
WHEEL_MAX_SAVED = 20
WHEEL_COLORS = ["#FF8A96", "#FFD166", "#8ED1A9", "#7FB7E6", "#C9A0F0",
                "#FFB48A", "#F7A1C4", "#7FD3CB", "#E8C07D", "#A9BDF5"]


def new_wheel() -> dict:
    return {"q": "", "items": [{"name": "", "w": 1}, {"name": "", "w": 1}], "last": ""}


def clean_wheel(w) -> Optional[dict]:
    """读存档时检查转盘数据，坏的丢掉。"""
    if not isinstance(w, dict):
        return None
    items = []
    for it in (w.get("items") or [])[:WHEEL_MAX_ITEMS]:
        if isinstance(it, dict):
            items.append({"name": str(it.get("name", ""))[:16], "w": int(np.clip(int(it.get("w", 1)), 1, 99))})
    return {"q": str(w.get("q", ""))[:30], "items": items, "last": str(w.get("last", ""))[:16]}


def wheel_entries(wheel: dict) -> List[Tuple[str, int]]:
    """转盘上真正画出来的选项（名字空着的不算）。"""
    return [(it["name"].strip(), int(it["w"])) for it in wheel["items"] if it["name"].strip()]


class WheelWidget(QWidget):
    """画出来的转盘：扇形按比重分，指针在正上方，转起来先快后慢。"""

    def __init__(self, on_done) -> None:
        super().__init__()
        self._on_done = on_done
        self.items: List[Tuple[str, int]] = []
        self.rot = 0.0               # 顺时针转了多少度
        self.winner = -1
        self._spin: Optional[Tuple[float, float, float, float, int]] = None
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._step)
        self.setFixedSize(330, 330)

    def set_items(self, items: List[Tuple[str, int]]) -> None:
        if self.spinning():
            return
        self.items = list(items)
        self.winner = -1
        self.update()

    def spinning(self) -> bool:
        return self._spin is not None

    def sectors(self) -> List[Tuple[float, float]]:
        """每个选项的 (起始角, 角度)，从正上方顺时针量。"""
        total = float(sum(w for _, w in self.items)) or 1.0
        out, a = [], 0.0
        for _, w in self.items:
            span = 360.0 * w / total
            out.append((a, span))
            a += span
        return out

    def spin_to(self, idx: int, rng: random.Random) -> None:
        start, span = self.sectors()[idx]
        theta = start + span * rng.uniform(0.15, 0.85)        # 停在这一格里的随机位置
        delta = ((-theta) % 360.0 - self.rot % 360.0) % 360.0 + 360.0 * rng.randint(5, 7)
        self.winner = -1
        self._spin = (self.rot, delta, time.time(), rng.uniform(4.2, 5.0), idx)
        self._timer.start()

    def _step(self) -> None:
        if self._spin is None:
            self._timer.stop()
            return
        start, delta, t0, dur, idx = self._spin
        k = min(1.0, (time.time() - t0) / dur)
        self.rot = start + delta * (1.0 - (1.0 - k) ** 4)
        self.update()
        if k >= 1.0:
            self._spin = None
            self._timer.stop()
            self.rot %= 360.0
            self.winner = idx
            self.update()
            self._on_done(idx)

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0 + 8.0
        R = min(self.width(), self.height()) / 2.0 - 26.0
        # 外圈金边 + 圣诞小灯
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(150, 35, 48, 45))
        p.drawEllipse(QPointF(cx, cy + 4), R + 15, R + 15)
        p.setBrush(QColor("#C8102E"))
        p.drawEllipse(QPointF(cx, cy), R + 14, R + 14)
        p.setBrush(QColor("#F2C14E"))
        p.drawEllipse(QPointF(cx, cy), R + 4, R + 4)
        blink = int(time.time() * 6) % 2 if self.spinning() else 0
        for i in range(20):
            a = math.radians(i * 18 + 9)
            on = (i + blink) % 2 == 0
            p.setBrush(QColor("#FFF6C8") if on else QColor("#FFB3BC"))
            p.drawEllipse(QPointF(cx + math.sin(a) * (R + 9.5), cy - math.cos(a) * (R + 9.5)), 3.4, 3.4)

        rect = QRectF(cx - R, cy - R, 2 * R, 2 * R)
        if len(self.items) < 2:
            p.setBrush(QColor("#F3ECEC"))
            p.setPen(QPen(QColor("#E3D3D5"), 1.5))
            p.drawEllipse(rect)
            p.setPen(QColor("#B5838A"))
            _f12 = QFont("Microsoft YaHei UI", 12, QFont.Weight.Bold)
            if sys.platform != "win32":
                _f12.setFamilies(["Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI"])
            p.setFont(_f12)
            p.drawText(QRectF(cx - R, cy - R * 0.78, 2 * R, R * 0.62), Qt.AlignmentFlag.AlignCenter,
                       "在右边填好\n至少 2 个选项就能转啦~")
        else:
            secs = self.sectors()
            for i, ((name, _w), (a, span)) in enumerate(zip(self.items, secs)):
                base = QColor(WHEEL_COLORS[i % len(WHEEL_COLORS)])
                if self.winner >= 0 and i != self.winner:
                    base = base.lighter(125)
                    base.setAlpha(150)
                p.setBrush(base)
                p.setPen(QPen(QColor("#FFFFFF"), 2.0))
                sa = a + self.rot
                p.drawPie(rect, int(round((90.0 - sa - span) * 16)), int(round(span * 16)))
            if self.winner >= 0:
                a, span = secs[self.winner]
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor("#C8102E"), 3.5))
                p.drawPie(rect.adjusted(2, 2, -2, -2), int(round((90.0 - a - self.rot - span) * 16)), int(round(span * 16)))
            # 文字：沿半径从外往里写
            for i, ((name, _w), (a, span)) in enumerate(zip(self.items, secs)):
                chord = 2.0 * (R * 0.62) * math.sin(math.radians(min(span, 179.0)) / 2.0)
                px = int(np.clip(chord * 0.5, 9, 17))
                f = QFont("Microsoft YaHei UI")
                if sys.platform != "win32":
                    f.setFamilies(["Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI"])
                f.setPixelSize(px)
                f.setBold(True)
                p.setFont(f)
                fm = p.fontMetrics()
                txt = fm.elidedText(name, Qt.TextElideMode.ElideRight, int(R * 0.68))
                p.save()
                p.translate(cx, cy)
                mid = (a + span / 2.0 + self.rot) % 360.0
                p.setPen(QColor("#5C1A22") if not (self.winner >= 0 and i != self.winner) else QColor("#A58A8D"))
                if 180.0 < mid < 360.0:     # 左半圈的字翻过来，保证都是从左往右读、不倒着
                    p.rotate(mid + 90.0)
                    p.drawText(QRectF(-R * 0.94, -px, R * 0.7, px * 2),
                               Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, txt)
                else:
                    p.rotate(mid - 90.0)
                    p.drawText(QRectF(R * 0.24, -px, R * 0.7, px * 2),
                               Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, txt)
                p.restore()
        # 中间的按钮帽
        p.setPen(QPen(QColor("#FFFFFF"), 2.5))
        p.setBrush(QColor("#E34857"))
        p.drawEllipse(QPointF(cx, cy), 24, 24)
        p.setPen(QColor("#FFFFFF"))
        f = QFont("Microsoft YaHei UI")
        if sys.platform != "win32":
            f.setFamilies(["Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI"])
        f.setPixelSize(15)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(cx - 24, cy - 24, 48, 48), Qt.AlignmentFlag.AlignCenter, "转")
        # 正上方的指针
        path = QPainterPath()
        top = cy - R - 22
        path.moveTo(cx - 13, top)
        path.lineTo(cx + 13, top)
        path.lineTo(cx, top + 34)
        path.closeSubpath()
        p.setPen(QPen(QColor("#8A0A1A"), 2.0))
        p.setBrush(QColor("#C8102E"))
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFD54F"))
        p.drawEllipse(QPointF(cx, top + 7), 4.2, 4.2)
        p.end()


WHEEL_QSS = """
QLabel#WheelResult { font-size: 18px; font-weight: 800; color: #C62839; min-height: 26px; }
QLabel#PctLbl { font-size: 11px; color: #8A5A5F; min-width: 34px; }
QPushButton#DelBtn {
    border: none; border-radius: 9px; background: rgba(226, 91, 103, 25); color: #B73240;
    font-size: 12px; font-weight: 700; min-width: 20px; max-width: 20px; min-height: 20px; max-height: 20px;
}
QPushButton#DelBtn:hover { background: rgba(226, 91, 103, 80); }
QPushButton#SpinBtn {
    border: none; border-radius: 14px; padding: 8px 34px; font-family: "Microsoft YaHei UI", "Noto Sans CJK SC"; font-size: 15px;
    font-weight: 800; color: #FFFFFF;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #FF6B78, stop:1 #E33E4E);
}
QPushButton#SpinBtn:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #FF7D88, stop:1 #EA4A5A); }
QPushButton#SpinBtn:disabled { background: #E9D9DA; }
QSpinBox { padding: 3px 2px; font-weight: 700; }
"""


class LuckyWheelWindow(_DraggableCard):
    """🎡 幸运转盘：左边是转盘，右边写问题、选项和比重；可以存好几个转盘。"""

    def __init__(self, avatar_pm: QPixmap, pet: "KotonePet") -> None:
        super().__init__()
        self.pet = pet
        self.setWindowTitle("Kotone 幸运转盘")
        self._rng = random.SystemRandom()      # 纯随机
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS + SHOP_QSS + AI_CHAT_QSS + WHEEL_QSS))
        _card_header(lay, avatar_pm, "🎡 幸运转盘", self.close)

        main = QHBoxLayout()
        main.setSpacing(14)
        lay.addLayout(main)

        # 左边：转盘 + 结果 + 开转按钮
        left = QVBoxLayout()
        left.setSpacing(6)
        self.q_lbl = QLabel("")
        self.q_lbl.setObjectName("SectionLbl")
        self.q_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(self.q_lbl)
        self.wheel = WheelWidget(self._spin_done)
        left.addWidget(self.wheel, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.result_lbl = QLabel("")
        self.result_lbl.setObjectName("WheelResult")
        self.result_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(self.result_lbl)
        self.spin_btn = QPushButton("🎡 转一下！")
        self.spin_btn.setObjectName("SpinBtn")
        self.spin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.spin_btn.clicked.connect(self.spin)
        left.addWidget(self.spin_btn, alignment=Qt.AlignmentFlag.AlignHCenter)
        main.addLayout(left)

        # 右边：编辑区
        self.editor = QWidget()
        self.editor.setObjectName("WheelEditor")
        self.editor.setStyleSheet("QWidget#WheelEditor { background: transparent; }")
        self.editor.setFixedWidth(310)
        ed = QVBoxLayout(self.editor)
        ed.setContentsMargins(0, 0, 0, 0)
        ed.setSpacing(6)
        saved_row = QHBoxLayout()
        saved_row.setSpacing(4)
        self.saved_combo = QComboBox()
        self.saved_combo.setMaxVisibleItems(12)
        self.saved_combo.activated.connect(self._switch)
        saved_row.addWidget(self.saved_combo, 1)
        self.new_btn = QPushButton("＋ 新转盘")
        self.new_btn.setObjectName("MiniBtn")
        self.new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_btn.clicked.connect(self._new_wheel)
        saved_row.addWidget(self.new_btn)
        self.del_wheel_btn = QPushButton("🗑")
        self.del_wheel_btn.setObjectName("MiniBtn")
        self.del_wheel_btn.setToolTip("删除这个转盘")
        self.del_wheel_btn.clicked.connect(self._delete_wheel)
        saved_row.addWidget(self.del_wheel_btn)
        ed.addLayout(saved_row)

        q_lbl = QLabel("这个转盘要决定什么？")
        q_lbl.setObjectName("FieldLbl")
        ed.addWidget(q_lbl)
        self.q_edit = QLineEdit()
        self.q_edit.setMaxLength(30)
        self.q_edit.setPlaceholderText("比如：午饭吃什么？")
        self.q_edit.textEdited.connect(self._on_q_edited)
        ed.addWidget(self.q_edit)

        opt_head = QHBoxLayout()
        self.opt_title = QLabel("")
        self.opt_title.setObjectName("FieldLbl")
        opt_head.addWidget(self.opt_title)
        opt_head.addStretch()
        self.even_btn = QPushButton("恢复均分")
        self.even_btn.setObjectName("MiniBtn")
        self.even_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.even_btn.setToolTip("把所有选项的比重都改回 1")
        self.even_btn.clicked.connect(self._even)
        opt_head.addWidget(self.even_btn)
        ed.addLayout(opt_head)

        self.rows_lay = QVBoxLayout()
        self.rows_lay.setSpacing(4)
        ed.addLayout(self.rows_lay)
        self.add_btn = QPushButton("＋ 添加选项")
        self.add_btn.setObjectName("SecondaryBtn")
        self.add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_btn.clicked.connect(self._add_item)
        ed.addWidget(self.add_btn)
        hint = QLabel("比重越大，那一格越大、越容易转到。\n默认每项一样大。结果完全随机。")
        hint.setObjectName("HintLbl")
        hint.setWordWrap(True)
        ed.addWidget(hint)
        ed.addStretch()
        main.addWidget(self.editor)

        self._rows: List[Tuple[QLineEdit, QSpinBox, QLabel]] = []
        self.reload()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and not self.wheel.spinning():
            self.close()
        else:
            super().keyPressEvent(event)

    @property
    def data(self) -> dict:
        return self.pet.wheels[self.pet.wheel_index]

    # --- 列表 / 切换 ---

    def _fill_saved(self) -> None:
        self.saved_combo.blockSignals(True)
        self.saved_combo.clear()
        for i, w in enumerate(self.pet.wheels):
            self.saved_combo.addItem(f"🎡 {w['q'] or '（还没写问题的转盘）'}", i)
        self.saved_combo.setCurrentIndex(self.pet.wheel_index)
        self.saved_combo.blockSignals(False)
        self.new_btn.setEnabled(len(self.pet.wheels) < WHEEL_MAX_SAVED)

    def reload(self) -> None:
        self._fill_saved()
        d = self.data
        self.q_edit.setText(d["q"])
        self._rebuild_rows()
        self.result_lbl.setText(f"上次：{d['last']}" if d.get("last") else "")
        self._refresh_wheel()

    def _switch(self, idx: int) -> None:
        if self.wheel.spinning():
            self.saved_combo.setCurrentIndex(self.pet.wheel_index)
            return
        self.pet.wheel_index = int(self.saved_combo.itemData(idx))
        self.pet.save_soon()
        self.reload()

    def _new_wheel(self) -> None:
        if self.wheel.spinning() or len(self.pet.wheels) >= WHEEL_MAX_SAVED:
            return
        self.pet.wheels.append(new_wheel())
        self.pet.wheel_index = len(self.pet.wheels) - 1
        self.pet.save_soon()
        self.reload()
        self.q_edit.setFocus()

    def _delete_wheel(self) -> None:
        if self.wheel.spinning():
            return
        del self.pet.wheels[self.pet.wheel_index]
        if not self.pet.wheels:
            self.pet.wheels.append(new_wheel())
        self.pet.wheel_index = min(self.pet.wheel_index, len(self.pet.wheels) - 1)
        self.pet.save_soon()
        self.reload()

    # --- 编辑 ---

    def _rebuild_rows(self) -> None:
        while self.rows_lay.count():
            it = self.rows_lay.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        self._rows = []
        for i, item in enumerate(self.data["items"]):
            row = QWidget()
            row.setObjectName("OptRow")
            row.setStyleSheet("QWidget#OptRow { background: transparent; }")
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(4)
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {WHEEL_COLORS[i % len(WHEEL_COLORS)]}; font-size: 14px;")
            h.addWidget(dot)
            name = QLineEdit(item["name"])
            name.setMaxLength(16)
            name.setPlaceholderText(f"比如：{['米饭', '面条', '披萨', '饺子', '汉堡'][i % 5]}")
            name.textEdited.connect(lambda text, k=i: self._on_name(k, text))
            h.addWidget(name, 1)
            w = QSpinBox()
            w.setRange(1, 99)
            w.setValue(int(item["w"]))
            w.setToolTip("比重（1~99）")
            w.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            w.setFixedWidth(40)
            w.valueChanged.connect(lambda v, k=i: self._on_weight(k, v))
            minus = QPushButton("−")
            minus.setObjectName("DelBtn")
            minus.setToolTip("比重 -1")
            minus.setAutoRepeat(True)
            minus.clicked.connect(lambda _c=False, box=w: box.stepDown())
            plus = QPushButton("+")
            plus.setObjectName("DelBtn")
            plus.setToolTip("比重 +1")
            plus.setAutoRepeat(True)
            plus.clicked.connect(lambda _c=False, box=w: box.stepUp())
            h.addWidget(minus)
            h.addWidget(w)
            h.addWidget(plus)
            pct = QLabel("")
            pct.setObjectName("PctLbl")
            pct.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            h.addWidget(pct)
            rm = QPushButton("✕")
            rm.setObjectName("DelBtn")
            rm.setCursor(Qt.CursorShape.PointingHandCursor)
            rm.setToolTip("删掉这个选项")
            rm.clicked.connect(lambda _c=False, k=i: self._remove_item(k))
            h.addWidget(rm)
            self.rows_lay.addWidget(row)
            self._rows.append((name, w, pct))
        n = len(self.data["items"])
        self.opt_title.setText(f"选项（{n}/{WHEEL_MAX_ITEMS}）")
        self.add_btn.setEnabled(n < WHEEL_MAX_ITEMS)
        self.add_btn.setText("＋ 添加选项" if n < WHEEL_MAX_ITEMS else "最多 10 个选项啦")
        self._update_pct()
        QTimer.singleShot(0, self.adjustSize)

    def _update_pct(self) -> None:
        total = sum(int(it["w"]) for it in self.data["items"] if it["name"].strip()) or 0
        for (name, _w, pct), it in zip(self._rows, self.data["items"]):
            if it["name"].strip() and total:
                pct.setText(f"{100.0 * int(it['w']) / total:.0f}%")
            else:
                pct.setText("—")

    def _refresh_wheel(self) -> None:
        self.wheel.set_items(wheel_entries(self.data))
        self.q_lbl.setText(self.data["q"] or "幸运转盘")
        self.spin_btn.setEnabled(len(wheel_entries(self.data)) >= 2 and not self.wheel.spinning())

    def _changed(self) -> None:
        self._update_pct()
        self._refresh_wheel()
        self.pet.save_soon()

    def _on_q_edited(self, text: str) -> None:
        self.data["q"] = text.strip()
        self.saved_combo.setItemText(self.pet.wheel_index, f"🎡 {self.data['q'] or '（还没写问题的转盘）'}")
        self._changed()

    def _on_name(self, k: int, text: str) -> None:
        self.data["items"][k]["name"] = text.strip()
        self.result_lbl.setText("")
        self._changed()

    def _on_weight(self, k: int, v: int) -> None:
        self.data["items"][k]["w"] = int(v)
        self._changed()

    def _even(self) -> None:
        for it in self.data["items"]:
            it["w"] = 1
        for _name, w, _pct in self._rows:
            w.blockSignals(True)
            w.setValue(1)
            w.blockSignals(False)
        self._changed()

    def _add_item(self) -> None:
        if len(self.data["items"]) >= WHEEL_MAX_ITEMS or self.wheel.spinning():
            return
        self.data["items"].append({"name": "", "w": 1})
        self._rebuild_rows()
        self._changed()
        self._rows[-1][0].setFocus()

    def _remove_item(self, k: int) -> None:
        if self.wheel.spinning():
            return
        del self.data["items"][k]
        self._rebuild_rows()
        self._changed()

    # --- 转 ---

    def spin(self) -> bool:
        entries = wheel_entries(self.data)
        if len(entries) < 2 or self.wheel.spinning():
            return False
        idx = self._rng.choices(range(len(entries)), weights=[w for _, w in entries])[0]
        self.wheel.set_items(entries)
        self.wheel.spin_to(idx, self._rng)
        self.spin_btn.setEnabled(False)
        self.editor.setEnabled(False)
        self.result_lbl.setText("转呀转…")
        self.pet.wheel_started()
        return True

    def _spin_done(self, idx: int) -> None:
        name = self.wheel.items[idx][0]
        self.data["last"] = name
        self.result_lbl.setText(f"🎉 {name}")
        self.spin_btn.setEnabled(True)
        self.editor.setEnabled(True)
        self.pet.wheel_result(self.data["q"], name)

    def closeEvent(self, event) -> None:
        if self.wheel.spinning():         # 转到一半关掉：这次不算
            self.wheel._timer.stop()
            self.wheel._spin = None
            self.spin_btn.setEnabled(True)
            self.editor.setEnabled(True)
            self.result_lbl.setText("")
        self.pet.save_soon()
        super().closeEvent(event)

    def open_at(self, x: int, y: int) -> None:
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()


# =============================================================================
# 🎋 今日运势窗口：先摇签筒，掉出一支签，再展开签文
# =============================================================================

class OmikujiTube(QWidget):
    """摇签筒动画：摇几下 → 倒过来 → 掉出一支签 → 显示“第 X 番”。"""

    T_SHAKE, T_FLIP, T_STICK, T_NUM, T_END = 1.25, 1.65, 2.15, 2.75, 3.05

    def __init__(self, on_done) -> None:
        super().__init__()
        self._on_done = on_done
        self.no = 1
        self._t0 = 0.0
        self._running = False
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._step)
        self.setFixedHeight(250)

    def start(self, no: int) -> None:
        self.no = no
        self._t0 = time.time()
        self._running = True
        self._timer.start()
        self.update()

    def stop(self) -> None:
        self._running = False
        self._timer.stop()

    def _step(self) -> None:
        t = time.time() - self._t0
        self.update()
        if t >= self.T_END and self._running:
            self.stop()
            if self.isVisible():
                self._on_done()

    def paintEvent(self, _ev) -> None:
        t = (time.time() - self._t0) if self._running else 0.0
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = 74.0, 136.0
        cx, cy = self.width() / 2.0, self.height() / 2.0 + 6.0
        # 摇晃 / 翻转的角度
        if t < self.T_SHAKE:
            env = math.sin(math.pi * min(1.0, t / self.T_SHAKE))
            ang = 17.0 * math.sin(t * 21.0) * env
            dy = -abs(math.sin(t * 21.0)) * 6.0 * env
        elif t < self.T_FLIP:
            k = (t - self.T_SHAKE) / (self.T_FLIP - self.T_SHAKE)
            k = k * k * (3 - 2 * k)
            ang, dy = 165.0 * k, -10.0 * k
        else:
            ang, dy = 165.0, -10.0
        ext = 0.0
        if t >= self.T_FLIP:
            k = min(1.0, (t - self.T_FLIP) / (self.T_STICK - self.T_FLIP))
            ext = 62.0 * (1 - (1 - k) ** 3)

        p.save()
        p.translate(cx, cy + dy)
        p.rotate(ang)
        # 签（先画，筒身会盖住还在里面的部分）
        stick = QRectF(-4.0, -H / 2 - ext, 8.0, 80.0)
        p.setPen(QPen(QColor("#C9A36B"), 1.0))
        p.setBrush(QColor("#F6E2B8"))
        p.drawRoundedRect(stick, 2.5, 2.5)
        if ext > 2:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#C8102E"))
            p.drawRoundedRect(QRectF(-4.0, -H / 2 - ext, 8.0, 10.0), 2.5, 2.5)
        # 六角筒：左右两个侧面暗一点
        body = QRectF(-W / 2, -H / 2, W, H)
        p.setPen(QPen(QColor("#7A0A18"), 1.6))
        p.setBrush(QColor("#B80F27"))
        p.drawRoundedRect(body, 9, 9)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#D42A3E"))
        p.drawRect(QRectF(-W / 2 + 16, -H / 2 + 1, W - 32, H - 2))
        # 金色箍
        p.setBrush(QColor("#E8B83A"))
        for yy in (-H / 2 + 10, H / 2 - 18):
            p.drawRect(QRectF(-W / 2 + 1, yy, W - 2, 8))
        # 顶部小孔
        p.setBrush(QColor("#3A0A10"))
        p.drawEllipse(QPointF(0, -H / 2 + 4), 6, 3)
        # 竖排“御神籤”
        p.setPen(QColor("#FFF4D6"))
        p.setFont(QFont("KaiTi", 17, QFont.Weight.Bold))
        for i, ch in enumerate("御神籤"):
            p.drawText(QRectF(-16, -H / 2 + 26 + i * 27, 32, 28), Qt.AlignmentFlag.AlignCenter, ch)
        p.restore()

        # “第 X 番”
        if t >= self.T_STICK:
            a = min(1.0, (t - self.T_STICK) / 0.35)
            p.setOpacity(a)
            p.setPen(QColor("#C8102E"))
            p.setFont(QFont("KaiTi", 20, QFont.Weight.Bold))
            p.drawText(QRectF(0, 4, self.width(), 34), Qt.AlignmentFlag.AlignCenter, f"第 {cn_number(self.no)} 番")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FFC928"))
            for i in range(8):
                r = 92 + 10 * math.sin(i * 1.7)
                aa = i * math.pi / 4 + t * 1.4
                sx, sy = cx + math.cos(aa) * r, cy - 30 + math.sin(aa) * r * 0.55
                s = 3.5 * a
                path = QPainterPath()
                path.moveTo(sx, sy - s * 2)
                path.lineTo(sx + s * 0.6, sy - s * 0.6)
                path.lineTo(sx + s * 2, sy)
                path.lineTo(sx + s * 0.6, sy + s * 0.6)
                path.lineTo(sx, sy + s * 2)
                path.lineTo(sx - s * 0.6, sy + s * 0.6)
                path.lineTo(sx - s * 2, sy)
                path.lineTo(sx - s * 0.6, sy - s * 0.6)
                path.closeSubpath()
                p.drawPath(path)
        elif not self._running:
            p.setPen(QColor("#B5838A"))
            _f10 = QFont("Microsoft YaHei UI", 10)
            if sys.platform != "win32":
                _f10.setFamilies(["Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI"])
            p.setFont(_f10)
            p.drawText(QRectF(0, 6, self.width(), 24), Qt.AlignmentFlag.AlignCenter, "诚心默念想问的事…")
        p.end()


OMIKUJI_QSS = """
QFrame#OmiPaper {
    background: #FFFBF1;
    border: 2px solid #C8102E;
    border-radius: 8px;
}
QFrame#OmiInner { background: transparent; border: 1px solid rgba(200, 16, 46, 90); border-radius: 5px; }
QLabel { background: transparent; }
QLabel#OmiTag { font-family: "KaiTi", "Microsoft YaHei UI", "Noto Sans CJK SC"; font-size: 17px; font-weight: 800; color: #C8102E; }
QLabel#OmiNo { font-family: "Microsoft YaHei UI", "Noto Sans CJK SC"; font-size: 13px; font-weight: 700; color: #8A4A50; }
QLabel#OmiDate { font-family: "Microsoft YaHei UI", "Noto Sans CJK SC"; font-size: 15px; font-weight: 700; color: #4A2226; }
QLabel#OmiGz { font-family: "Microsoft YaHei UI", "Noto Sans CJK SC"; font-size: 13px; font-weight: 600; color: #9A2A36; }
QLabel#OmiStamp {
    font-family: "Microsoft YaHei UI", "Noto Sans CJK SC"; font-size: 13px; font-weight: 800; color: #C8102E;
    border: 2px solid #C8102E; border-radius: 6px; padding: 1px 6px;
}
QLabel#OmiHead { font-family: "Microsoft YaHei UI", "Noto Sans CJK SC"; font-size: 13px; font-weight: 800; color: #C8102E; }
QLabel#OmiText { font-family: "Microsoft YaHei UI", "Noto Sans CJK SC"; font-size: 13px; color: #3A1A1E; }
QLabel#OmiSmall { font-family: "Microsoft YaHei UI", "Noto Sans CJK SC"; font-size: 12px; color: #5C282C; }
QFrame#OmiLine { background: rgba(200, 16, 46, 120); max-height: 1px; min-height: 1px; border: none; }
"""


class OmikujiWindow(_DraggableCard):
    """🎋 今日运势：摇签筒抽一支签，签文像神社的御神签一样。"""

    def __init__(self, avatar_pm: QPixmap, pet: "KotonePet") -> None:
        super().__init__()
        self.pet = pet
        self.setWindowTitle("Kotone 今日运势")
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS + OMIKUJI_QSS))
        _card_header(lay, avatar_pm, "🎋 今日运势", self.close)
        self.body = lay
        self.tube = OmikujiTube(self._tube_done)
        lay.addWidget(self.tube)
        self.paper: Optional[QFrame] = None
        self.btn_row = QHBoxLayout()
        lay.addLayout(self.btn_row)
        self.setFixedWidth(400)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        self.tube.stop()
        super().closeEvent(event)

    def _clear(self) -> None:
        if self.paper is not None:
            self.paper.deleteLater()
            self.paper = None
        while self.btn_row.count():
            it = self.btn_row.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()

    def start_draw(self, no: int) -> None:
        self._clear()
        self.tube.show()
        self.tube.start(no)
        hint = QLabel("签筒摇呀摇…")
        hint.setObjectName("HintLbl")
        self.btn_row.addStretch()
        self.btn_row.addWidget(hint)
        self.btn_row.addStretch()
        self._fit()

    def _tube_done(self) -> None:
        self.pet.omikuji_reveal()

    def _fit(self) -> None:
        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        self.adjustSize()
        QTimer.singleShot(0, self.adjustSize)

    def show_result(self, data: dict) -> None:
        self.tube.stop()
        self.tube.hide()
        self._clear()
        lv = OMIKUJI_LEVELS[int(data["level"])]
        day = datetime.date.fromisoformat(data["date"])
        gy, gm, gd, animal = ganzhi_date(day)

        paper = QFrame()
        paper.setObjectName("OmiPaper")
        outer = QVBoxLayout(paper)
        outer.setContentsMargins(7, 7, 7, 7)
        inner = QFrame()
        inner.setObjectName("OmiInner")
        outer.addWidget(inner)
        v = QVBoxLayout(inner)
        v.setContentsMargins(14, 10, 14, 12)
        v.setSpacing(5)

        top = QHBoxLayout()
        tag = QLabel("⛩ 御神籤")
        tag.setObjectName("OmiTag")
        top.addWidget(tag)
        top.addStretch()
        no = QLabel(f"第{cn_number(int(data['no']))}番")
        no.setObjectName("OmiNo")
        top.addWidget(no)
        v.addLayout(top)

        mid = QHBoxLayout()
        mid.addStretch()
        big = QLabel(lv.name)
        big.setStyleSheet(f'font-family: "KaiTi", "Microsoft YaHei UI", "Noto Sans CJK SC"; font-size: 52px; font-weight: 900; color: {lv.color};')
        mid.addWidget(big)
        if data.get("tied"):
            stamp = QLabel("🎀 已化解 · 转吉")
            stamp.setObjectName("OmiStamp")
            mid.addSpacing(8)
            mid.addWidget(stamp, alignment=Qt.AlignmentFlag.AlignVCenter)
        mid.addStretch()
        v.addLayout(mid)

        date_lbl = QLabel(f"{day.year}年{day.month}月{day.day}日　星期{WEEKDAY_CN[day.weekday()]}")
        date_lbl.setObjectName("OmiDate")
        date_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(date_lbl)
        gz_lbl = QLabel(f"{gy}年（{animal}年）· {gm}月 · {gd}日")
        gz_lbl.setObjectName("OmiGz")
        gz_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(gz_lbl)

        def line() -> None:
            ln = QFrame()
            ln.setObjectName("OmiLine")
            v.addWidget(ln)

        line()
        adv_head = QLabel("【谏言】")
        adv_head.setObjectName("OmiHead")
        v.addWidget(adv_head)
        adv = QLabel(data["advice"])
        adv.setObjectName("OmiText")
        adv.setWordWrap(True)
        v.addWidget(adv)
        if data.get("tied"):
            tied = QLabel("签已系在签绳上，坏运气交给神明大人保管啦。今天有 Kotone 守护你♡")
            tied.setObjectName("OmiSmall")
            tied.setWordWrap(True)
            tied.setStyleSheet("color: #C8102E;")
            v.addWidget(tied)
        line()

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        for r, (name, text) in enumerate(data["fields"]):
            h = QLabel(name)
            h.setObjectName("OmiHead")
            grid.addWidget(h, r, 0, alignment=Qt.AlignmentFlag.AlignTop)
            t = QLabel(text)
            t.setObjectName("OmiText")
            t.setWordWrap(True)
            grid.addWidget(t, r, 1)
        grid.setColumnStretch(1, 1)
        v.addLayout(grid)
        line()

        for head, text in (("宜", "、".join(data["good"])), ("忌", "、".join(data["bad"]))):
            row = QHBoxLayout()
            h = QLabel(head)
            h.setObjectName("OmiHead")
            h.setFixedWidth(20)
            row.addWidget(h)
            t = QLabel(text)
            t.setObjectName("OmiText")
            t.setWordWrap(True)
            row.addWidget(t, 1)
            v.addLayout(row)
        lucky = QLabel(f"幸运色：{data['color']}　　幸运物：{data['item']}\n"
                       f"吉方位：{data['dir']}　　吉时：{data['hour']}")
        lucky.setObjectName("OmiSmall")
        v.addWidget(lucky)

        self.paper = paper
        self.body.insertWidget(self.body.indexOf(self.tube) + 1, paper)

        if lv.tier == "bad" and not data.get("tied"):
            note = QLabel("抽到不好的签，\n就把它系在签绳上吧")
            note.setObjectName("HintLbl")
            self.btn_row.addWidget(note)
            self.btn_row.addStretch()
            tie = QPushButton("🎀 系上签绳化解")
            tie.setObjectName("PrimaryBtn")
            tie.setCursor(Qt.CursorShape.PointingHandCursor)
            tie.clicked.connect(lambda _c=False: self.pet.omikuji_tie())
            self.btn_row.addWidget(tie)
        else:
            note = QLabel("每天只能抽一支签，明天再来吧~")
            note.setObjectName("HintLbl")
            self.btn_row.addWidget(note)
            self.btn_row.addStretch()
            ok = QPushButton("收下好运✨" if lv.tier != "bad" else "好哒♡")
            ok.setObjectName("PrimaryBtn")
            ok.setCursor(Qt.CursorShape.PointingHandCursor)
            ok.clicked.connect(self.close)
            self.btn_row.addWidget(ok)
        self._fit()

    def open_at(self, x: int, y: int) -> None:
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()


# =============================================================================
# 🤖 AI 聊天：填上各家公司的 API key，让她自己回复，也会偶尔主动搭话
# =============================================================================

@dataclass
class AIProvider:
    id: str
    name: str
    kind: str              # "openai"：OpenAI 兼容接口（大部分公司都支持）；"anthropic"：Claude 官方组件
    base_url: str
    models: List[str]
    key_url: str
    note: str = ""


AI_PROVIDERS: List[AIProvider] = [
    AIProvider("deepseek", "DeepSeek（深度求索）", "openai", "https://api.deepseek.com/v1",
               ["deepseek-chat", "deepseek-reasoner"], "https://platform.deepseek.com/api_keys",
               "便宜好用，国内直接连"),
    AIProvider("qwen", "通义千问（阿里云百炼）", "openai", "https://dashscope.aliyuncs.com/compatible-mode/v1",
               ["qwen-plus", "qwen-turbo", "qwen-max"], "https://bailian.console.aliyun.com/",
               "国内直接连"),
    AIProvider("kimi", "Kimi（月之暗面）", "openai", "https://api.moonshot.cn/v1",
               ["moonshot-v1-8k", "kimi-latest"], "https://platform.moonshot.cn/console/api-keys",
               "国内直接连"),
    AIProvider("glm", "智谱 GLM", "openai", "https://open.bigmodel.cn/api/paas/v4",
               ["glm-4-flash", "glm-4-plus"], "https://open.bigmodel.cn/usercenter/apikeys",
               "国内直接连，glm-4-flash 是免费模型"),
    AIProvider("doubao", "豆包（火山方舟）", "openai", "https://ark.cn-beijing.volces.com/api/v3",
               [], "https://console.volcengine.com/ark",
               "模型名填方舟控制台里的“模型 ID”或“接入点 ID”"),
    AIProvider("siliconflow", "硅基流动 SiliconFlow", "openai", "https://api.siliconflow.cn/v1",
               ["deepseek-ai/DeepSeek-V3", "Qwen/Qwen2.5-7B-Instruct"], "https://cloud.siliconflow.cn/account/ak",
               "一个 key 能用很多开源模型"),
    AIProvider("openai", "OpenAI（ChatGPT）", "openai", "https://api.openai.com/v1",
               ["gpt-4o-mini", "gpt-4o"], "https://platform.openai.com/api-keys",
               "国内可能需要开代理"),
    AIProvider("gemini", "Google Gemini", "openai", "https://generativelanguage.googleapis.com/v1beta/openai",
               ["gemini-2.5-flash", "gemini-2.5-pro"], "https://aistudio.google.com/apikey",
               "国内可能需要开代理"),
    AIProvider("claude", "Claude（Anthropic）", "anthropic", "",
               ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"], "https://platform.claude.com/settings/keys",
               "需要先装 anthropic 组件（python -m pip install anthropic）；国内可能需要开代理"),
    AIProvider("custom", "自定义（OpenAI 兼容接口）", "openai", "",
               [], "",
               "填接口地址，比如本地 Ollama：http://localhost:11434/v1（本地模型可以不填 key）"),
]
AI_PROVIDER_BY_ID: Dict[str, AIProvider] = {p.id: p for p in AI_PROVIDERS}

AI_PROACTIVE_LEVELS: List[Tuple[str, str, Optional[Tuple[float, float]]]] = [
    ("关闭", "off", None),
    ("偶尔（大约每小时 1 次）", "low", (40.0, 80.0)),
    ("经常（大约每 20 分钟 1 次）", "high", (14.0, 26.0)),
]
AI_PROACTIVE_DAILY_CAP = 24        # 主动搭话每天最多几次（防止花太多钱）
AI_HISTORY_SEND = 16               # 每次带上最近几条聊天记录，让她记得上下文
AI_HISTORY_KEEP = 80               # 存档里最多保存几条
AI_MOODS = ("开心", "害羞", "惊讶", "难过", "生气", "困")
_AI_MOOD_RE = re.compile(r"[\[【](%s)[\]】]" % "|".join(AI_MOODS))
_AI_THINK_RE = re.compile(r"<think>.*?</think>", re.S)


class AIError(Exception):
    """调用 AI 失败，消息是给用户看的中文说明。"""


# --- 🔐 API key 用 Windows 自带的 DPAPI 加密保存（只有这台电脑上的你这个账户能解开） ---

class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.c_void_p)]


def _dpapi(data: bytes, protect: bool) -> Optional[bytes]:
    try:
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
        fn.restype = ctypes.c_int
        fn.argtypes = [ctypes.POINTER(_DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                       ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_DATA_BLOB)]
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        buf = ctypes.create_string_buffer(data, len(data))
        blob_in = _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.c_void_p))
        blob_out = _DATA_BLOB()
        if not fn(ctypes.byref(blob_in), None, None, None, None, 0x1, ctypes.byref(blob_out)):
            return None
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            kernel32.LocalFree(blob_out.pbData)
    except Exception:
        return None


def protect_secret(text: str) -> str:
    if not text:
        return ""
    if IS_LINUX:
        try:
            enc = _linux.protect_secret(text)
            if enc is not None:
                return enc
        except Exception:
            pass
        log.warning("本机没有可用的加密库（cryptography），API key 只做了简单编码")
        return "b64:" + base64.b64encode(text.encode("utf-8")).decode("ascii")
    enc = _dpapi(text.encode("utf-8"), True)
    if enc is not None:
        return "dpapi:" + base64.b64encode(enc).decode("ascii")
    log.warning("DPAPI 加密不可用，API key 只做了简单编码")
    return "b64:" + base64.b64encode(text.encode("utf-8")).decode("ascii")


def unprotect_secret(stored: str) -> str:
    try:
        if IS_LINUX:
            return _linux.unprotect_secret(stored)
        if stored.startswith("dpapi:"):
            raw = _dpapi(base64.b64decode(stored[6:]), False)
            return raw.decode("utf-8") if raw is not None else ""
        if stored.startswith("b64:"):
            return base64.b64decode(stored[4:]).decode("utf-8")
    except Exception:
        pass
    return ""


def mask_key(key: str) -> str:
    return ("••••" + key[-4:]) if len(key) > 8 else "••••"


# --- 🌐 调用各家公司的接口（在后台线程里跑，不会卡住桌宠） ---

def _http_error_text(status: int, detail: str) -> str:
    base = {
        400: "请求被拒绝了（400），可能是模型名不对",
        401: "API key 不对或者已经失效（401）",
        402: "账户余额不足（402），去那家公司的网站充值一下吧",
        403: "没有权限（403），可能是 key 没开通这个模型，或者所在地区不支持",
        404: "找不到这个模型或接口地址（404），检查一下模型名",
        429: "请求太频繁，或者额度/余额用完了（429）",
    }.get(status)
    if base is None:
        base = f"服务器那边出错了（{status}），等一会儿再试试" if status >= 500 else f"请求失败（{status}）"
    detail = re.sub(r"\s+", " ", detail or "").strip()
    return base + (f"\n对方说：{detail[:140]}" if detail else "")


def _json_error_detail(raw: bytes) -> str:
    try:
        obj = json.loads(raw.decode("utf-8", "replace"))
        err = obj.get("error", obj) if isinstance(obj, dict) else obj
        if isinstance(err, dict):
            return str(err.get("message") or err.get("msg") or err.get("code") or "")
        if isinstance(err, list) and err and isinstance(err[0], dict):
            return str(err[0].get("error", {}).get("message", ""))
        return str(err)
    except Exception:
        return raw.decode("utf-8", "replace")[:140]


def _http_json(url: str, key: str, body: Optional[dict], timeout: float) -> dict:
    headers = {"Content-Type": "application/json", "User-Agent": "KotonePet/1.0"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            detail = _json_error_detail(e.read())
        except Exception:
            detail = ""
        raise AIError(_http_error_text(e.code, detail)) from None
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, TimeoutError) or "timed out" in str(reason):
            raise AIError("等太久没有回应（超时），网络可能不太好") from None
        raise AIError(f"连不上服务器，检查一下网络或接口地址\n（{reason}）") from None
    except TimeoutError:
        raise AIError("等太久没有回应（超时），网络可能不太好") from None
    except (ValueError, UnicodeDecodeError):
        raise AIError("服务器返回的内容看不懂，接口地址可能填错了") from None


def _clean_reply(text: str) -> str:
    text = _AI_THINK_RE.sub("", text or "")
    text = text.replace("**", "").replace("`", "")
    return text.strip()


def _claude_effort_ok(model: str) -> bool:
    return bool(re.match(r"claude-(opus|sonnet|haiku|fable|mythos)-5", model)) or model in (
        "claude-opus-4-8", "claude-opus-4-7", "claude-opus-4-6", "claude-sonnet-4-6")


def _claude_fallback_ok(model: str) -> bool:
    return model in ("claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5") or model.startswith(
        ("claude-fable-5", "claude-mythos-5"))


def _import_anthropic():
    try:
        import anthropic  # noqa: PLC0415  （没装就不能用 Claude，其他公司不受影响）
        return anthropic
    except ImportError:
        raise AIError("要用 Claude，需要先安装 anthropic 组件：\n在命令行运行  python -m pip install anthropic\n装好后重启桌宠") from None


def _claude_error(anthropic, e: Exception) -> AIError:
    if isinstance(e, anthropic.APIStatusError):
        return AIError(_http_error_text(int(e.status_code), str(getattr(e, "message", ""))))
    if isinstance(e, anthropic.APIConnectionError):
        return AIError("连不上 Claude 的服务器，检查一下网络或代理")
    return AIError(f"出错了：{e}")


def ai_chat_request(cfg: dict, system: str, messages: List[dict], timeout: float = 45.0) -> str:
    """发一次聊天请求，返回她的回复（失败抛 AIError）。cfg: kind / key / model / base_url / provider。"""
    model = (cfg.get("model") or "").strip()
    if not model:
        raise AIError("还没有填模型名")
    key = cfg.get("key", "")
    if cfg.get("kind") == "anthropic":
        anthropic = _import_anthropic()
        client = anthropic.Anthropic(api_key=key, timeout=timeout, max_retries=1)
        kwargs = dict(model=model, max_tokens=2048, system=system, messages=messages)
        if _claude_effort_ok(model):
            kwargs["output_config"] = {"effort": "low"}       # 聊天用低档思考就够了，回得快也省钱
        try:
            if _claude_fallback_ok(model):
                resp = client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
            else:
                resp = client.messages.create(**kwargs)
        except anthropic.APIError as e:
            raise _claude_error(anthropic, e) from None
        if resp.stop_reason == "refusal":
            return "[难过]这个话题我不太方便聊呢…换个话题好不好？"
        text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
    else:
        base = (cfg.get("base_url") or "").strip().rstrip("/")
        if not base:
            raise AIError("还没有填接口地址")
        body: dict = {"model": model, "messages": [{"role": "system", "content": system}] + messages}
        if cfg.get("provider") == "openai":
            body["max_completion_tokens"] = 1024
        else:
            body["max_tokens"] = 600
        data = _http_json(base + "/chat/completions", key, body, timeout)
        try:
            content = data["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            raise AIError("服务器返回的内容格式不对，接口地址可能填错了") from None
        if isinstance(content, list):
            content = "".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
        text = str(content)
    text = _clean_reply(text)
    if not text:
        raise AIError("她没想出要说什么…（返回的内容是空的）")
    return text


def ai_list_models(cfg: dict, timeout: float = 20.0) -> List[str]:
    """问那家公司这个 key 能用哪些模型。"""
    if cfg.get("kind") == "anthropic":
        anthropic = _import_anthropic()
        client = anthropic.Anthropic(api_key=cfg.get("key", ""), timeout=timeout, max_retries=1)
        try:
            return [m.id for m in client.models.list()]
        except anthropic.APIError as e:
            raise _claude_error(anthropic, e) from None
    base = (cfg.get("base_url") or "").strip().rstrip("/")
    if not base:
        raise AIError("还没有填接口地址")
    data = _http_json(base + "/models", cfg.get("key", ""), None, timeout)
    items = data.get("data", data.get("models", [])) if isinstance(data, dict) else []
    ids = []
    for it in items:
        mid = it.get("id") or it.get("name") if isinstance(it, dict) else it
        if mid:
            ids.append(str(mid).replace("models/", ""))
    return sorted(set(ids))


# =============================================================================
# 天气（Open-Meteo：免费、不用注册、不用 key；只会把你填的城市名 / 经纬度发过去）
# =============================================================================
WEATHER_GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
WEATHER_API_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_REFRESH_SEC = 3600

WEATHER_CODES: Dict[int, Tuple[str, str]] = {
    0: ("晴", "☀️"), 1: ("晴间多云", "🌤️"), 2: ("多云", "⛅"), 3: ("阴", "☁️"),
    45: ("雾", "🌫️"), 48: ("雾凇", "🌫️"),
    51: ("毛毛雨", "🌦️"), 53: ("毛毛雨", "🌦️"), 55: ("毛毛雨", "🌦️"), 56: ("冻毛毛雨", "🌧️"), 57: ("冻毛毛雨", "🌧️"),
    61: ("小雨", "🌧️"), 63: ("中雨", "🌧️"), 65: ("大雨", "🌧️"), 66: ("冻雨", "🌧️"), 67: ("冻雨", "🌧️"),
    71: ("小雪", "🌨️"), 73: ("中雪", "🌨️"), 75: ("大雪", "❄️"), 77: ("雪粒", "🌨️"),
    80: ("阵雨", "🌦️"), 81: ("阵雨", "🌦️"), 82: ("强阵雨", "⛈️"), 85: ("阵雪", "🌨️"), 86: ("强阵雪", "❄️"),
    95: ("雷阵雨", "⛈️"), 96: ("雷阵雨伴冰雹", "⛈️"), 99: ("雷阵雨伴冰雹", "⛈️"),
}
WEATHER_RAINY = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}
WEATHER_SNOWY = {71, 73, 75, 77, 85, 86}


def weather_desc(code: int) -> Tuple[str, str]:
    return WEATHER_CODES.get(int(code), ("天气", "🌈"))


def _weather_get(url: str, params: Dict[str, object], timeout: float = 10.0) -> dict:
    full = url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(full, headers={"User-Agent": "KotonePet/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"天气服务出错了（{e.code}），过一会儿再试试") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RuntimeError("连不上天气服务，检查一下网络") from None
    except ValueError:
        raise RuntimeError("天气服务返回的内容看不懂…") from None


def weather_geocode(city: str) -> Dict[str, object]:
    data = _weather_get(WEATHER_GEO_URL, {"name": city, "count": 1, "language": "zh", "format": "json"})
    res = (data or {}).get("results") or []
    if not res:
        raise RuntimeError(f"没找到「{city}」这个地方，换个写法试试（比如：上海、杭州、Tokyo）")
    r = res[0]
    name = str(r.get("name") or city)
    admin = str(r.get("admin1") or "")
    return {"name": name, "full": name if not admin or admin == name else f"{admin} · {name}",
            "lat": float(r["latitude"]), "lon": float(r["longitude"]), "tz": str(r.get("timezone") or "auto")}


def weather_fetch(lat: float, lon: float) -> Dict[str, object]:
    data = _weather_get(WEATHER_API_URL, {
        "latitude": round(lat, 3), "longitude": round(lon, 3),
        "current": "temperature_2m,apparent_temperature,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "auto", "forecast_days": 2,
    })
    cur = data.get("current") or {}
    daily = data.get("daily") or {}
    days = []
    for i in range(min(2, len(daily.get("time") or []))):
        def pick(k: str, default=None):
            v = (daily.get(k) or [default] * 2)
            return v[i] if i < len(v) else default
        days.append({"date": daily["time"][i], "code": int(pick("weather_code", 0) or 0),
                     "max": float(pick("temperature_2m_max", 0) or 0), "min": float(pick("temperature_2m_min", 0) or 0),
                     "rain": int(pick("precipitation_probability_max", 0) or 0)})
    if not days or "temperature_2m" not in cur:
        raise RuntimeError("天气服务返回的内容不完整，过一会儿再试试")
    return {"temp": float(cur["temperature_2m"]), "feels": float(cur.get("apparent_temperature", cur["temperature_2m"])),
            "code": int(cur.get("weather_code", days[0]["code"])), "days": days}


def weather_advice(day: Dict[str, object]) -> str:
    """一句贴心提醒：下雨带伞、冷了加衣、热了防晒。"""
    code, rain = int(day["code"]), int(day.get("rain", 0))
    tmin, tmax = float(day["min"]), float(day["max"])
    if code in WEATHER_RAINY or rain >= 50:
        return "可能会下雨，出门记得带伞☔"
    if code in WEATHER_SNOWY:
        return "要下雪啦，路上小心别滑倒❄️"
    if tmin <= 0:
        return "冷到零度以下了，围巾手套都带上🧣"
    if tmin <= 8:
        return "有点冷，多穿一件哦🧥"
    if tmax >= 33:
        return "好热！记得防晒、多喝水🥤"
    if tmax - tmin >= 12:
        return "早晚温差大，带件外套吧"
    return "天气不错，心情也要好好的♪"


def weather_line(city: str, data: Dict[str, object], which: int = 0) -> str:
    day = (data.get("days") or [{}])[which]
    desc, icon = weather_desc(int(day.get("code", 0)))
    label = "今天" if which == 0 else "明天"
    return f"{label}{city}{desc}{icon}  {round(day['min'])}~{round(day['max'])}°C"


class WeatherBridge(QObject):
    """后台线程查天气，查完用信号把结果送回主线程。"""
    done = pyqtSignal(dict, str)

    def query(self, city: str, loc: Optional[Dict[str, object]]) -> None:
        def run() -> None:
            try:
                where = loc if loc else weather_geocode(city)
                data = weather_fetch(float(where["lat"]), float(where["lon"]))
                self.done.emit({"loc": where, "data": data}, "")
            except Exception as exc:
                self.done.emit({}, str(exc) or "查天气失败了")
        threading.Thread(target=run, name="weather", daemon=True).start()


_AI_TODO_RE = re.compile(r"[\[【]\s*待办\s*[|｜]\s*([^|｜\]】\n]*?)\s*(?:[|｜]\s*([^\]】\n]*?)\s*)?[\]】]")


def extract_ai_todo(text: str) -> Tuple[Optional[Tuple[str, str]], str]:
    """从回复里取出 [待办|要做的事|时间] 标记，返回 ((事情, 时间文字) 或 None, 去掉标记的文本)。"""
    found = None
    for mt in _AI_TODO_RE.finditer(text):
        title = mt.group(1).strip().strip("“”\"'「」")[:40]
        if title and found is None:
            found = (title, (mt.group(2) or "").strip())
    clean = _AI_TODO_RE.sub("", text)
    clean = re.sub(r"\n{2,}", "\n", clean).strip()
    return found, clean


_AI_MEM_RE = re.compile(r"[\[【]\s*(记住|忘记|忘掉)\s*[|｜]\s*([^\]】\n]*?)\s*[\]】]")
AI_MEMORY_MAX = 40
AI_MEMORY_LEN = 60


def extract_ai_memory(text: str) -> Tuple[List[str], List[str], str]:
    """从回复里取出 [记住|事实] / [忘记|关键词]，返回 (要记住的, 要忘记的, 去掉标记的文本)。"""
    remember: List[str] = []
    forget: List[str] = []
    for mt in _AI_MEM_RE.finditer(text):
        body = mt.group(2).strip().strip("“”\"'「」")
        if not body:
            continue
        if mt.group(1) == "记住":
            if len(remember) < 3:
                remember.append(body[:AI_MEMORY_LEN])
        elif len(forget) < 3:
            forget.append(body[:20])
    clean = _AI_MEM_RE.sub("", text)
    clean = re.sub(r"\n{2,}", "\n", clean).strip()
    return remember, forget, clean


def _mem_norm(s: str) -> str:
    return re.sub(r"[\s，。,.!！?？~～、]", "", s)


def default_todo_time(now: datetime.datetime) -> datetime.datetime:
    """没说时间时先定在一小时后（凑到整点或半点）。"""
    t = (now + datetime.timedelta(hours=1)).replace(second=0, microsecond=0)
    add = (30 - t.minute % 30) % 30
    return t + datetime.timedelta(minutes=add)


def parse_todo_when(s: str, now: datetime.datetime) -> Tuple[datetime.datetime, bool]:
    """把 AI 给的时间（YYYY-MM-DD HH:MM / YYYY-MM-DD / HH:MM）换成提醒时间；返回 (时间, 是否是对方说的时间)。"""
    s = (s or "").strip().replace("：", ":").replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M"):
        try:
            dt = datetime.datetime.strptime(s, fmt)
            return (dt, True) if dt > now else (default_todo_time(now), False)
        except ValueError:
            pass
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            d = datetime.datetime.strptime(s, fmt).date()
            if d > now.date():
                return datetime.datetime.combine(d, datetime.time(9, 0)), False
            return default_todo_time(now), False
        except ValueError:
            pass
    try:
        t = datetime.datetime.strptime(s, "%H:%M").time()
        dt = datetime.datetime.combine(now.date(), t)
        return (dt, True) if dt > now else (default_todo_time(now), False)
    except ValueError:
        return default_todo_time(now), False


def split_ai_mood(text: str) -> Tuple[Optional[str], str]:
    """去掉回复里的 [开心] 之类心情标签，返回 (第一个标签, 干净文本)。"""
    m = _AI_MOOD_RE.search(text)
    mood = m.group(1) if m else None
    clean = _AI_MOOD_RE.sub("", text).strip()
    return mood, clean or text.strip()


def _char_units(ch: str) -> int:
    o = ord(ch)
    if ch in "️‍" or 0x1F3FB <= o <= 0x1F3FF:
        return 0                       # emoji 的变体符号 / 肤色，不占宽度
    return 1 if o < 0x2E80 else 2


def _units(s) -> int:
    return sum(_char_units(c) for a in s for c in a)


_SENT_END = "。！？!?~…♪♡"
_SOFT_BREAK = "，、；：,;:）)」』"
_NO_LINE_START = "，。！？、；：,.!?;:）)」』~…♪♡️‍"
_PARTICLES = "的了呢吧啊呀哦着过"


def _wrap_para(para: str, width: int) -> List[str]:
    """一段话按宽度折行：尽量在标点后断开，一句话说完、这行又够长就换行；英文单词不拆开。"""
    atoms = re.findall(r"[A-Za-z0-9_'\-.%]+|\s+|.", para)
    lines: List[List[str]] = []
    cur: List[str] = []

    def last_break(seq: List[str]) -> Optional[int]:
        for i in range(len(seq), 0, -1):
            a = seq[i - 1]
            if a.isspace() or a[-1] in _SENT_END or a[-1] in _SOFT_BREAK:
                return i
        return None

    for idx, a in enumerate(atoms):
        if a.isspace() and not cur:
            continue
        u = _units(a)
        if _units(cur) + u > width and cur:
            if a[0] in _NO_LINE_START:            # 标点挂在行尾，别放到下一行开头
                cur.append(a)
                lines.append(cur)
                cur = []
                continue
            punct = last_break(cur)
            if punct is not None and _units(cur[:punct]) < width * 0.3:
                punct = None          # （正好在行尾的标点最好：整行直接换）
            # 标点太靠前（这行会很短）时，在“的 / 了 / 呢…”这种助词后面断更好
            particle = next((i for i in range(len(cur) - 1, 0, -1)
                             if cur[i - 1] in _PARTICLES and _units(cur[:i]) >= width * 0.5), None)
            if punct is not None and _units(cur[:punct]) >= width * 0.5:
                bp = punct
            else:
                bp = particle if particle is not None else punct
            if bp is not None and bp < len(cur):
                lines.append(cur[:bp])
                cur = cur[bp:]
                while cur and cur[0].isspace():
                    cur.pop(0)
            else:
                lines.append(cur)
                cur = []
            if a.isspace() and not cur:
                continue
        cur.append(a)
        nxt = atoms[idx + 1] if idx + 1 < len(atoms) else ""
        # 一句话说完了、这行也有一半长了 → 换行（后面紧跟的标点 / emoji 一起留在这行）
        if a[-1] in _SENT_END and _units(cur) >= width * 0.5 and nxt and nxt[0] not in _NO_LINE_START \
                and _char_units(nxt[0]) > 0 and not (len(nxt) == 1 and ord(nxt) >= 0x1F000):
            lines.append(cur)
            cur = []
    if cur:
        lines.append(cur)
    return ["".join(ln).strip() for ln in lines if "".join(ln).strip()]


def _balanced_wrap(para: str, width: int) -> List[str]:
    """先按最大宽度折，再在不增加行数的前提下尽量缩窄，让几行长度差不多（不会剩一两个字孤零零一行）。"""
    def good_ends(lines: List[str]) -> int:
        """有几行是在标点 / 空格处断开的（不是硬生生从词中间切断）。"""
        n, pos = 0, 0
        for ln in lines[:-1]:
            pos = para.find(ln, pos) + len(ln)
            nxt = para[pos:pos + 1]
            if ln[-1] in _SENT_END or ln[-1] in _SOFT_BREAK or nxt.isspace() or nxt == "":
                n += 1
        return n

    first = _wrap_para(para, width)
    if len(first) < 2:
        return first
    best, need = first, good_ends(first)
    for w in range(width - 1, max(8, width // 2) - 1, -1):
        trial = _wrap_para(para, w)
        if len(trial) != len(first):
            break
        if good_ends(trial) >= need:
            best = trial
    return best


def wrap_bubble_text(text: str, max_units: int = 26, max_lines: int = 3,
                     max_chunks: Optional[int] = None, more_hint: str = "") -> List[str]:
    """把一段话切成头顶气泡能放下的几段（每段最多 3 行，每行约 13 个汉字），段落之间平均分配行数。
    max_chunks：最多说几段，多出来的用“…”收尾，再补一句 more_hint。"""
    lines: List[str] = []
    for para in text.replace("\r", "").split("\n"):
        para = para.strip()
        if para:
            lines += _balanced_wrap(para, max_units)
    if not lines:
        return [text[:13] or "…"]
    n_chunks = math.ceil(len(lines) / max_lines)
    truncated = False
    if max_chunks is not None and n_chunks > max_chunks:
        lines = lines[:max_chunks * max_lines]
        last = lines[-1].rstrip("，、；：,;: ")
        lines[-1] = (last if last[-1:] in _SENT_END else last + "…")
        n_chunks, truncated = max_chunks, True
    # 平均分：比如 4 行分成 2+2，而不是 3+1
    chunks, i = [], 0
    for c in range(n_chunks):
        size = math.ceil((len(lines) - i) / (n_chunks - c))
        chunks.append("\n".join(lines[i:i + size]))
        i += size
    if truncated and more_hint:
        chunks.append(more_hint)
    return chunks


class AIBridge(QObject):
    """后台线程跑网络请求，结果通过信号回到界面线程。"""
    done = pyqtSignal(int, str, str)           # (请求编号, 回复, 错误)
    models_done = pyqtSignal(int, list, str)   # (请求编号, 模型列表, 错误)

    def __init__(self) -> None:
        super().__init__()
        self._seq = 0

    def chat(self, cfg: dict, system: str, messages: List[dict]) -> int:
        self._seq += 1
        rid = self._seq
        cfg, messages = dict(cfg), [dict(m) for m in messages]

        def run() -> None:
            try:
                text, err = ai_chat_request(cfg, system, messages), ""
            except AIError as e:
                text, err = "", str(e)
            except Exception as e:
                log.error("AI 请求出错:\n%s", traceback.format_exc())
                text, err = "", f"出错了：{e}"
            try:
                self.done.emit(rid, text, err)
            except RuntimeError:
                pass     # 程序已经退出

        threading.Thread(target=run, name="kotone-ai", daemon=True).start()
        return rid

    def list_models(self, cfg: dict) -> int:
        self._seq += 1
        rid = self._seq
        cfg = dict(cfg)

        def run() -> None:
            try:
                ids, err = ai_list_models(cfg), ""
            except AIError as e:
                ids, err = [], str(e)
            except Exception as e:
                ids, err = [], f"出错了：{e}"
            try:
                self.models_done.emit(rid, ids, err)
            except RuntimeError:
                pass

        threading.Thread(target=run, name="kotone-ai-models", daemon=True).start()
        return rid


AI_CHAT_QSS = """
QLabel#MsgMe {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #FF8A96, stop:1 #E34857);
    color: #FFFFFF; border-radius: 12px; padding: 7px 10px; font-size: 13px;
}
QLabel#MsgHer {
    background: #FFFFFF; color: #5C282C; border: 1px solid rgba(226, 91, 103, 90);
    border-radius: 12px; padding: 7px 10px; font-size: 13px;
}
QLabel#MsgSys { color: #B5838A; font-size: 11px; padding: 2px 6px; }
QLabel#MsgErr {
    background: #FFF3E6; color: #A0522D; border: 1px dashed rgba(200, 120, 60, 140);
    border-radius: 10px; padding: 6px 9px; font-size: 12px;
}
QLabel#ThinkLbl { color: #C62839; font-size: 12px; }
QPushButton#MiniBtn {
    border: none; border-radius: 9px; padding: 3px 9px; background: rgba(226, 91, 103, 30);
    color: #B73240; font-family: "Microsoft YaHei UI", "Noto Sans CJK SC"; font-size: 11px; font-weight: 700;
}
QPushButton#MiniBtn:hover { background: rgba(226, 91, 103, 70); }
QLineEdit#ChatInput { min-height: 26px; font-size: 13px; }
"""


class AIChatWindow(_DraggableCard):
    """💬 和 Kotone 聊天：上面是聊天记录，下面输入；她的回复也会冒在头顶气泡里。"""

    def __init__(self, avatar_pm: QPixmap, pet: "KotonePet") -> None:
        super().__init__()
        self.pet = pet
        self.setWindowTitle("和 Kotone 聊天")
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS + SHOP_QSS + AI_CHAT_QSS))
        _card_header(lay, avatar_pm, "💬 和 Kotone 聊天", self.close)

        top = QHBoxLayout()
        self.model_lbl = QLabel("")
        self.model_lbl.setObjectName("HintLbl")
        top.addWidget(self.model_lbl, 1)
        clear_btn = QPushButton("🧹 清空聊天")
        clear_btn.setObjectName("MiniBtn")
        clear_btn.setToolTip("清掉聊天记录（她记住的重要的事在「🧠 记忆」里，不会被清掉）")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._clear)
        top.addWidget(clear_btn)
        mem_btn = QPushButton("🧠 记忆")
        mem_btn.setObjectName("MiniBtn")
        mem_btn.setToolTip("看看她记住了你哪些事，可以删改")
        mem_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        mem_btn.clicked.connect(lambda _c=False: self.pet.open_memory_window())
        top.addWidget(mem_btn)
        set_btn = QPushButton("⚙️ AI 设置")
        set_btn.setObjectName("MiniBtn")
        set_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        set_btn.clicked.connect(lambda _c=False: self.pet.open_ai_settings())
        top.addWidget(set_btn)
        lay.addLayout(top)

        self.list_host = QWidget()
        self.list_host.setObjectName("ListHost")
        self.list_host.setStyleSheet("QWidget#ListHost { background: transparent; }")
        self.list_lay = QVBoxLayout(self.list_host)
        self.list_lay.setContentsMargins(0, 0, 4, 0)
        self.list_lay.setSpacing(6)
        self.list_lay.addStretch()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.list_host)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.viewport().setAutoFillBackground(False)
        self.scroll.viewport().setObjectName("ListViewport")
        self.scroll.viewport().setStyleSheet("QWidget#ListViewport { background: transparent; }")
        self.scroll.verticalScrollBar().rangeChanged.connect(
            lambda _a, b: self.scroll.verticalScrollBar().setValue(b))
        lay.addWidget(self.scroll, 1)

        self.think_lbl = QLabel("Kotone 正在想…💭")
        self.think_lbl.setObjectName("ThinkLbl")
        self.think_lbl.hide()
        lay.addWidget(self.think_lbl)

        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setObjectName("ChatInput")
        self.input.setMaxLength(500)
        self.input.setPlaceholderText("想跟她说点什么？按回车发送")
        self.input.returnPressed.connect(self._send)
        row.addWidget(self.input, 1)
        self.send_btn = QPushButton("发送")
        self.send_btn.setObjectName("PrimaryBtn")
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.clicked.connect(self._send)
        row.addWidget(self.send_btn)
        lay.addLayout(row)
        self.setFixedSize(370, 500)
        self.reload()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def _add_label(self, text: str, kind: str) -> QWidget:
        lbl = QLabel(text)
        lbl.setObjectName({"me": "MsgMe", "her": "MsgHer", "err": "MsgErr"}.get(kind, "MsgSys"))
        lbl.setWordWrap(True)
        lbl.setTextFormat(Qt.TextFormat.PlainText)
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lbl.setMaximumWidth(260 if kind in ("me", "her") else 320)
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 0, 0)
        if kind == "me":
            h.addStretch()
            h.addWidget(lbl)
        elif kind == "her":
            h.addWidget(lbl)
            h.addStretch()
        else:
            h.addStretch()
            h.addWidget(lbl)
            h.addStretch()
        wrap = QWidget()
        wrap.setObjectName("MsgWrap")
        wrap.setStyleSheet("QWidget#MsgWrap { background: transparent; }")
        wrap.setLayout(h)
        self.list_lay.insertWidget(self.list_lay.count() - 1, wrap)
        return wrap

    def add_message(self, role: str, text: str) -> None:
        if self._hint is not None:      # 有聊天内容了，把“打个招呼吧”收起来
            self._hint.deleteLater()
            self._hint = None
        self._add_label(text, "me" if role == "user" else "her")

    def add_note(self, text: str, error: bool = False) -> QWidget:
        return self._add_label(text, "err" if error else "sys")

    def reload(self) -> None:
        while self.list_lay.count() > 1:
            it = self.list_lay.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        self._hint = None
        cfg = self.pet.ai_config()
        prov = AI_PROVIDER_BY_ID.get(self.pet.ai_provider)
        if cfg is None:
            self.model_lbl.setText("还没有设置 AI")
            self.add_note("先点右上角「⚙️ AI 设置」\n选一家公司、填上 API key，她就能自己回复你啦♡")
        else:
            short = prov.name.split("（")[0] if prov else ""
            full = f"{short} · {cfg['model']}"
            fm = self.model_lbl.fontMetrics()
            self.model_lbl.setText(fm.elidedText(full, Qt.TextElideMode.ElideRight, 100))
            self.model_lbl.setToolTip(f"{prov.name if prov else ''} · {cfg['model']}")
            shown = [m for m in self.pet.ai_history if not m.get("hidden")]
            if not shown:
                self._hint = self.add_note("跟她打个招呼吧~")
            for m in shown[-40:]:
                self.add_message(m["role"], m["content"])
        self.set_busy(self.pet.ai_busy())

    def set_busy(self, busy: bool) -> None:
        self.think_lbl.setVisible(busy)
        self.send_btn.setEnabled(not busy)

    def _send(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        ok, err = self.pet.ai_send(text)
        if ok:
            self.input.clear()
        else:
            self.add_note(err, error=True)

    def _clear(self) -> None:
        self.pet.ai_clear_history()
        self.reload()
        self.add_note("聊天记录清空啦（她记住的重要的事还在「🧠 记忆」里）")

    def open_at(self, x: int, y: int) -> None:
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()


class AIMemoryWindow(_DraggableCard):
    """🧠 她记得的事：聊天时自动记下的 + 手动添加的，可以一条条删，也可以全部忘掉。"""

    def __init__(self, avatar_pm: QPixmap, pet: "KotonePet") -> None:
        super().__init__()
        self.pet = pet
        self.setWindowTitle("Kotone 的记忆")
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS + SHOP_QSS + AI_CHAT_QSS))
        _card_header(lay, avatar_pm, "🧠 她记得的事", self.close)
        hint = QLabel("聊天时你提到的重要的事（喜好、生日、要考试…），她会自己记下来，"
                      "以后聊天会用上。记忆只存在你自己的电脑里。")
        hint.setObjectName("HintLbl")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.on_chk = QCheckBox("让她记住聊天里提到的重要的事")
        self.on_chk.setChecked(pet.ai_memory_on)
        self.on_chk.toggled.connect(lambda v: self.pet.set_ai_memory_on(v))
        lay.addWidget(self.on_chk)

        self.list_host = QWidget()
        self.list_host.setObjectName("ListHost")
        self.list_host.setStyleSheet("QWidget#ListHost { background: transparent; }")
        self.list_lay = QVBoxLayout(self.list_host)
        self.list_lay.setContentsMargins(0, 0, 4, 0)
        self.list_lay.setSpacing(5)
        self.list_lay.addStretch()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.list_host)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.viewport().setAutoFillBackground(False)
        self.scroll.viewport().setObjectName("ListViewport")
        self.scroll.viewport().setStyleSheet("QWidget#ListViewport { background: transparent; }")
        self.scroll.setMinimumHeight(220)
        lay.addWidget(self.scroll, 1)

        add_row = QHBoxLayout()
        self.add_edit = QLineEdit()
        self.add_edit.setMaxLength(AI_MEMORY_LEN)
        self.add_edit.setPlaceholderText("手动告诉她一件事，比如：我喜欢喝抹茶")
        self.add_edit.returnPressed.connect(self._add)
        add_row.addWidget(self.add_edit, 1)
        add_btn = QPushButton("记住")
        add_btn.setObjectName("PrimaryBtn")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self._add)
        add_row.addWidget(add_btn)
        lay.addLayout(add_row)

        bottom = QHBoxLayout()
        self.count_lbl = QLabel("")
        self.count_lbl.setObjectName("HintLbl")
        bottom.addWidget(self.count_lbl, 1)
        self.wipe_btn = QPushButton("全部忘掉")
        self.wipe_btn.setObjectName("SecondaryBtn")
        self.wipe_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.wipe_btn.clicked.connect(self._wipe)
        bottom.addWidget(self.wipe_btn)
        lay.addLayout(bottom)
        self._wipe_armed = False
        self.setFixedWidth(340)
        self.reload()

    def reload(self) -> None:
        while self.list_lay.count() > 1:
            it = self.list_lay.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        items = list(enumerate(self.pet.ai_memory))
        if not items:
            empty = QLabel("还没有记住什么~\n和她聊聊你的事吧♪")
            empty.setObjectName("FieldLbl")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.list_lay.insertWidget(0, empty)
        for pos, (idx, it) in enumerate(reversed(items)):
            row, h = _shop_row("🧠", it["text"], f"{it.get('day', '')} 记下")
            for lbl in row.findChildren(QLabel):
                if lbl.objectName() == "ShopName":
                    lbl.setWordWrap(True)
                    lbl.setMinimumWidth(10)
                    lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            x = QPushButton("✕")
            x.setObjectName("MiniBtn")
            x.setToolTip("忘掉这件事")
            x.setFixedWidth(30)
            x.setCursor(Qt.CursorShape.PointingHandCursor)
            x.clicked.connect(lambda _c=False, i=idx: self.pet.ai_forget_index(i))
            h.addWidget(x)
            self.list_lay.insertWidget(pos, row)
        self.count_lbl.setText(f"记住了 {len(items)} / {AI_MEMORY_MAX} 件事")
        self.wipe_btn.setEnabled(bool(items))
        self._wipe_armed = False
        self.wipe_btn.setText("全部忘掉")

    def _add(self) -> None:
        text = self.add_edit.text().strip()
        if not text:
            return
        if self.pet.ai_remember(text):
            self.add_edit.clear()
        self.reload()

    def _wipe(self) -> None:
        if not self._wipe_armed:
            self._wipe_armed = True
            self.wipe_btn.setText("再点一次确认")
            return
        self.pet.ai_forget_all()

    def open_at(self, x: int, y: int) -> None:
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()


WEATHER_QSS = """
QLabel#WeatherBig { font-size: 30px; font-weight: 800; color: #C62839; background: transparent; }
QLabel#WeatherDesc { font-size: 13px; font-weight: 700; color: #5C282C; background: transparent; }
"""


class WeatherWindow(_DraggableCard):
    """🌤️ 天气：填城市 → 现在的温度、今天和明天的天气、贴心提醒。"""

    def __init__(self, avatar_pm: QPixmap, pet: "KotonePet") -> None:
        super().__init__()
        self.pet = pet
        self.setWindowTitle("Kotone 天气")
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS + SHOP_QSS + WEATHER_QSS))
        _card_header(lay, avatar_pm, "🌤️ 天气", self.close)
        row = QHBoxLayout()
        self.city_edit = QLineEdit()
        self.city_edit.setMaxLength(30)
        self.city_edit.setPlaceholderText("输入城市，比如：上海 / 杭州 / Tokyo")
        self.city_edit.returnPressed.connect(self._query)
        row.addWidget(self.city_edit, 1)
        self.query_btn = QPushButton("查询")
        self.query_btn.setObjectName("PrimaryBtn")
        self.query_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.query_btn.clicked.connect(self._query)
        row.addWidget(self.query_btn)
        lay.addLayout(row)
        self.status = QLabel("")
        self.status.setObjectName("HintLbl")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        now_row = QHBoxLayout()
        self.big = QLabel("")
        self.big.setObjectName("WeatherBig")
        now_row.addWidget(self.big)
        self.desc = QLabel("")
        self.desc.setObjectName("WeatherDesc")
        self.desc.setWordWrap(True)
        now_row.addWidget(self.desc, 1)
        lay.addLayout(now_row)
        self.days_host = QVBoxLayout()
        self.days_host.setSpacing(5)
        lay.addLayout(self.days_host)
        self.morning_chk = QCheckBox("每天早上告诉我今天的天气")
        self.morning_chk.toggled.connect(self._toggle_morning)
        lay.addWidget(self.morning_chk)
        note = QLabel("天气来自 Open-Meteo（免费，不用注册）；只会把城市名发过去查天气。"
                      "AI 聊天时她也会知道今天的天气。")
        note.setObjectName("HintLbl")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.setFixedWidth(340)
        self.layout().setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

    def _toggle_morning(self, v: bool) -> None:
        if self.pet.weather_morning != bool(v):
            self.pet.weather_morning = bool(v)
            self.pet.save_soon()

    def _query(self) -> None:
        city = self.city_edit.text().strip()
        if not city:
            self.status.setText("先填一个城市名哦")
            return
        self.pet.weather_query(city, announce=True)

    def reload(self) -> None:
        pet = self.pet
        if not self.city_edit.hasFocus():
            self.city_edit.setText(pet.weather_city)
        self.morning_chk.blockSignals(True)
        self.morning_chk.setChecked(pet.weather_morning)
        self.morning_chk.blockSignals(False)
        self.query_btn.setEnabled(not pet._weather_busy)
        while self.days_host.count():
            it = self.days_host.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        err = getattr(pet, "_weather_err", "")
        if pet._weather_busy:
            self.status.setText("正在查天气…☁️")
        elif err:
            self.status.setText("✖ " + err)
        elif not pet.weather_city:
            self.status.setText("填上你在的城市，她就能每天告诉你天气、提醒你带伞~")
        elif pet.weather_data:
            mins = int((time.time() - pet.weather_ts) // 60)
            self.status.setText(f"📍 {pet.weather_loc.get('full', pet.weather_city)} · "
                                f"{'刚刚' if mins < 1 else f'{mins} 分钟前'}更新")
        else:
            self.status.setText("")
        if pet.weather_data and pet.weather_data.get("days"):
            d = pet.weather_data
            desc, icon = weather_desc(int(d["code"]))
            self.big.setText(f"{icon} {round(float(d['temp']))}°C")
            self.desc.setText(f"现在{desc}\n体感 {round(float(d['feels']))}°C")
            for i, day in enumerate(d["days"][:2]):
                dsc, ic = weather_desc(int(day["code"]))
                row, h = _shop_row(ic, f"{'今天' if i == 0 else '明天'} {dsc}",
                                   f"{round(day['min'])} ~ {round(day['max'])}°C · 降水概率 {int(day.get('rain', 0))}%\n"
                                   f"{weather_advice(day)}")
                self.days_host.addWidget(row)
            self.big.show()
            self.desc.show()
        else:
            self.big.hide()
            self.desc.hide()
        self._fit()
        QTimer.singleShot(0, self._fit)      # 旧的行删掉之后再量一次

    def _fit(self) -> None:
        for lay in (self.findChild(QFrame).layout() if self.findChild(QFrame) else None, self.layout()):
            if lay is not None:
                lay.invalidate()
                lay.activate()
        self.resize(self.width(), max(self.sizeHint().height(), self.minimumSizeHint().height()))

    def open_at(self, x: int, y: int) -> None:
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()


class AISettingsWindow(_DraggableCard):
    """🤖 AI 设置：选公司、填 key、选模型、主动搭话频率、人设补充。"""

    def __init__(self, avatar_pm: QPixmap, pet: "KotonePet") -> None:
        super().__init__()
        self.pet = pet
        self.setWindowTitle("Kotone AI 设置")
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS + SHOP_QSS + AI_CHAT_QSS))
        _card_header(lay, avatar_pm, "🤖 AI 聊天设置", self.close)

        # 每家公司各自记一份（切换下拉框时不会丢掉刚填的内容）
        self._keys: Dict[str, str] = {}          # 这次新填的 key（明文，只在窗口里）
        self._clear_keys: set = set()
        self._models: Dict[str, str] = dict(pet.ai_models)
        self._urls: Dict[str, str] = dict(pet.ai_urls)
        self._cur = ""
        self._test_rid = 0
        self._models_rid = 0

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)
        lay.addLayout(grid)
        row = 0

        def field(label: str, widget) -> None:
            nonlocal row
            lbl = QLabel(label)
            lbl.setObjectName("FieldLbl")
            grid.addWidget(lbl, row, 0)
            grid.addWidget(widget, row, 1)
            row += 1

        self.prov_combo = QComboBox()
        for p in AI_PROVIDERS:
            self.prov_combo.addItem(p.name, p.id)
        self.prov_combo.setMaxVisibleItems(12)
        field("用哪家", self.prov_combo)

        self.note_lbl = QLabel("")
        self.note_lbl.setObjectName("HintLbl")
        self.note_lbl.setWordWrap(True)
        self.note_lbl.setOpenExternalLinks(True)
        self.note_lbl.setTextFormat(Qt.TextFormat.RichText)
        grid.addWidget(self.note_lbl, row, 0, 1, 2)
        row += 1

        key_row = QWidget()
        kr = QHBoxLayout(key_row)
        kr.setContentsMargins(0, 0, 0, 0)
        kr.setSpacing(4)
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        kr.addWidget(self.key_edit, 1)
        self.eye_btn = QPushButton("👁")
        self.eye_btn.setObjectName("MiniBtn")
        self.eye_btn.setCheckable(True)
        self.eye_btn.toggled.connect(lambda on: self.key_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        kr.addWidget(self.eye_btn)
        self.forget_btn = QPushButton("删除")
        self.forget_btn.setObjectName("MiniBtn")
        self.forget_btn.setToolTip("删除这家公司已保存的 key")
        self.forget_btn.clicked.connect(self._forget_key)
        kr.addWidget(self.forget_btn)
        field("API key", key_row)

        self.url_edit = QLineEdit()
        field("接口地址", self.url_edit)

        model_row = QWidget()
        mr = QHBoxLayout(model_row)
        mr.setContentsMargins(0, 0, 0, 0)
        mr.setSpacing(4)
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setMaxVisibleItems(14)
        mr.addWidget(self.model_combo, 1)
        self.fetch_btn = QPushButton("获取列表")
        self.fetch_btn.setObjectName("MiniBtn")
        self.fetch_btn.setToolTip("用这个 key 问问有哪些模型能用")
        self.fetch_btn.clicked.connect(self._fetch_models)
        mr.addWidget(self.fetch_btn)
        field("模型", model_row)

        self.pro_combo = QComboBox()
        for text, val, _r in AI_PROACTIVE_LEVELS:
            self.pro_combo.addItem(text, val)
        self.pro_combo.setCurrentIndex(max(0, self.pro_combo.findData(pet.ai_proactive)))
        field("主动搭话", self.pro_combo)

        self.persona_edit = QLineEdit(pet.ai_persona)
        self.persona_edit.setMaxLength(200)
        self.persona_edit.setPlaceholderText("可以不填。比如：叫我前辈 / 说话带点傲娇 / 喜欢猫")
        field("人设补充", self.persona_edit)

        self.todo_check = QCheckBox("聊天时提到要做的事，问我要不要加进待办")
        self.todo_check.setChecked(pet.ai_todo_ask)
        if pet.ai_todo_ask and pet.ai_todo_snooze_day == datetime.date.today().isoformat():
            self.todo_check.setChecked(False)
            self.todo_check.setToolTip("今天勾了“不再询问”；在这里打勾保存就会重新开始问")
        self._todo_initial = self.todo_check.isChecked()
        grid.addWidget(self.todo_check, row, 0, 1, 2)
        row += 1

        hint = QLabel("🔐 key 加密保存在这台电脑上，只会发给你选的那家公司。\n"
                      "💰 费用由那家公司按用量收；只有你跟她聊天、或者她主动搭话时才会用到。\n"
                      "🌙 勿扰时段、番茄钟专注、闲聊关闭时，她不会主动搭话。")
        hint.setObjectName("HintLbl")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self.msg = QLabel("")
        self.msg.setObjectName("ShopMsg")
        self.msg.setWordWrap(True)
        self.msg.hide()
        lay.addWidget(self.msg)

        btns = QHBoxLayout()
        self.test_btn = QPushButton("测试一下")
        self.test_btn.setObjectName("SecondaryBtn")
        self.test_btn.clicked.connect(self._test)
        btns.addWidget(self.test_btn)
        btns.addStretch()
        cancel = QPushButton("取消")
        cancel.setObjectName("SecondaryBtn")
        cancel.clicked.connect(self.close)
        btns.addWidget(cancel)
        ok = QPushButton("保存")
        ok.setObjectName("PrimaryBtn")
        ok.setCursor(Qt.CursorShape.PointingHandCursor)
        ok.clicked.connect(self._save)
        btns.addWidget(ok)
        lay.addLayout(btns)
        self.setFixedWidth(420)

        pet.ai_bridge.done.connect(self._on_test_done)
        pet.ai_bridge.models_done.connect(self._on_models_done)
        self.prov_combo.currentIndexChanged.connect(self._on_provider_changed)
        self.prov_combo.setCurrentIndex(max(0, self.prov_combo.findData(pet.ai_provider)))
        self._on_provider_changed()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def set_msg(self, text: str) -> None:
        self.msg.setText(text)
        self.msg.setVisible(bool(text))

    def _stash(self) -> None:
        """把当前这家公司填的内容暂存起来。"""
        if not self._cur:
            return
        typed = self.key_edit.text().strip()
        if typed:
            self._keys[self._cur] = typed
            self._clear_keys.discard(self._cur)
        self._models[self._cur] = self.model_combo.currentText().strip()
        prov = AI_PROVIDER_BY_ID[self._cur]
        url = self.url_edit.text().strip()
        if url and url != prov.base_url:
            self._urls[self._cur] = url
        else:
            self._urls.pop(self._cur, None)

    def _saved_key(self, pid: str) -> str:
        if pid in self._clear_keys:
            return ""
        return self._keys.get(pid) or self.pet.ai_get_key(pid)

    def _on_provider_changed(self, *_a) -> None:
        self._stash()
        pid = self.prov_combo.currentData()
        self._cur = pid
        prov = AI_PROVIDER_BY_ID[pid]
        link = f'<a href="{prov.key_url}" style="color:#C62839;">去官网申请 key ↗</a>　' if prov.key_url else ""
        self.note_lbl.setText(f"{link}{prov.note}")
        self.key_edit.clear()
        self.key_edit.setText(self._keys.get(pid, ""))
        saved = "" if pid in self._clear_keys else self.pet.ai_get_key(pid)
        self.key_edit.setPlaceholderText(f"已保存 {mask_key(saved)}" if saved else "粘贴你的 API key")
        self.key_edit.setToolTip("已经保存过 key 了，不换的话留空就行" if saved else "")
        self.forget_btn.setVisible(bool(saved))
        self.url_edit.setText(self._urls.get(pid, prov.base_url))
        self.url_edit.setPlaceholderText("例如 https://api.xxx.com/v1" if not prov.base_url else prov.base_url)
        self.url_edit.setEnabled(prov.kind != "anthropic")
        self.model_combo.clear()
        for m in prov.models:
            self.model_combo.addItem(m)
        cur_model = self._models.get(pid) or (prov.models[0] if prov.models else "")
        self.model_combo.setEditText(cur_model)
        self.model_combo.lineEdit().setPlaceholderText("填模型名")
        self.set_msg("")

    def _forget_key(self) -> None:
        self._clear_keys.add(self._cur)
        self._keys.pop(self._cur, None)
        self.key_edit.clear()
        self.key_edit.setPlaceholderText("粘贴你的 API key")
        self.forget_btn.hide()
        self.set_msg("这家公司的 key 会在点「保存」后删除")

    def _form_cfg(self) -> Tuple[Optional[dict], str]:
        self._stash()
        pid = self._cur
        prov = AI_PROVIDER_BY_ID[pid]
        key = self._saved_key(pid)
        if not key and pid != "custom":
            return None, "先填上 API key 哦"
        model = self._models.get(pid, "")
        if not model:
            return None, "先填模型名哦（可以点「获取列表」）"
        url = self._urls.get(pid, prov.base_url)
        if prov.kind != "anthropic" and not url:
            return None, "先填接口地址哦"
        return {"provider": pid, "kind": prov.kind, "key": key, "model": model, "base_url": url}, ""

    def _test(self) -> None:
        cfg, err = self._form_cfg()
        if cfg is None:
            self.set_msg("✖ " + err)
            return
        self.set_msg("正在连接…")
        self.test_btn.setEnabled(False)
        self._test_rid = self.pet.ai_bridge.chat(
            cfg, self.pet.ai_system_prompt(persona=self.persona_edit.text().strip()),
            [{"role": "user", "content": "（这是连接测试）用一句很短的话跟我打个招呼吧"}])

    def _on_test_done(self, rid: int, text: str, err: str) -> None:
        if rid != self._test_rid:
            return
        self._test_rid = 0
        self.test_btn.setEnabled(True)
        if err:
            self.set_msg("✖ " + err)
        else:
            self.set_msg("✔ 连上啦！她说：" + split_ai_mood(text)[1][:120])

    def _fetch_models(self) -> None:
        self._stash()
        pid = self._cur
        prov = AI_PROVIDER_BY_ID[pid]
        cfg = {"provider": pid, "kind": prov.kind, "key": self._saved_key(pid),
               "base_url": self._urls.get(pid, prov.base_url)}
        if not cfg["key"] and pid != "custom":
            self.set_msg("✖ 先填上 API key 哦")
            return
        self.set_msg("正在获取模型列表…")
        self.fetch_btn.setEnabled(False)
        self._models_rid = self.pet.ai_bridge.list_models(cfg)

    def _on_models_done(self, rid: int, ids: list, err: str) -> None:
        if rid != self._models_rid:
            return
        self._models_rid = 0
        self.fetch_btn.setEnabled(True)
        if err:
            self.set_msg("✖ " + err)
            return
        cur = self.model_combo.currentText()
        self.model_combo.clear()
        for m in ids:
            self.model_combo.addItem(m)
        self.model_combo.setEditText(cur)
        self.set_msg(f"✔ 找到 {len(ids)} 个模型，点下拉框选一个吧" if ids else "没有返回模型列表，直接手动填吧")

    def _save(self) -> None:
        self._stash()
        pid = self._cur
        prov = AI_PROVIDER_BY_ID[pid]
        if not self._saved_key(pid) and pid != "custom":
            self.set_msg("✖ 先填上 API key 哦（不想用 AI 就点取消）")
            return
        if not self._models.get(pid):
            self.set_msg("✖ 先填模型名哦（可以点「获取列表」）")
            return
        if prov.kind != "anthropic" and not self._urls.get(pid, prov.base_url):
            self.set_msg("✖ 先填接口地址哦")
            return
        self.pet.apply_ai_settings(
            provider=pid, new_keys=self._keys, clear_keys=set(self._clear_keys),
            models={k: v for k, v in self._models.items() if v}, urls=self._urls,
            proactive=self.pro_combo.currentData(), persona=self.persona_edit.text().strip(),
            todo_ask=self.todo_check.isChecked() if self.todo_check.isChecked() != self._todo_initial else None)
        self._keys.clear()
        self.close()

    def open_at(self, x: int, y: int) -> None:
        self.adjustSize()
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()


class TodoSuggestCard(_DraggableCard):
    """📝 聊天里提到要做的事时弹出来：要不要加进待办？下面可以勾“今天不再询问 / 以后都不询问”。"""

    def __init__(self, avatar_pm: QPixmap, pet: "KotonePet") -> None:
        super().__init__()
        self.pet = pet
        self.setWindowTitle("加进待办？")
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS + SHOP_QSS))
        _card_header(lay, avatar_pm, "📝 要加进待办吗？", self._no)
        intro = QLabel("刚才聊到的事，要我帮你记下来、到时间提醒你吗？")
        intro.setObjectName("HintLbl")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.title_edit = QLineEdit()
        self.title_edit.setMaxLength(80)
        self.title_edit.returnPressed.connect(self._yes)
        lay.addWidget(self.title_edit)
        row = QHBoxLayout()
        t_lbl = QLabel("提醒时间")
        t_lbl.setObjectName("FieldLbl")
        row.addWidget(t_lbl)
        self.dt_edit = QDateTimeEdit()
        self.dt_edit.setCalendarPopup(True)
        self.dt_edit.setDisplayFormat("yyyy-MM-dd  HH:mm")
        row.addWidget(self.dt_edit, 1)
        lay.addLayout(row)
        self.time_hint = QLabel("")
        self.time_hint.setObjectName("HintLbl")
        self.time_hint.setWordWrap(True)
        lay.addWidget(self.time_hint)
        self.error_lbl = QLabel("")
        self.error_lbl.setObjectName("ErrorLbl")
        self.error_lbl.hide()
        lay.addWidget(self.error_lbl)
        btns = QHBoxLayout()
        btns.addStretch()
        no = QPushButton("不用了")
        no.setObjectName("SecondaryBtn")
        no.clicked.connect(self._no)
        btns.addWidget(no)
        yes = QPushButton("加入待办")
        yes.setObjectName("PrimaryBtn")
        yes.setCursor(Qt.CursorShape.PointingHandCursor)
        yes.clicked.connect(self._yes)
        btns.addWidget(yes)
        lay.addLayout(btns)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background: rgba(226, 91, 103, 60);")
        lay.addWidget(line)
        self.today_check = QCheckBox("今天不再询问")
        self.never_check = QCheckBox("以后都不询问（可以在「AI 设置」里重新打开）")
        self.today_check.toggled.connect(lambda on: on and self.never_check.setChecked(False))
        self.never_check.toggled.connect(lambda on: on and self.today_check.setChecked(False))
        lay.addWidget(self.today_check)
        lay.addWidget(self.never_check)
        self.setFixedWidth(340)

    def set_todo(self, title: str, due: datetime.datetime, said_time: bool) -> None:
        self.title_edit.setText(title)
        self.dt_edit.setDateTime(QDateTime(QDate(due.year, due.month, due.day), QTime(due.hour, due.minute)))
        self.time_hint.setText("" if said_time else "你没说具体几点，我先定了一个时间，可以改哦~")
        self.time_hint.setVisible(not said_time)
        self.error_lbl.setText("")
        self.error_lbl.hide()
        self.today_check.setChecked(False)
        self.never_check.setChecked(False)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._no()
        else:
            super().keyPressEvent(event)

    def _apply_checks(self) -> None:
        if self.never_check.isChecked():
            self.pet.ai_todo_snooze("forever")
        elif self.today_check.isChecked():
            self.pet.ai_todo_snooze("today")

    def _no(self) -> None:
        self._apply_checks()
        self.close()

    def _yes(self) -> None:
        title = self.title_edit.text().strip()
        if not title:
            self.error_lbl.setText("先写下要做什么哦~")
            self.error_lbl.show()
            return
        due = self.dt_edit.dateTime().toPyDateTime().replace(second=0, microsecond=0)
        if due <= datetime.datetime.now():
            self.error_lbl.setText("这个时间已经过去啦，换一个吧~")
            self.error_lbl.show()
            return
        self._apply_checks()
        self.close()
        self.pet.ai_todo_accept(title, due)

    def open_at(self, x: int, y: int) -> None:
        self.adjustSize()
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()


def build_help_html(hotkeys: List[str], hotkey_toggle: str, hotkey_todo: str, user_name: str) -> str:
    """说明内容。快捷键按当前设置显示；没启用时就不写快捷键。"""
    def sec(title: str, items: List[str]) -> str:
        lis = "".join(f"<li style='margin-bottom:3px'>{it}</li>" for it in items)
        return (f"<p style='margin:8px 0 3px 0; font-weight:700; color:#C62839'>{title}</p>"
                f"<ul style='margin:0 0 0 -22px'>{lis}</ul>")

    b = "<b>{}</b>".format
    parts = [
        sec("👆 摸摸她", [
            f"{b('点头顶')}：摸头，她会眯眼享受；{b('点脸蛋')}：戳脸；{b('点裙子')}：挠痒痒",
            f"{b('戳帽子')}：帽子会歪，4 秒内戳 3 下就掉了",
            f"{b('鼠标在头上来回晃')}（不用点）：蹭蹭头",
            f"3 秒内连戳 8 下她会{b('生气')}，过一会儿会原谅你",
            f"{b('滚轮')}：把她变大变小",
        ]),
        sec("✋ 拎起来", [
            f"{b('按住拖动')}：拎起来，松手会掉下去",
            f"拖着{b('快速一甩')}：她会飞出去、撞墙弹回来，然后晕乎乎",
            f"放到{b('窗口标题栏')}上：她会坐在窗口上，跟着窗口走",
            f"把{b('文字或文件拖到她身上')}：帮你记成待办",
        ]),
        sec("🖱️ 右键菜单里", [
            "🎁 递给她零食、🎮 陪她玩（跳舞、毛线球、躲猫猫、烟花、泡泡、午睡、🎡 幸运转盘帮你做决定）",
            f"{b('💬 和她聊天')}：填上 AI 的 API key 她就能自己回复你（DeepSeek、通义千问、Kimi、智谱、豆包、"
            "硅基流动、OpenAI、Gemini、Claude…），key 加密保存在你自己的电脑上",
            f"{b('🎋 今日运势')}：每天抽一支签（大吉 → 大凶），带干支日期和谏言；抽到不好的可以系签绳化解",
            f"{b('🛒 小卖部')}和{b('📜 任务')}：做任务、完成待办赚金币，买零食、道具、玩具、称号、气泡颜色和衣服；"
            "🎰 扭蛋机可以单抽或十连",
            f"{b('👗 换衣服')}：圣诞装、日常私服、万圣节魔女装（小卖部里买）；可以打开「按节日自动换装」；"
            "还能自己加衣服——在 clothes 文件夹里照着「新衣服模板」放图片就行",
            f"{b('🎨 界面颜色')}：跟随电脑 / 浅色 / 深色；窗口边框的颜色会跟着衣服变",
            f"{b('🌤️ 天气')}：填上你的城市，告诉你今天和明天的天气",
            "📝 待办事项（定时 / 每天 / 工作日 / 每周提醒）",
            "⏰ 小助手：🍅 番茄钟、💧 喝水 / 🧍 久坐提醒、签到记录、开机自启动",
            "❄️ 下雪、⏰ 报时、🪑 乖乖坐好、🧱 去墙角、👒 戴 / 摘帽子、音量",
            "⚙️ 设置、✏️ 修改称呼和生日",
        ]),
        sec("💬 AI 聊天时", [
            "她的回复会冒在头顶，长的完整内容在聊天框里",
            "她会时不时主动找你聊天（「⚙️ AI 设置」里可以调频率或关掉）",
            "聊到你要做的事（比如“明天下午去取快递”），她会问要不要加进待办",
            f"{b('🧠 记忆')}：你说过的重要的事（喜好、生日、要考试…）她会记住，以后会关心你；"
            "聊天框里点「🧠 记忆」可以看、可以删、也可以关掉",
        ]),
        sec("✨ 她会自己做的事", [
            "待办到点、番茄钟结束、该喝水 / 起来活动时提醒你",
            "每天第一次见面签到，节日和你的生日有惊喜",
            "你离开电脑 10 分钟她会睡着，回来时欢迎你；深夜会打瞌睡",
            "鼠标停在附近她会探身看你，停久了会走过来",
            "会在窗口之间跳来跳去（只从高的往低的跳），电脑放歌时会跟着节奏摇摆",
            "设置了城市的话，每天早上告诉你天气，要下雨会提醒你带伞",
            "打开「按节日自动换装」后，万圣节、12 月会自己换衣服",
            "你全屏看视频 / 玩游戏时自动躲起来",
        ]),
    ]
    parts.append(sec("🏅 成就与小结", [
        f"右键「🏅 成就徽章」：{len(ACHIEVEMENTS)} 个徽章，其中有些是{b('隐藏成就')}，解锁前只显示 ❓",
        "右键「📈 每周小结 · 📊 专注统计」：这周一起度过多久、签到、待办、番茄钟，还有每天专注时长的小图表；"
        "新的一周第一次见面时还会自动给你看上周的",
    ]))
    if hotkeys:
        parts.append(sec("⌨️ 快捷键（在任何程序里都能按）", [
            f"{b(hotkey_toggle)}：藏起 / 叫出她",
            f"{b(hotkey_todo)}：打开待办小本本",
        ]))
    parts.append(sec("💡 小提示", [
        "找不到她了？单击右下角托盘里的小图标就会出来",
        "金币不够？每天的任务、完成待办、签到、解锁成就都能赚",
        "所有数据（存档、记忆、AI key）都只存在你自己的电脑上",
        "这个说明随时可以点右键菜单右上角的小 ⓘ 再打开",
    ]))
    hello = f"{user_name}，" if user_name else ""
    head = f"<p style='margin:0 0 2px 0'>{hello}这些都是我会做的事哦~</p>"
    return f"<div style='font-family:\"Microsoft YaHei UI\"; font-size:12px; color:#5C282C'>{head}{''.join(parts)}</div>"


class HelpWindow(_DraggableCard):
    def __init__(self, avatar_pm: QPixmap, html: str) -> None:
        super().__init__()
        self.setWindowTitle("Kotone 能做什么")
        _, lay = _make_card_frame(self, "TodoCard")
        lay.parentWidget().setStyleSheet(card_qss(SETTINGS_EXTRA_QSS + """
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
QScrollBar:vertical { width: 8px; background: transparent; margin: 2px; }
QScrollBar::handle:vertical { background: rgba(226, 91, 103, 110); border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""))
        _card_header(lay, avatar_pm, "ⓘ Kotone 能做什么", self.close)
        self.body = QLabel(html)
        self.body.setTextFormat(Qt.TextFormat.RichText)
        self.body.setWordWrap(True)
        self.body.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.body)
        lay.addWidget(scroll, 1)
        btns = QHBoxLayout()
        btns.addStretch()
        ok = QPushButton("知道啦♪")
        ok.setObjectName("PrimaryBtn")
        ok.setCursor(Qt.CursorShape.PointingHandCursor)
        ok.clicked.connect(self.close)
        btns.addWidget(ok)
        lay.addLayout(btns)
        self.setFixedWidth(400)

    def set_html(self, html: str) -> None:
        self.body.setText(html)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def open_at(self, x: int, y: int, max_h: int) -> None:
        self.setFixedHeight(min(max_h, 600))
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()


# =============================================================================
# Kotone 桌面宠物主窗口
# =============================================================================

class KotonePet(QWidget):
    """Kotone 圣诞棉花娃娃桌宠主控件。"""

    def __init__(self) -> None:
        super().__init__(None)

        # 窗口特性：无边框、置顶、不占任务栏、透明背景（自动鼠标穿透）
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        # 显示/重新出现时不抢走当前程序的键盘焦点（例如退出全屏视频后自动出现）
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)   # 可以把文字/文件拖给她，变成待办

        # 加载并预处理全部 12 张角色立绘、闭眼睡颜立绘、肢体分层绑定、内置音效及可选道具图片
        ensure_default_sounds()
        self.sprites: Dict[Tuple[bool, str], ProcessedSprite] = {}
        self.walk_rigs: Dict[bool, Optional[RiggedWalkSprite]] = {}
        self.lifted_rigs: Dict[bool, Optional[RiggedLiftedSprite]] = {}
        self.prop_pixmaps: Dict[str, Optional[QPixmap]] = {}
        self.ref_rel_height: float = 0.855
        self.touch_zones: Dict[Tuple[bool, str], Tuple[float, float, float]] = {}
        self._outfit_cache: Dict[str, dict] = {}
        self.owned_outfits: List[str] = []      # 用金币买下的衣服
        self.ui_mode: str = "auto"              # 界面颜色：auto 跟随电脑 / light / dark
        self._ui_mode_check: float = 0.0
        self.outfit_auto: bool = True           # 按节日自动换装
        self.outfit_auto_season: str = ""       # 已经处理过的“季节”（避免同一个季节里反复换）
        self._season_checked_day: str = ""
        ensure_outfit_template()
        refresh_custom_outfits()
        self.outfit: str = peek_saved_outfit()
        if not outfit_available(OUTFIT_BY_ID[self.outfit]):
            self.outfit = DEFAULT_OUTFIT
        self._load_all_assets()

        # 外观与全局状态
        self.has_hat: bool = True
        self._hat_pref: bool = True     # 换成没有帽子的衣服时，记住原来戴没戴帽子
        self.sound_enabled: bool = True
        self.sound_volume: float = 0.75
        self._poke_sfx_idx: int = 0
        self.display_height: float = DEFAULT_HEIGHT
        self.target_display_height: float = DEFAULT_HEIGHT
        self.facing_right: bool = True

        # 养成系统：饱食度 (0~100)、心情 (0~100)、好感度 (0+)
        self.hunger: float = 80.0
        self.mood: float = 85.0
        self.affection: int = 10
        self._last_click_affection_ts: float = 0.0
        self._autosave_timer: float = 0.0
        self.auto_hide_fullscreen: bool = True
        self._linux_hint_shown: bool = False
        # 小助手设置与记录（喝水/久坐间隔为 0 表示关闭）
        self.water_interval_min: int = 45
        self.sit_interval_min: int = 60
        self.last_checkin: str = ""
        self.checkin_streak: int = 0
        self.checkin_total: int = 0
        self.pomo_date: str = ""
        self.pomo_count: int = 0
        # 称呼 / 生日 / 设置面板里的选项
        self.user_name: str = ""
        self.birthday: str = ""                 # "MM-DD"，空表示没设
        self.name_asked: bool = False           # 首次见面对话框是否已经问过
        self.birthday_celebrated_year: int = 0
        self.POMO_FOCUS_MIN: int = 25
        self.POMO_BREAK_MIN: int = 5
        self.quiet_enabled: bool = False
        self.quiet_start: str = "22:00"
        self.quiet_end: str = "08:00"
        self.chatter_level: str = "normal"
        self.hotkeys_enabled: bool = True
        self.hotkey_toggle: str = DEFAULT_HOTKEY_TOGGLE
        self.hotkey_todo: str = DEFAULT_HOTKEY_TODO
        self._hidden_by_user: bool = False      # 用快捷键藏起来了
        # 成就与每周小结
        self.stats: Dict[str, object] = json.loads(json.dumps(STAT_DEFAULTS))
        self.daily: Dict[str, Dict[str, float]] = {}
        self.achievements: Dict[str, str] = {}
        self.last_weekly_week: str = ""
        self._ach_toast: Optional[AchievementToast] = None
        self._ach_window: Optional[AchievementsWindow] = None
        self._week_window: Optional[WeeklySummaryWindow] = None
        # 金币 / 背包 / 商店 / 任务（老存档第一次用上时也送一份新手礼包）
        self.coins: int = STARTER_COINS
        self.inventory: Dict[str, int] = dict(STARTER_BAG)
        self.owned: List[str] = []                 # 永久解锁的玩具 / 称号 / 气泡主题
        self.equipped_title: str = ""
        self.bubble_theme: str = ""
        self.double_coin_until: float = 0.0
        self.quest_state: Dict[str, object] = {}   # 今天/本周已领取、已提醒的任务
        self._shop_window: Optional["ShopWindow"] = None
        self._quest_window: Optional["QuestWindow"] = None
        self._gacha_window: Optional["GachaWindow"] = None
        self.gacha_pity: int = 0                   # 距离上次 SSR 已经抽了几次
        self._gacha_stage: Optional["GachaStage"] = None
        self._gacha_side: int = 1
        self._gacha_base_x: float = 0.0
        self._gacha_lunge: bool = False
        # 🎡 幸运转盘
        self.wheels: List[dict] = [new_wheel()]
        self.wheel_index: int = 0
        self._wheel_window: Optional["LuckyWheelWindow"] = None
        self._save_soon_timer = QTimer(self)
        self._save_soon_timer.setSingleShot(True)
        self._save_soon_timer.setInterval(800)
        self._save_soon_timer.timeout.connect(self._save_state)
        # 🎋 今日运势
        self.omikuji: dict = {}
        self._omikuji_window: Optional["OmikujiWindow"] = None
        self._omikuji_pending_no: int = 0
        # 🤖 AI 聊天
        self.ai_provider: str = "deepseek"
        self.ai_keys: Dict[str, str] = {}          # 加密后的 key（每家公司一份）
        self.ai_models: Dict[str, str] = {}
        self.ai_urls: Dict[str, str] = {}          # 改过的接口地址
        self.ai_proactive: str = "low"
        self.ai_persona: str = ""
        self.ai_history: List[dict] = []
        self.ai_proactive_day: str = ""
        self.ai_proactive_count: int = 0
        self.ai_todo_ask: bool = True              # 聊天里提到要做的事，问要不要加进待办
        self.ai_todo_snooze_day: str = ""          # 勾了“今天不再询问”的那天
        self.ai_memory_on: bool = True             # 让她记住聊天里提到的重要的事
        self.ai_memory: List[Dict[str, str]] = []  # [{"text": 事情, "day": 记下的日期}]
        self._memory_window = None
        self.weather_city: str = ""                # 天气：城市（不填就不查）
        self.weather_loc: Dict[str, object] = {}   # {"name", "lat", "lon", "tz"}
        self.weather_data: Dict[str, object] = {}  # 最近一次查到的天气
        self.weather_ts: float = 0.0
        self.weather_morning: bool = True          # 每天早上说一下天气
        self.weather_morning_day: str = ""
        self._weather_busy: bool = False
        self._weather_window = None
        self._focus_window = None
        self._todo_card: Optional["TodoSuggestCard"] = None
        self.ai_bridge = AIBridge()
        self.ai_bridge.done.connect(self._ai_on_done)
        self._ai_rid: int = 0
        self._ai_rid_proactive: bool = False
        self._ai_next_proactive: float = 0.0
        self._say_queue: List[str] = []
        self._ai_chat_window: Optional["AIChatWindow"] = None
        self._ai_settings_window: Optional["AISettingsWindow"] = None
        # 听歌律动
        self.music_groove: bool = True
        self._grooving: bool = False
        self._g_fast = 0.0             # 音量快速包络
        self._g_slow = 0.0             # 音量慢速平均（判断节拍用）
        self._g_active = 0.0           # 已经连续有声音多少秒
        self._g_silent = 0.0           # 已经安静多少秒
        self._g_last_beat = 0.0
        self._g_beat_iv = 0.5          # 估计的节拍间隔（秒）
        self._g_phase = 0.0
        self._g_beats = 0
        self._g_started = 0.0
        self._g_greeted = 0.0
        self._g_minute_accum = 0.0
        self._gacha_rng = random.Random()
        self._fireworks_deluxe: bool = False
        self._toast_queue: List[str] = []
        self._checking_ach: bool = False
        self._minutes_accum: float = 0.0
        self._last_time_track: float = time.time()
        self._night_owl_day: str = ""
        self._save_notice: str = ""
        self._last_backup_ts: float = time.time()  # 读档成功时已同步过一次备份
        self._load_save()
        self.apply_ui_theme()
        init_sound_manager(self.sound_volume, self.sound_enabled)

        # 行为状态机与玩耍动画状态
        self.state: str = STATE_IDLE
        self.sit_mode: bool = False
        self.corner_mode: bool = False
        self.dance_timer: float = 0.0
        self.dance_phase: float = 0.0
        self.hide_seek_timer: float = 0.0
        self.hide_seek_stage: int = 0
        self.hide_seek_target_x: float = 0.0
        self.hide_seek_scale: float = 1.0
        self.yarn_origin_x: float = 0.0
        self.yarn_hop_index: int = 0
        self.yarn_hop_progress: float = 0.0
        self.yarn_hop_start_x: float = 0.0
        self.yarn_hop_end_x: float = 0.0
        self.play_timer: float = 0.0
        self.play_step: int = 0
        self._click_line_queue: List[str] = []
        self._last_click_line: str = ""
        self._click_queue_tier: int = -1
        self._status_card: Optional[StatusCardWidget] = None

        # 临时开心反馈与原地小跳
        self.happy_timer: float = 0.0
        self.jump_queue: int = 0
        self.jump_offset_y: float = 0.0
        self.jump_vy: float = 0.0

        # 物理位置：anchor_x, anchor_y 表示脚底中心在屏幕坐标系中的精确位置
        work = self._current_work_area()
        self.anchor_x: float = work.x() + work.width() * 0.72
        self.anchor_y: float = float(work.y() + work.height())
        self.vx: float = 0.0
        self.vy: float = 0.0

        # 散步 AI 与肢体动画相位
        self.walk_target_x: float = self.anchor_x
        self.idle_wait_timer: float = random.uniform(2.5, 5.5)
        self.walk_phase: float = 0.0
        self.flail_phase: float = 0.0
        self.breath_time: float = 0.0

        # 角度与果冻形变阻尼弹簧
        self.tilt_angle: float = 0.0       # 当前旋转角（度）
        self.swing_angle: float = 0.0      # 拎起时的惯性摆角
        self.swing_vel: float = 0.0
        self.jelly_sx: float = 1.0
        self.jelly_sy: float = 1.0
        self.jelly_vx: float = 0.0
        self.jelly_vy: float = 0.0

        # 鼠标拖动跟踪
        self._left_pressed: bool = False
        self._is_dragging: bool = False
        self._left_release_grace: float = 0.0
        self._press_global_pos: QPointF = QPointF()
        self._drag_anchor_offset: QPointF = QPointF()
        self._last_drag_x: float = 0.0
        self._drag_vx_smooth: float = 0.0
        self._last_drag_y: float = 0.0
        self._last_drag_t: float = time.perf_counter()
        self._drag_vy_smooth: float = 0.0

        # 互动：分区触摸 / 蹭头 / 连戳生气 / 眨眼 / 甩飞 / 注视跟随 / 坐窗口 / 睡觉
        self.pat_timer: float = 0.0          # >0 时眯眼享受
        self.wiggle_timer: float = 0.0       # >0 时被挠痒痒左右乱扭
        self.blink_timer: float = random.uniform(2.5, 5.5)
        self.blink_closed: float = 0.0
        self.doze_timer: float = 0.0         # 深夜打瞌睡点头
        self._last_doze_ts: float = time.time()
        self.angry_timer: float = 0.0
        self._click_times: List[float] = []
        self._hat_pokes: List[float] = []
        self._rub_last_x: Optional[float] = None
        self._rub_dir: int = 0
        self._rub_reversals: List[float] = []
        self._rubbing: bool = False
        self._rub_until: float = 0.0
        self._rub_started: float = 0.0
        self._rub_heart_cd: float = 0.0
        self._last_rub_reward_ts: float = 0.0
        self._thrown: bool = False
        self._bounces: int = 0
        self.lean_angle: float = 0.0
        self._lean_target: float = 0.0
        self._cursor_last_pos: QPoint = QCursor.pos()
        self._cursor_still_since: float = time.time()
        self._last_follow_ts: float = 0.0
        self.perch_hwnd: Optional[int] = None
        self.perch_rect: Optional[Tuple[float, float, float, float]] = None
        self._ignore_perch_hwnd: Optional[int] = None
        self._perch_candidates: List[Tuple[int, Tuple[float, float, float, float]]] = []
        self._perch_snapshot_ts: float = 0.0
        self._pending_hop: Optional[dict] = None   # 正走向窗口边缘，准备跳到旁边的窗口
        self._hop: Optional[dict] = None           # 正在空中跳向另一个窗口
        self._last_ride_ts: float = 0.0
        self._after_landing = None
        self._sleep_started_ts: float = 0.0
        self._yawned: bool = False

        # 粒子、气泡与投喂道具
        self.particles: List[Particle] = []
        self.active_prop: Optional[ActiveProp] = None
        self.speech_bubble: Optional[SpeechBubble] = None
        self.chatter_timer: float = random.uniform(6.0, 12.0)
        self._last_chatter_text: str = ""
        self.snow_overlay: Optional[SnowOverlay] = None

        # 计算窗口尺寸并定位到任务栏上方
        self._canvas_w: int = 1
        self._canvas_h: int = 1
        self._local_anchor_x: float = 0.0
        self._local_anchor_y: float = 0.0
        self._update_window_geometry()

        # 系统托盘图标
        self._tray: Optional[QSystemTrayIcon] = None
        self._setup_tray()

        # 主动画循环：有动作时 60 FPS，静止待机时自动降到约 22 FPS 省电，全屏隐藏时几乎暂停
        self._fps_mode: str = "fast"
        self._hidden_for_fullscreen: bool = False
        self._fullscreen_check_timer: float = 0.0
        self._fullscreen_override: bool = False
        self._fullscreen_clear_count: int = 0
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._timer.start(TICK_INTERVAL_FAST_MS)

        # 小助手：待办提醒、番茄钟、喝水/久坐提醒、每日签到
        self.todo_store = TodoStore(TODO_FILE)
        self._todo_window: Optional[TodoWindow] = None
        self._reminder_card: Optional[ReminderCard] = None
        self._reminder_queue: List[dict] = []
        self._ringing_loaded: bool = False
        self.pomo_phase: Optional[str] = None   # None | "focus" | "break"
        self.pomo_end_ts: float = 0.0
        self._pomo_prev_sit: bool = False
        now_ts = time.time()
        self.next_water_ts: float = now_ts + max(1, self.water_interval_min) * 60.0
        self.next_sit_ts: float = now_ts + max(1, self.sit_interval_min) * 60.0
        self._assistant_timer: float = 0.0
        self._fireworks_first_line: str = "哇！圣诞烟花好漂亮🎆"
        self._welcome_dialog: Optional[WelcomeDialog] = None
        self._settings_window: Optional[SettingsWindow] = None
        self._help_window: Optional[HelpWindow] = None
        self._menu_info_button: Optional[QPushButton] = None
        self._hotkeys_active: List[str] = []
        refresh_autostart_path()
        if IS_LINUX:
            global _LINUX_HOTKEY_HANDLER, _LINUX_HOTKEY_DRAIN
            _LINUX_HOTKEY_HANDLER = self._on_hotkey
            self._hotkey_filter = None
            if _LINUX_HOTKEY_DRAIN is None:
                t = QTimer(self)
                t.setInterval(80)
                t.timeout.connect(_linux_hotkey_drain)
                t.start()
                _LINUX_HOTKEY_DRAIN = t
        else:
            self._hotkey_filter = HotkeyEventFilter(int(self.winId()), self._on_hotkey)
            QApplication.instance().installNativeEventFilter(self._hotkey_filter)
        hotkey_problems = self.apply_hotkeys()
        self._rebuild_tray_menu()   # 托盘提示里写上快捷键
        if hotkey_problems:
            QTimer.singleShot(3000, lambda: self._show_bubble(
                hotkey_problems[0] + "\n（右键 → ⚙️ 设置 里可以换）", duration=5.0))
        if not self.name_asked:
            # 第一次见面：问一下怎么称呼你（只问这一次，之后可以在菜单里改）
            QTimer.singleShot(1200, lambda: self.show_welcome_dialog(first_time=True))

        self._warm_up_text_rendering()

        # 老存档里已经满足条件的成就（比如好感已经很高），启动时一次性补发
        self._check_achievements()

        if self._save_notice:
            self._show_bubble(self._save_notice, duration=4.5)

    def _warm_up_text_rendering(self) -> None:
        """
        第一次画带 emoji 的气泡时 Windows 要临时加载 emoji/符号回退字体，会让动画卡住近 1 秒。
        启动时先在看不见的画布上画一次，把这次卡顿挪到加载阶段。
        """
        try:
            pm = QPixmap(max(1, self._canvas_w), max(1, self._canvas_h))
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._paint_speech_bubble(
                p, SpeechBubble(text="预热♡♪✨🎄❄️💕🍙😊☕🧶🎁💤\n📅⏰🌙☀️🍅💧🧍📝🎉🧧🏮🥮🎃🎈🔔💢⬇️(╯‵□′)╯", life=0.5, max_life=1.0)
            )
            self._paint_particle(
                p,
                Particle(kind="float_text", x=0.0, y=-50.0, vx=0.0, vy=0.0, size=11.0, life=0.5,
                         max_life=1.0, phase=0.0, rotation=0.0, rot_speed=0.0,
                         color=QColor("#D92E46"), text="💕好感+2"),
            )
            p.end()
        except Exception as exc:
            log.warning("文字渲染预热失败（不影响使用）: %s", exc)

    # -------------------------------------------------------------------------
    # 存档读写与养成数值系统（饱食度 / 心情 / 好感度）
    # -------------------------------------------------------------------------

    @staticmethod
    def _read_save_json(path: str) -> Optional[dict]:
        if not os.path.isfile(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except Exception as exc:
            log.warning("读取存档失败 %s: %s", path, exc)
            return None

    @staticmethod
    def _write_json_atomic(path: str, data: dict) -> None:
        """先写临时文件并刷到磁盘，再原子替换：写到一半断电/崩溃也不会留下损坏的存档。"""
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    def _load_save(self) -> None:
        """读取存档；主存档损坏时自动用备份恢复，并把损坏文件另存一份，绝不悄悄清空好感度。"""
        self._save_notice = ""
        if not os.path.isfile(SAVE_FILE) and not os.path.isfile(SAVE_BACKUP_FILE):
            return

        data = self._read_save_json(SAVE_FILE)
        if data is None:
            if os.path.isfile(SAVE_FILE):
                corrupt_path = f"{SAVE_FILE}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}"
                try:
                    os.replace(SAVE_FILE, corrupt_path)
                    log.warning("主存档损坏，已另存为 %s", corrupt_path)
                except Exception as exc:
                    log.warning("另存损坏存档失败: %s", exc)
            data = self._read_save_json(SAVE_BACKUP_FILE)
            if data is not None:
                log.info("已从备份存档恢复")
                self._save_notice = "存档出了点小问题，已经用备份恢复啦♡"
            else:
                log.warning("没有可用的备份存档，使用初始数值")
                return

        self._apply_save_data(data)

        # 成功读取的存档就是“确认完好”的版本，同步一份作为下次的备份
        try:
            self._write_json_atomic(SAVE_BACKUP_FILE, data)
        except Exception as exc:
            log.warning("写入备份存档失败: %s", exc)

    def _apply_save_data(self, data: dict) -> None:
        try:
            self.hunger = float(np.clip(data.get("hunger", 80.0), 0.0, 100.0))
            self.mood = float(np.clip(data.get("mood", 85.0), 0.0, 100.0))
            self.affection = max(0, int(data.get("affection", 10)))
            self._hat_pref = bool(data.get("has_hat", True))
            oid = data.get("outfit", DEFAULT_OUTFIT)
            if oid in OUTFIT_BY_ID and oid != self.outfit and outfit_available(OUTFIT_BY_ID[oid]):
                self.outfit = oid
                self._apply_outfit_assets(oid)
            self.has_hat = self._hat_pref if self.current_outfit().hat_name else False
            self.sound_enabled = bool(data.get("sound_enabled", True))
            self.sound_volume = float(np.clip(data.get("sound_volume", 0.75), 0.0, 1.0))
            global SOUND_ENABLED, SOUND_VOLUME
            SOUND_ENABLED = self.sound_enabled
            SOUND_VOLUME = self.sound_volume
            saved_h = float(np.clip(data.get("display_height", DEFAULT_HEIGHT), MIN_HEIGHT, MAX_HEIGHT))
            self.display_height = saved_h
            self.target_display_height = saved_h
            self.auto_hide_fullscreen = bool(data.get("auto_hide_fullscreen", True))
            self._linux_hint_shown = bool(data.get("linux_hint_shown", False))
            self.water_interval_min = int(data.get("water_interval_min", self.water_interval_min))
            self.sit_interval_min = int(data.get("sit_interval_min", self.sit_interval_min))
            self.last_checkin = str(data.get("last_checkin", ""))
            self.checkin_streak = max(0, int(data.get("checkin_streak", 0)))
            self.checkin_total = max(0, int(data.get("checkin_total", 0)))
            self.pomo_date = str(data.get("pomo_date", ""))
            self.pomo_count = max(0, int(data.get("pomo_count", 0)))
            self.user_name = clean_user_name(str(data.get("user_name", "")))
            self.birthday = str(data.get("birthday", "")) if parse_birthday(str(data.get("birthday", ""))) else ""
            self.name_asked = bool(data.get("name_asked", False))
            self.birthday_celebrated_year = int(data.get("birthday_celebrated_year", 0))
            self.POMO_FOCUS_MIN = int(np.clip(int(data.get("pomo_focus_min", 25)), 5, 120))
            self.POMO_BREAK_MIN = int(np.clip(int(data.get("pomo_break_min", 5)), 1, 60))
            self.quiet_enabled = bool(data.get("quiet_enabled", False))
            self.quiet_start = str(data.get("quiet_start", "22:00"))
            self.quiet_end = str(data.get("quiet_end", "08:00"))
            level = str(data.get("chatter_level", "normal"))
            self.chatter_level = level if level in {c[1] for c in CHATTER_LEVELS} else "normal"
            self.hotkeys_enabled = bool(data.get("hotkeys_enabled", True))
            self.hotkey_toggle = str(data.get("hotkey_toggle", DEFAULT_HOTKEY_TOGGLE)) or DEFAULT_HOTKEY_TOGGLE
            self.hotkey_todo = str(data.get("hotkey_todo", DEFAULT_HOTKEY_TODO)) or DEFAULT_HOTKEY_TODO
            saved_stats = data.get("stats", {})
            if isinstance(saved_stats, dict):
                for k, default in STAT_DEFAULTS.items():
                    v = saved_stats.get(k, default)
                    if isinstance(default, dict):
                        self.stats[k] = {str(kk): float(vv) for kk, vv in v.items()} if isinstance(v, dict) else {}
                    else:
                        self.stats[k] = float(v) if isinstance(v, (int, float)) else default
            self.stats["best_streak"] = max(float(self.stats.get("best_streak", 0)), float(self.checkin_streak))
            daily = data.get("daily", {})
            self.daily = {str(k): dict(v) for k, v in daily.items() if isinstance(v, dict)} if isinstance(daily, dict) else {}
            ach = data.get("achievements", {})
            self.achievements = {k: str(v) for k, v in ach.items() if k in ACHIEVEMENT_BY_ID} if isinstance(ach, dict) else {}
            self.last_weekly_week = str(data.get("last_weekly_week", ""))
            if "coins" in data:
                self.coins = max(0, int(data.get("coins", 0)))
                inv = data.get("inventory", {})
                self.inventory = {str(k): int(v) for k, v in inv.items()
                                  if k in SHOP_BY_ID and int(v) > 0} if isinstance(inv, dict) else {}
            owned = data.get("owned", [])
            self.owned = [str(x) for x in owned if str(x) in SHOP_BY_ID] if isinstance(owned, list) else []
            self.equipped_title = str(data.get("equipped_title", ""))
            if self.equipped_title not in self.owned:
                self.equipped_title = ""
            self.bubble_theme = str(data.get("bubble_theme", ""))
            if self.bubble_theme not in self.owned:
                self.bubble_theme = ""
            self.double_coin_until = float(data.get("double_coin_until", 0.0))
            qs = data.get("quest_state", {})
            self.quest_state = dict(qs) if isinstance(qs, dict) else {}
            self.gacha_pity = int(np.clip(int(data.get("gacha_pity", 0)), 0, GACHA_PITY - 1))
            self.music_groove = bool(data.get("music_groove", True))
            self._load_ai_state(data)
            oo = data.get("owned_outfits", [])
            self.owned_outfits = [str(x) for x in oo][:200] if isinstance(oo, list) else []
            self.outfit_auto = bool(data.get("outfit_auto", True))
            um = str(data.get("ui_mode", "auto"))
            self.ui_mode = um if um in dict(UI_MODES) else "auto"
            self.weather_city = str(data.get("weather_city", ""))[:30]
            wl = data.get("weather_loc", {})
            self.weather_loc = wl if isinstance(wl, dict) and "lat" in wl and "lon" in wl else {}
            wd = data.get("weather_data", {})
            self.weather_data = wd if isinstance(wd, dict) and isinstance(wd.get("days"), list) else {}
            self.weather_ts = float(data.get("weather_ts", 0.0) or 0.0)
            self.weather_morning = bool(data.get("weather_morning", True))
            self.weather_morning_day = str(data.get("weather_morning_day", ""))
            self.outfit_auto_season = str(data.get("outfit_auto_season", ""))
            if not self.outfit_owned(self.outfit):
                # 有“买衣服”之前就已经穿上的衣服，直接送你
                self.owned_outfits.append(self.outfit)
            omi = data.get("omikuji", {})
            if isinstance(omi, dict) and omi.get("date") and 0 <= int(omi.get("level", -1)) < len(OMIKUJI_LEVELS):
                self.omikuji = omi
            wl = data.get("wheels")
            if isinstance(wl, list):
                wheels = [w for w in (clean_wheel(x) for x in wl[:WHEEL_MAX_SAVED]) if w is not None]
                if wheels:
                    self.wheels = wheels
                    self.wheel_index = int(np.clip(int(data.get("wheel_index", 0)), 0, len(wheels) - 1))

            # 离线温和衰减（最多微降少量，避免久别重逢时太饥饿）
            last_ts = float(data.get("last_saved", time.time()))
            elapsed_hours = max(0.0, (time.time() - last_ts) / 3600.0)
            if elapsed_hours > 0.25:
                self.hunger = max(25.0, self.hunger - min(18.0, elapsed_hours * 1.0))
                self.mood = max(35.0, self.mood - min(12.0, elapsed_hours * 0.7))
        except Exception as exc:
            log.warning("存档字段解析失败（部分数值使用默认值）: %s", exc)

    def _save_state(self) -> None:
        data = {
            "linux_hint_shown": bool(self._linux_hint_shown),
            "hunger": round(self.hunger, 2),
            "mood": round(self.mood, 2),
            "affection": int(self.affection),
            "has_hat": bool(self.has_hat if self.current_outfit().hat_name else self._hat_pref),
            "outfit": self.outfit,
            "sound_enabled": bool(self.sound_enabled),
            "sound_volume": round(self.sound_volume, 2),
            "display_height": round(self.target_display_height, 1),
            "auto_hide_fullscreen": bool(self.auto_hide_fullscreen),
            "water_interval_min": int(self.water_interval_min),
            "sit_interval_min": int(self.sit_interval_min),
            "last_checkin": self.last_checkin,
            "checkin_streak": int(self.checkin_streak),
            "checkin_total": int(self.checkin_total),
            "pomo_date": self.pomo_date,
            "pomo_count": int(self.pomo_count),
            "user_name": self.user_name,
            "birthday": self.birthday,
            "name_asked": bool(self.name_asked),
            "birthday_celebrated_year": int(self.birthday_celebrated_year),
            "pomo_focus_min": int(self.POMO_FOCUS_MIN),
            "pomo_break_min": int(self.POMO_BREAK_MIN),
            "quiet_enabled": bool(self.quiet_enabled),
            "quiet_start": self.quiet_start,
            "quiet_end": self.quiet_end,
            "chatter_level": self.chatter_level,
            "hotkeys_enabled": bool(self.hotkeys_enabled),
            "hotkey_toggle": self.hotkey_toggle,
            "hotkey_todo": self.hotkey_todo,
            "stats": self.stats,
            "daily": self.daily,
            "achievements": self.achievements,
            "last_weekly_week": self.last_weekly_week,
            "coins": int(self.coins),
            "inventory": {k: int(v) for k, v in self.inventory.items() if v > 0},
            "owned": list(self.owned),
            "owned_outfits": list(self.owned_outfits),
            "outfit_auto": bool(self.outfit_auto),
            "ui_mode": self.ui_mode,
            "weather_city": self.weather_city,
            "weather_loc": dict(self.weather_loc),
            "weather_data": dict(self.weather_data),
            "weather_ts": float(self.weather_ts),
            "weather_morning": bool(self.weather_morning),
            "weather_morning_day": self.weather_morning_day,
            "outfit_auto_season": self.outfit_auto_season,
            "equipped_title": self.equipped_title,
            "bubble_theme": self.bubble_theme,
            "double_coin_until": float(self.double_coin_until),
            "quest_state": self.quest_state,
            "gacha_pity": int(self.gacha_pity),
            "music_groove": bool(self.music_groove),
            "omikuji": self.omikuji,
            "wheels": self.wheels,
            "wheel_index": int(self.wheel_index),
            "ai_provider": self.ai_provider,
            "ai_keys": dict(self.ai_keys),
            "ai_models": dict(self.ai_models),
            "ai_urls": dict(self.ai_urls),
            "ai_proactive": self.ai_proactive,
            "ai_persona": self.ai_persona,
            "ai_history": self.ai_history[-AI_HISTORY_KEEP:],
            "ai_proactive_day": self.ai_proactive_day,
            "ai_proactive_count": int(self.ai_proactive_count),
            "ai_todo_ask": bool(self.ai_todo_ask),
            "ai_memory_on": bool(self.ai_memory_on),
            "ai_memory": list(self.ai_memory),
            "ai_todo_snooze_day": self.ai_todo_snooze_day,
            "last_saved": time.time(),
        }
        try:
            self._write_json_atomic(SAVE_FILE, data)
        except Exception as exc:
            log.warning("保存存档失败: %s", exc)
            return
        # 每 10 分钟顺便刷新一次备份存档
        now = time.time()
        if now - self._last_backup_ts >= 600.0:
            self._last_backup_ts = now
            try:
                self._write_json_atomic(SAVE_BACKUP_FILE, data)
            except Exception as exc:
                log.warning("刷新备份存档失败: %s", exc)

    def _spawn_float_text(self, text: str, color: QColor, offset_x: float = 0.0, delay_y: float = 0.0) -> None:
        """在角色旁飘起可爱的数值提示（如 饱食+20 / 心情+18 / 好感+3♡）。"""
        scale = self.display_height / 180.0
        self.particles.append(
            Particle(
                kind="float_text",
                x=offset_x,
                y=-self.display_height * 0.78 - delay_y,
                vx=random.uniform(-8.0, 8.0) * scale,
                vy=-38.0 * scale,
                size=11.0,
                life=0.0,
                max_life=1.35,
                phase=0.0,
                rotation=0.0,
                rot_speed=0.0,
                color=color,
                text=text,
            )
        )

    def _spawn_music_notes(self, count: int = 3) -> None:
        """跳舞时飘出的彩色音符粒子。"""
        palette = [QColor("#FF5C8A"), QColor("#FFB300"), QColor("#42A5F5"), QColor("#66BB6A")]
        glyphs = ["♪", "♫", "♬"]
        scale = self.display_height / 180.0
        for i in range(count):
            self.particles.append(
                Particle(
                    kind="note",
                    x=random.uniform(-45.0, 45.0) * scale,
                    y=-self.display_height * random.uniform(0.70, 0.95),
                    vx=random.uniform(-22.0, 22.0) * scale,
                    vy=random.uniform(-52.0, -34.0) * scale,
                    size=random.uniform(13.0, 17.0) * scale,
                    life=0.0,
                    max_life=random.uniform(1.1, 1.5),
                    phase=random.uniform(0.0, math.tau),
                    rotation=random.uniform(-16.0, 16.0),
                    rot_speed=random.uniform(-24.0, 24.0),
                    color=palette[i % len(palette)],
                    text=random.choice(glyphs),
                )
            )

    def _add_stats(
        self,
        hunger_delta: float = 0.0,
        mood_delta: float = 0.0,
        affection_delta: int = 0,
        show_popup: bool = True,
    ) -> None:
        """统一增减养成数值，触发飘字反馈、好感度等级提升庆祝并持久化存档。"""
        old_tier_idx, _, _, _ = get_affection_tier(self.affection)

        self.hunger = float(np.clip(self.hunger + hunger_delta, 0.0, 100.0))
        self.mood = float(np.clip(self.mood + mood_delta, 0.0, 100.0))
        self.affection = max(0, self.affection + int(affection_delta))

        new_tier_idx, new_tier_title, _, _ = get_affection_tier(self.affection)

        if show_popup:
            popups: List[Tuple[str, QColor]] = []
            if hunger_delta > 0:
                popups.append((f"🍙饱食+{int(round(hunger_delta))}", QColor("#E66A2C")))
            if mood_delta > 0:
                popups.append((f"😊心情+{int(round(mood_delta))}", QColor("#D85A94")))
            if affection_delta > 0:
                popups.append((f"💕好感+{affection_delta}", QColor("#D92E46")))
            for idx, (txt, col) in enumerate(popups):
                ox = (idx - (len(popups) - 1) * 0.5) * 34.0
                self._spawn_float_text(txt, col, offset_x=ox, delay_y=idx * 14.0)

        # 好感度跨越等级时触发特别升级庆祝！
        if new_tier_idx > old_tier_idx:
            self._trigger_happy(duration=2.8, hops=2)
            self._spawn_hearts(count=4)
            self._spawn_golden_stars(count=8)
            self._show_bubble(f"✨好感度升级！→ {new_tier_title}\n解锁了新的专属对话哦♡", duration=4.6)
            play_sound_if_exists("happy.wav")

        if self._status_card is not None and self._status_card.isVisible():
            self._status_card.refresh_stats(self.hunger, self.mood, self.affection)

        if affection_delta > 0:
            self._check_achievements()   # 好感度类成就
        self._save_state()

    def _show_status_card(self) -> None:
        """在桌宠旁弹出可爱的圣诞状态小档案卡片。"""
        if self._status_card is None:
            self._status_card = StatusCardWidget(self.sprites[(True, "idle")].pixmap)
        self._status_card.refresh_stats(self.hunger, self.mood, self.affection)

        work = self._current_work_area()
        cw = self._status_card.width()
        ch = self._status_card.height()
        # 优先显示在桌宠左上方，靠边时自动翻到右上方
        px = int(self.anchor_x - self.display_height * 0.45 - cw)
        if px < work.x() + 12:
            px = int(self.anchor_x + self.display_height * 0.45)
        px = max(work.x() + 10, min(work.x() + work.width() - cw - 10, px))
        py = int(self.anchor_y - ch - 18)
        py = max(work.y() + 10, min(work.y() + work.height() - ch - 10, py))

        self._status_card.move(px, py)
        self._status_card.show()
        self._status_card.raise_()

    # -------------------------------------------------------------------------
    # 资源加载
    # -------------------------------------------------------------------------

    def _build_outfit_assets(self, oid: str) -> dict:
        """加载一套衣服的 12 张立绘，并生成闭眼脸、睡颜、走路摆手、拎起踢脚和点击区域。"""
        outfit = OUTFIT_BY_ID.get(oid, OUTFIT_BY_ID[DEFAULT_OUTFIT])
        sprites: Dict[Tuple[bool, str], ProcessedSprite] = {}
        walk_rigs: Dict[bool, Optional[RiggedWalkSprite]] = {}
        lifted_rigs: Dict[bool, Optional[RiggedLiftedSprite]] = {}
        touch_zones: Dict[Tuple[bool, str], Tuple[float, float, float]] = {}

        # 圣诞装：先从 06_happy_hat.png 提取真实白色毛绒帽球，用于无损补齐其他 4 张戴帽立绘缺失的帽球
        pompom_patch = None
        if not outfit.generic:
            pompom_patch = _extract_pompom_from_happy_hat(resolve_asset_path(SPRITE_FILES[(True, "happy")]))

        loaded: Dict[Tuple[str, str], ProcessedSprite] = {}   # 同一张图只处理一次（没帽子的衣服两套共用）
        for (has_hat, action), filename in outfit.files.items():
            swap = None
            if action == "lifted":
                if outfit.face_swap == "table":
                    swap = LIFTED_FACE_TARGETS.get(os.path.basename(filename))
                elif outfit.face_swap == "auto":
                    swap = "auto"
            key = (filename, f"{action == 'side'}|{swap is not None}")
            sprite = loaded.get(key)
            if sprite is None:
                sprite = load_and_preprocess_sprite(
                    resolve_asset_path(filename),
                    pompom_patch=pompom_patch if has_hat else None,
                    flip_x=outfit.flip_side and action == "side",
                    swap_eyes=swap,
                )
                # 自定义衣服：侧身图脸朝左的话自动翻过来，和圣诞装走路方向一致
                if sprite is not None and outfit.custom and action == "side" and face_on_right(sprite.rgba) is False:
                    sprite = flip_sprite(sprite)
                if sprite is not None:
                    loaded[key] = sprite
            if sprite is None:
                sprite = create_fallback_sprite(has_hat, action)
            sprites[(has_hat, action)] = sprite

        # 使用站立戴帽正面图的相对高度作为统一比例基准
        ref_rel_height = 0.855
        front_sprite = sprites.get((True, "idle"))
        if front_sprite and front_sprite.rel_height > 0.1:
            ref_rel_height = front_sprite.rel_height

        def _eyes(sp: ProcessedSprite) -> Optional[List[Tuple[int, int, int, int]]]:
            try:
                return detect_eye_boxes(sp.rgba, skin_guard=outfit.generic)
            except Exception:
                return None

        # 构建戴帽/无帽两套闭眼小憩立绘、走路摆手与拎起踢脚绑定
        for hat_flag in (True, False):
            sitting = sprites[(hat_flag, "sitting")]
            if outfit.generic:
                sleeping = build_closed_eye_sprite(sitting, _eyes(sitting)) or sitting
            else:
                sleeping = build_sleeping_sprite(sitting)
            sprites[(hat_flag, "sleeping")] = sleeping
            sprites[(hat_flag, "sitting_closed")] = sleeping
            walk_rigs[hat_flag] = build_walk_rig(sprites[(hat_flag, "side")]) if outfit.arm_swing else None
            try:
                lifted_rigs[hat_flag] = build_lifted_rig(sprites[(hat_flag, "lifted")], generic=outfit.generic)
            except Exception as exc:
                log.warning("拎起踢脚绑定失败（%s）：%s", oid, exc)
                lifted_rigs[hat_flag] = None

        # 自动识别正面立绘的眼睛：生成“眯眼享受/眨眼”闭眼脸，并据此划分头顶/脸蛋/身体点击区域
        # touch_zones[(戴帽, 动作)] = (脸部下沿, 脸部上沿, 帽子下沿)，单位是“离脚底的高度 / 立绘高度”
        for action in ("idle", "happy", "sitting"):
            for hat_flag in (True, False):
                sp = sprites[(hat_flag, action)]
                eyes = _eyes(sp)
                if eyes is None:
                    continue
                if action != "sitting":
                    closed = build_closed_eye_sprite(sp, eyes)
                    if closed is not None:
                        sprites[(hat_flag, action + "_closed")] = closed
                h = float(sp.height)
                eye_top = 1.0 - min(e[2] for e in eyes) / h
                eye_bot = 1.0 - max(e[3] for e in eyes) / h
                hat_lo = 1.01
                if hat_flag and outfit.hat_name:
                    bare = sprites[(False, action)]
                    hat_lo = min(0.97, bare.rel_height / max(0.01, sp.rel_height))
                touch_zones[(hat_flag, action)] = (eye_bot - 0.10, eye_top + 0.06, hat_lo)

        return {"sprites": sprites, "walk_rigs": walk_rigs, "lifted_rigs": lifted_rigs,
                "touch_zones": touch_zones, "ref_rel_height": ref_rel_height}

    def _apply_outfit_assets(self, oid: str) -> None:
        pack = self._outfit_cache.get(oid)
        if pack is None:
            t0 = time.time()
            outfit = OUTFIT_BY_ID.get(oid, OUTFIT_BY_ID[DEFAULT_OUTFIT])
            key = outfit_cache_key(outfit)
            pack = load_outfit_cache(outfit.id, key)
            if pack is not None:
                log.info("从缓存加载衣服 %s 用时 %.2fs", oid, time.time() - t0)
            else:
                pack = self._build_outfit_assets(oid)
                log.info("处理衣服 %s 用时 %.2fs", oid, time.time() - t0)
                if outfit_available(outfit):     # 缺图（用了占位娃娃）时不缓存，补上图后再处理
                    save_outfit_cache(outfit.id, key, pack)
            self._outfit_cache[oid] = pack
        self.sprites = pack["sprites"]
        self.walk_rigs = pack["walk_rigs"]
        self.lifted_rigs = pack["lifted_rigs"]
        self.touch_zones = pack["touch_zones"]
        self.ref_rel_height = pack["ref_rel_height"]

    def _load_all_assets(self) -> None:
        self._apply_outfit_assets(self.outfit)

        # 加载可选道具图片（若无则运行时用 QPainter 绘制）
        for prop_key, filename in PROP_FILES.items():
            path = resolve_asset_path(filename)
            sp = load_and_preprocess_sprite(path)
            self.prop_pixmaps[prop_key] = sp.pixmap if sp is not None else None

    def _make_tray_icon(self) -> QIcon:
        sprite = self.sprites[(True, "idle")]
        size = 64
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        scaled = sprite.pixmap.scaled(
            QSize(size - 4, size - 4),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = (size - scaled.width()) // 2
        y = (size - scaled.height()) // 2
        p.drawPixmap(x, y, scaled)
        p.end()
        return QIcon(pm)

    def _linux_show_help_hint(self) -> None:
        """首次启动时弹出一次“她能做什么”说明卡片（有托盘也能看，之后不再弹）。"""
        if self._linux_hint_shown:
            return
        self._linux_hint_shown = True
        self._save_state()
        try:
            QTimer.singleShot(600, self.open_help)
        except Exception:
            pass

    def _show_linux_recovery_hint(self) -> None:
        """Linux 上没开托盘时给个提示：右键菜单 + 快捷键就能操作。"""
        try:
            self._show_bubble("按 " + self.hotkey_toggle + " 可以把我藏起来 / 叫出来♪", duration=4.0)
        except Exception:
            pass
        log.info("Linux 提示：%s 显示/隐藏，%s 打开待办；右键菜单里还有设置和退出",
                 self.hotkey_toggle, self.hotkey_todo)
        self._linux_show_help_hint()

    @staticmethod
    def _x11_tray_manager_available() -> bool:
        """检查 X11 上是否真有状态栏：XEmbed（_NET_SYSTEM_TRAY_S0）或 StatusNotifierWatcher 都算。"""
        try:
            import subprocess
            for atom in ("_NET_SYSTEM_TRAY_S0",):
                out = subprocess.run(["xprop", "-root", atom], capture_output=True, text=True, timeout=1.0)
                if out.returncode == 0 and "not found" not in out.stdout:
                    return True
            # GNOME 的 AppIndicator 扩展：注册 StatusNotifierHost 就说明有托盘
            out = subprocess.run(
                ["dbus-send", "--session", "--print-reply", "--dest=org.kde.StatusNotifierWatcher",
                 "/StatusNotifierWatcher", "org.freedesktop.DBus.Properties.Get",
                 "string:org.kde.StatusNotifierWatcher", "string:IsStatusNotifierHostRegistered"],
                capture_output=True, text=True, timeout=1.0)
            if out.returncode == 0 and "boolean true" in out.stdout:
                return True
            return False
        except Exception:
            return False

    def _setup_tray(self) -> None:
        tray_ok = QSystemTrayIcon.isSystemTrayAvailable()
        if IS_LINUX and tray_ok:
            # GNOME 的“托盘可用”是个假象：插件注册了协议，但没有真正画图标（Qt 6 没内建
            # StatusNotifier 客户端），所以要再看一眼有没有 XEmbed 托盘或 Indicator 宿主。
            tray_ok = self._x11_tray_manager_available()
        if IS_LINUX:
            self._linux_tray_checked = True
        # Linux 上托盘能不能用不影响右键菜单和快捷键；无论如何都发一次“无托盘”提示，
        # 区别只是提示前先等 4 秒。
        if not tray_ok:
            if IS_LINUX:
                log.info("系统托盘不可用（GNOME 需要 AppIndicator 扩展），"
                         "请用右键菜单或快捷键操作桌宠")
                QTimer.singleShot(4000, self._show_linux_recovery_hint)
        elif IS_LINUX:
            log.info("检测到系统托盘（XEmbed / StatusNotifier）")
            self._linux_show_help_hint()
        if not tray_ok:
            return
        self._tray = QSystemTrayIcon(self._make_tray_icon(), self)
        self._tray.setToolTip("Kotone 圣诞棉花娃娃桌宠")
        self._tray.activated.connect(self._on_tray_activated)
        self._rebuild_tray_menu()
        self._tray.show()

    def _rebuild_tray_menu(self) -> None:
        if self._tray is None:
            return
        menu = create_styled_menu()

        act_show = QAction("🏠 唤出并回到屏幕中央", menu)
        act_show.triggered.connect(self._summon_to_center)
        menu.addAction(act_show)

        act_todo = QAction("📝 待办事项", menu)
        act_todo.triggered.connect(lambda _c=False: self.open_todo_window())
        menu.addAction(act_todo)

        act_settings = QAction("⚙️ 设置…", menu)
        act_settings.triggered.connect(lambda _c=False: self.open_settings())
        menu.addAction(act_settings)

        act_name = QAction("✏️ 修改称呼和生日", menu)
        act_name.triggered.connect(lambda _c=False: self.show_welcome_dialog(first_time=False))
        menu.addAction(act_name)

        act_help = QAction("ⓘ 她能做什么", menu)
        act_help.triggered.connect(lambda _c=False: self.open_help())
        menu.addAction(act_help)

        act_ach = QAction("🏅 成就徽章", menu)
        act_ach.triggered.connect(lambda _c=False: self.open_achievements())
        menu.addAction(act_ach)

        menu.addMenu(self.build_outfit_menu(menu))
        menu.addMenu(self.build_ui_mode_menu(menu))
        hat_label = self.hat_menu_text()
        if hat_label:
            act_hat = QAction(hat_label, menu)
            act_hat.triggered.connect(self._toggle_hat)
            menu.addAction(act_hat)

        act_snow = QAction("❄️ 下雪吧！", menu)
        act_snow.triggered.connect(self._start_snow)
        menu.addAction(act_snow)

        act_time = QAction("⏰ 报时", menu)
        act_time.triggered.connect(self._announce_time)
        menu.addAction(act_time)

        sound_label = "🔊 音效：开启" if self.sound_enabled else "🔇 音效：静音"
        act_sound = QAction(sound_label, menu)
        act_sound.triggered.connect(self._toggle_sound)
        menu.addAction(act_sound)

        fs_label = "🎬 全屏时自动隐藏：开启" if self.auto_hide_fullscreen else "🎬 全屏时自动隐藏：关闭"
        act_fs = QAction(fs_label, menu)
        act_fs.triggered.connect(self._toggle_auto_hide_fullscreen)
        menu.addAction(act_fs)

        menu.addMenu(self._build_autostart_menu(menu))

        menu.addSeparator()

        act_quit = QAction("🚪 退出桌宠", menu)
        act_quit.triggered.connect(self._quit_app)
        menu.addAction(act_quit)

        self._tray.setContextMenu(menu)
        tip = "Kotone 圣诞棉花娃娃桌宠"
        if getattr(self, "_hotkeys_active", None):
            tip += f"\n{self.hotkey_toggle} 显示/隐藏 · {self.hotkey_todo} 待办"
        self._tray.setToolTip(tip)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._hidden_by_user = False
            self._cancel_fullscreen_hide()
            self.show()
            self.raise_()
            self._trigger_jelly(0.14)

    # -------------------------------------------------------------------------
    # 屏幕工作区与窗口几何同步
    # -------------------------------------------------------------------------

    def _current_work_area(self):
        screen = None
        if hasattr(self, "anchor_x"):
            screen = QGuiApplication.screenAt(QPoint(int(self.anchor_x), int(self.anchor_y - 40)))
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    def _current_screen_full_geom(self):
        screen = QGuiApplication.screenAt(QPoint(int(self.anchor_x), int(self.anchor_y - 40)))
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        return screen.geometry()

    def _update_window_geometry(self) -> None:
        """
        根据当前缩放高度计算足够容纳宽姿势（坐姿披风、拎起双马尾）、
        倾斜摆动、头顶粒子、报时/闲置多行气泡和掉落道具的透明画布窗口，并严格对齐脚底锚点。
        """
        h_ref = self.display_height
        # 为披风/双马尾/倾斜/掉落道具/头顶报时气泡预留充裕的透明留白（全部 alpha=0 穿透点击）
        self._canvas_w = max(320, int(math.ceil(h_ref * 2.00)))
        top_pad = max(92.0, h_ref * 0.56)
        bot_pad = max(22.0, h_ref * 0.14)
        self._canvas_h = int(math.ceil(h_ref + top_pad + bot_pad))
        self._local_anchor_x = self._canvas_w * 0.5
        self._local_anchor_y = self._canvas_h - bot_pad

        win_x = int(round(self.anchor_x - self._local_anchor_x))
        win_y = int(round(self.anchor_y - self._local_anchor_y))
        if self.width() != self._canvas_w or self.height() != self._canvas_h:
            self.setGeometry(win_x, win_y, self._canvas_w, self._canvas_h)
        else:
            self.move(win_x, win_y)

    def _ground(self) -> Tuple[float, float, float]:
        """当前脚下的“地面”：(地面 y, 左边界 x, 右边界 x)。平时是任务栏顶，坐在窗口上时是窗口顶边。"""
        if self.perch_hwnd is not None and self.perch_rect is not None:
            l, t, r, _b = self.perch_rect
            return float(t), float(l), float(r)
        work = self._current_work_area()
        return float(work.y() + work.height()), float(work.x()), float(work.x() + work.width())

    def _perch_margin(self) -> float:
        return max(26.0, self.display_height * 0.20)

    def _clamp_anchor_x(self, x: float) -> float:
        _floor, lo, hi = self._ground()
        margin = self._perch_margin() if self.perch_hwnd is not None else max(48.0, self.display_height * 0.36)
        min_x = lo + margin
        max_x = hi - margin
        if min_x >= max_x:
            return (lo + hi) * 0.5
        return float(max(min_x, min(max_x, x)))

    # -------------------------------------------------------------------------
    # 动作选择与弹性物理辅助
    # -------------------------------------------------------------------------

    def _active_action_key(self) -> str:
        """根据当前状态与临时开心计时器决定显示哪一套动作立绘（眯眼/眨眼时换成闭眼版）。"""
        base = self._base_action_key()
        if self._eyes_closed() and (self.has_hat, base + "_closed") in self.sprites:
            return base + "_closed"
        return base

    def _base_action_key(self) -> str:
        if self.state == STATE_LIFTED:
            return "lifted"
        if self.state == STATE_FALLING and self._thrown:
            return "lifted"   # 被甩飞时手脚乱蹬
        if self.state in (STATE_NAPPING, STATE_SLEEPING):
            return "sleeping"
        if self.state in (STATE_DANCING, STATE_PLAY_YARN, STATE_FIREWORKS, STATE_BUBBLES, STATE_WINDOW_HOP, STATE_MAGIC):
            return "happy"
        if self.happy_timer > 0.0 or self.wiggle_timer > 0.0:
            return "happy"
        if self.state in (STATE_WALK, STATE_WALK_TO_CORNER, STATE_WALK_TO_CENTER):
            return "side"
        if self.state == STATE_SITTING:
            return "sitting"
        if self.state == STATE_CORNER:
            return "back"
        return "idle"

    def _eyes_closed(self) -> bool:
        return self.pat_timer > 0.0 or self.blink_closed > 0.0 or self.doze_timer > 0.0

    def _trigger_jelly(self, intensity: float = 0.18) -> None:
        """触发一次 Q 弹果冻压扁回弹（向下压扁变宽，随后弹簧回弹）。"""
        strength = max(0.06, min(0.30, intensity))
        self.jelly_sx = 1.0 + strength
        self.jelly_sy = 1.0 - strength * 0.92
        self.jelly_vx = 0.0
        self.jelly_vy = 0.0

    def _trigger_happy(self, duration: float = 1.5, hops: int = 0) -> None:
        self.happy_timer = max(self.happy_timer, duration)
        if hops > 0:
            self.jump_queue = max(self.jump_queue, hops)
            if self.jump_offset_y == 0.0 and self.jump_vy == 0.0:
                self._start_next_hop()

    def _start_next_hop(self) -> None:
        if self.jump_queue <= 0:
            return
        self.jump_queue -= 1
        # 与角色缩放成正比的可爱原地小跳
        self.jump_vy = -math.sqrt(2.0 * 1450.0 * (self.display_height * 0.15))
        self.jelly_sx = 0.91
        self.jelly_sy = 1.11

    def _spawn_hearts(self, count: int = 3) -> None:
        """在头顶生成 2~3 颗粉色漂浮小爱心。"""
        sprite = self.sprites[(self.has_hat, self._active_action_key())]
        head_y = -self.display_height * (sprite.rel_height / self.ref_rel_height) * 0.95
        palette = [QColor("#FF6B8B"), QColor("#FF8FAB"), QColor("#FF5C8A")]
        for i in range(count):
            spread = (i - (count - 1) / 2.0) * (self.display_height * 0.16)
            self.particles.append(
                Particle(
                    kind="heart",
                    x=spread + random.uniform(-6.0, 6.0),
                    y=head_y + random.uniform(-6.0, 10.0),
                    vx=random.uniform(-14.0, 14.0),
                    vy=random.uniform(-58.0, -40.0),
                    size=random.uniform(13.0, 18.0) * (self.display_height / 180.0),
                    life=0.0,
                    max_life=random.uniform(1.15, 1.55),
                    phase=random.uniform(0.0, math.tau),
                    rotation=random.uniform(-14.0, 14.0),
                    rot_speed=random.uniform(-20.0, 20.0),
                    color=palette[i % len(palette)],
                )
            )

    def _spawn_golden_stars(self, count: int = 6) -> None:
        """在戴/摘圣诞帽瞬间在头顶四周绽放金色小星星。"""
        head_y = -self.display_height * 0.86
        palette = [QColor("#FFD54F"), QColor("#FFCA28"), QColor("#FFF176"), QColor("#FFB300")]
        for i in range(count):
            angle = math.pi * 0.15 + (math.pi * 0.70) * (i / max(1, count - 1)) + random.uniform(-0.18, 0.18)
            speed = random.uniform(48.0, 92.0) * (self.display_height / 180.0)
            self.particles.append(
                Particle(
                    kind="star",
                    x=math.cos(angle) * (self.display_height * 0.12),
                    y=head_y - math.sin(angle) * (self.display_height * 0.06),
                    vx=math.cos(angle) * speed * (1 if i % 2 == 0 else -1) if count == 1 else math.cos(angle) * speed * 0.9,
                    vy=-abs(math.sin(angle)) * speed - 18.0,
                    size=random.uniform(12.0, 19.0) * (self.display_height / 180.0),
                    life=0.0,
                    max_life=random.uniform(0.75, 1.15),
                    phase=random.uniform(0.0, math.tau),
                    rotation=random.uniform(0.0, 360.0),
                    rot_speed=random.uniform(-160.0, 160.0),
                    color=palette[i % len(palette)],
                )
            )

    # -------------------------------------------------------------------------
    # 60 FPS 主更新循环
    # -------------------------------------------------------------------------

    def _tick(self) -> None:
        raw_dt = self._clock.restart() / 1000.0
        dt = min(0.05, raw_dt)          # 物理动画用：防止卡顿后一帧跳太远
        real_dt = min(2.0, raw_dt)      # 数值衰减/计时用：降帧或隐藏时也按真实时间流逝

        # 饱食度与心情的温和实时自然衰减 + 定期自动存档（隐藏时也照常进行）
        # 速度是最初版本的 1/3：饱食度从满到空约 4 小时，心情约 6~7 小时
        self.hunger = max(0.0, self.hunger - (0.4 / 60.0) * real_dt)
        mood_decay = (0.43 / 60.0) if self.hunger < 25.0 else (0.25 / 60.0)
        self.mood = max(0.0, self.mood - mood_decay * real_dt)
        self._autosave_timer += real_dt
        if self._autosave_timer >= 30.0:
            self._autosave_timer = 0.0
            self._save_state()

        # 每秒检查一次前台是否为全屏程序，是则自动隐藏
        self._fullscreen_check_timer += real_dt
        if self._fullscreen_check_timer >= 1.0:
            self._fullscreen_check_timer = 0.0
            self._update_fullscreen_hide()
        if self._hidden_by_user:
            # 用快捷键藏起来了：只每秒看一眼待办，到点了她会自己出来提醒
            self._set_fps_mode("hidden")
            self._assistant_timer += real_dt
            if self._assistant_timer >= 1.0:
                self._assistant_timer = 0.0
                try:
                    self._check_todos()
                except Exception:
                    log.error("隐藏时检查待办出错:\n%s", traceback.format_exc())
            return
        if self._hidden_for_fullscreen:
            self._set_fps_mode("hidden")
            return

        # 小助手每秒检查一次：签到、待办到点、番茄钟、喝水/久坐（隐藏时不检查，回来后补上）
        self._assistant_timer += real_dt
        if self._assistant_timer >= 1.0:
            self._assistant_timer = 0.0
            self._assistant_tick()

        self.breath_time += dt

        # 平滑滚轮缩放
        if abs(self.display_height - self.target_display_height) > 0.2:
            self.display_height += (self.target_display_height - self.display_height) * min(1.0, dt * 16.0)
            self.anchor_x = self._clamp_anchor_x(self.anchor_x)
            self._update_window_geometry()
        elif self.display_height != self.target_display_height:
            self.display_height = self.target_display_height
            self.anchor_x = self._clamp_anchor_x(self.anchor_x)
            self._update_window_geometry()

        # 开心计时器递减
        if self.happy_timer > 0.0:
            self.happy_timer = max(0.0, self.happy_timer - dt)

        # 果冻阻尼弹簧回弹（刚度 k=210, 阻尼 c=13 -> Q 弹不发散）
        k_spring = 210.0
        c_damp = 13.0
        ax = -k_spring * (self.jelly_sx - 1.0) - c_damp * self.jelly_vx
        ay = -k_spring * (self.jelly_sy - 1.0) - c_damp * self.jelly_vy
        self.jelly_vx += ax * dt
        self.jelly_vy += ay * dt
        self.jelly_sx = float(np.clip(self.jelly_sx + self.jelly_vx * dt, 0.72, 1.32))
        self.jelly_sy = float(np.clip(self.jelly_sy + self.jelly_vy * dt, 0.72, 1.32))

        # 投喂开心原地小跳物理
        if self.jump_offset_y < 0.0 or self.jump_vy < 0.0:
            self.jump_vy += 1450.0 * dt
            self.jump_offset_y += self.jump_vy * dt
            if self.jump_offset_y >= 0.0:
                self.jump_offset_y = 0.0
                self.jump_vy = 0.0
                self._trigger_jelly(0.14)
                if self.jump_queue > 0:
                    self._start_next_hop()

        # 互动计时：眯眼、挠痒、眨眼、打瞌睡、生气、蹭头、探身、跟随鼠标
        self._update_interaction_timers(dt)

        # 更新行为状态机（坐在窗口上时，“地面”就是那个窗口的顶边）
        work = self._current_work_area()
        pos_changed = False
        if self.perch_hwnd is not None and self.state not in (STATE_LIFTED, STATE_FALLING):
            pos_changed = self._update_perch()
        floor_y = self._ground()[0]

        # 独立监测非拖动状态下的误丢松手事件（留 0.15s 缓冲，绝不干扰正常单击）
        if self._left_pressed and self.state != STATE_LIFTED:
            if not is_left_mouse_physically_down():
                self._left_release_grace += dt
                if self._left_release_grace >= 0.15:
                    self._left_pressed = False
                    self._is_dragging = False
                    self._left_release_grace = 0.0
            else:
                self._left_release_grace = 0.0

        if self.state == STATE_LIFTED:
            # 实时校验系统左键是否仍按住：若已松手（即使丢了 mouseReleaseEvent），立刻放手下落防卡住
            if not is_left_mouse_physically_down():
                self._finish_drag()
            else:
                # 兜底同步鼠标位置，快速甩动时也不丢跟手
                cur = QCursor.pos()
                self._sample_drag_velocity(float(cur.x()), float(cur.y()))
                new_ax = cur.x() + self._drag_anchor_offset.x()
                new_ay = cur.y() + self._drag_anchor_offset.y()
                if abs(new_ax - self.anchor_x) > 0.5 or abs(new_ay - self.anchor_y) > 0.5:
                    self.anchor_x = new_ax
                    self.anchor_y = new_ay
                    pos_changed = True

                # 拎起时根据水平拖动速度模拟钟摆惯性摆动，同时推进双脚踢动相位
                drag_boost = min(8.0, abs(self._drag_vx_smooth) * 0.012)
                self.flail_phase += dt * (15.5 + drag_boost)
                target_swing = float(np.clip(-self._drag_vx_smooth * 0.022, -22.0, 22.0))
                swing_acc = 110.0 * (target_swing - self.swing_angle) - 9.5 * self.swing_vel
                self.swing_vel += swing_acc * dt
                self.swing_angle = float(np.clip(self.swing_angle + self.swing_vel * dt, -25.0, 25.0))
                self.tilt_angle = self.swing_angle
                self._drag_vx_smooth *= math.exp(-10.0 * dt)
                self._drag_vy_smooth *= math.exp(-10.0 * dt)

        elif self.state == STATE_FALLING:
            # 自然重力下落；被甩飞时还带着水平速度，撞到屏幕边缘会弹回来
            gravity = 1950.0
            prev_y = self.anchor_y
            self.vy += gravity * dt
            self.anchor_y += self.vy * dt
            if self._thrown or abs(self.vx) > 1.0:
                self.anchor_x += self.vx * dt
                self.vx *= math.exp(-0.35 * dt)
                self.flail_phase += dt * 18.0
                self.tilt_angle = float(np.clip(self.vx * 0.012, -30.0, 30.0))
                self._bounce_off_screen_edges(work)
            else:
                self.tilt_angle *= math.exp(-10.0 * dt)
            self.swing_angle = self.tilt_angle
            stretch = min(0.10, max(0.0, self.vy) / 3800.0)
            self.jelly_sy = max(self.jelly_sy, 1.0 + stretch)
            self.jelly_sx = min(self.jelly_sx, 1.0 - stretch * 0.5)
            pos_changed = True

            # 下落途中经过某个窗口的顶边，就落在窗口上
            landed_on_window = False
            if self.vy > 0.0:
                landed_on_window = self._try_land_on_window(prev_y, self.anchor_y)
                if landed_on_window:
                    floor_y = self._ground()[0]

            if self.anchor_y >= floor_y:
                self.anchor_y = floor_y
                if self._thrown and self.vy > 700.0 and self._bounces < 2:
                    # 甩得太猛：落地再弹起一下
                    self._bounces += 1
                    self.vy = -self.vy * 0.38
                    self.vx *= 0.7
                    self._trigger_jelly(0.22)
                    play_sound_if_exists("squish.wav")
                else:
                    self._land(floor_y)

        elif self.state in (STATE_WALK, STATE_WALK_TO_CORNER, STATE_WALK_TO_CENTER):
            # 若处于临时开心反应中，先暂停脚步等她开心完再继续走
            if self.happy_timer > 0.0 and self.state == STATE_WALK:
                self.tilt_angle *= math.exp(-12.0 * dt)
            else:
                speed_mul = 1.45 if self.state != STATE_WALK else 1.0
                walk_speed = (62.0 * (self.display_height / 180.0)) * speed_mul
                dx = self.walk_target_x - self.anchor_x
                if abs(dx) <= max(3.0, walk_speed * dt):
                    self.anchor_x = self.walk_target_x
                    self.anchor_y = floor_y
                    self.tilt_angle = 0.0
                    pos_changed = True
                    if self.state == STATE_WALK_TO_CORNER:
                        self.state = STATE_CORNER
                        self.corner_mode = True
                        self._trigger_jelly(0.10)
                    elif self.state == STATE_WALK_TO_CENTER:
                        self.state = STATE_IDLE
                        self.corner_mode = False
                        self.idle_wait_timer = random.uniform(3.5, 7.0)
                        self._trigger_jelly(0.12)
                    else:
                        hop, self._pending_hop = self._pending_hop, None
                        if not (hop is not None and self._start_window_hop(hop)):
                            self.state = STATE_IDLE
                            self.idle_wait_timer = random.uniform(4.0, 9.5)
                else:
                    direction = 1.0 if dx > 0 else -1.0
                    self.facing_right = direction > 0
                    self.anchor_x += direction * walk_speed * dt
                    self.anchor_y = floor_y
                    # 企鹅左右 ±6° 摇摆走路
                    self.walk_phase += dt * (8.5 if self.state == STATE_WALK else 10.5)
                    self.tilt_angle = 6.0 * math.sin(self.walk_phase)
                    pos_changed = True

        elif self.state == STATE_WINDOW_HOP:
            pos_changed = self._update_window_hop(dt) or True

        elif self.state == STATE_IDLE:
            # 待机状态保证紧贴任务栏顶部（适配任务栏变化或缩放）
            if abs(self.anchor_y - floor_y) > 1.0:
                self.anchor_y = floor_y
                pos_changed = True
            self.tilt_angle *= math.exp(-12.0 * dt)

            # 自由活动模式下，随机决定下一次散步
            if not self.sit_mode and not self.corner_mode and self.happy_timer <= 0.0 and self.active_prop is None \
                    and not self._grooving:   # 跟着音乐摇摆时不乱跑
                self.idle_wait_timer -= dt
                if self.idle_wait_timer <= 0.0:
                    self._begin_random_walk()

        elif self.state == STATE_DANCING:
            # 转圈圈跳舞：左右摇摆 + 轻快小跳 + 飘音符
            self.dance_timer -= dt
            self.dance_phase += dt * 11.0
            self.tilt_angle = 13.0 * math.sin(self.dance_phase)
            self.jump_offset_y = -abs(math.sin(self.dance_phase * 0.9)) * (self.display_height * 0.12)
            if int((self.dance_phase - dt * 11.0) / 3.8) != int(self.dance_phase / 3.8):
                self._spawn_music_notes(count=2)
            if self.dance_timer <= 0.0:
                self.tilt_angle = 0.0
                self.jump_offset_y = 0.0
                self._trigger_jelly(0.15)
                self.state = STATE_SITTING if self.sit_mode else STATE_IDLE
                play_sound_if_exists("happy.wav")
                self.idle_wait_timer = random.uniform(3.5, 6.5)

        elif self.state == STATE_HIDE_SEEK:
            # 捉迷藏（躲猫猫）：缩成小团消失 -> 闪现到屏幕另一侧 -> 砰地跳出来惊喜亮相
            self.hide_seek_timer += dt
            if self.hide_seek_stage == 0:
                if self.hide_seek_timer >= 0.65:
                    self.hide_seek_stage = 1
                    self.hide_seek_timer = 0.0
            elif self.hide_seek_stage == 1:
                k = min(1.0, self.hide_seek_timer / 0.30)
                self.hide_seek_scale = max(0.02, 1.0 - k)
                self.tilt_angle = 18.0 * k
                if k >= 1.0:
                    self._spawn_golden_stars(count=5)
                    self.anchor_x = self.hide_seek_target_x
                    self.anchor_y = floor_y
                    pos_changed = True
                    self.hide_seek_stage = 2
                    self.hide_seek_timer = 0.0
            elif self.hide_seek_stage == 2:
                self.hide_seek_scale = 0.02
                if self.hide_seek_timer >= 0.45:
                    self.hide_seek_stage = 3
                    self.hide_seek_timer = 0.0
                    self._spawn_golden_stars(count=6)
                    self._spawn_hearts(count=2)
                    self._trigger_happy(duration=2.2, hops=2)
                    self._show_bubble("哇！找到我啦✨", duration=2.4)
                    self._add_stats(mood_delta=20, affection_delta=5)
            else:
                k = min(1.0, self.hide_seek_timer / 0.28)
                self.hide_seek_scale = 0.15 + 0.85 * (1.0 - (1.0 - k) ** 3)
                self.tilt_angle = 0.0
                if k >= 1.0:
                    self.hide_seek_scale = 1.0
                    self.state = STATE_SITTING if self.sit_mode else STATE_IDLE
                    self.idle_wait_timer = random.uniform(3.5, 6.5)

        elif self.state == STATE_PLAY_YARN:
            # 玩毛线球：Kotone 左右来回大跳扑球，每次落地把毛线球拍飞到另一侧！
            hop_duration = 0.72
            self.yarn_hop_progress += dt / hop_duration
            k = min(1.0, self.yarn_hop_progress)
            ease = k * k * (3.0 - 2.0 * k)

            self.anchor_x = self.yarn_hop_start_x + (self.yarn_hop_end_x - self.yarn_hop_start_x) * ease
            self.anchor_y = floor_y
            self.jump_offset_y = -math.sin(k * math.pi) * (self.display_height * 0.24)
            move_dir = 1.0 if self.yarn_hop_end_x >= self.yarn_hop_start_x else -1.0
            self.facing_right = move_dir > 0
            self.tilt_angle = move_dir * 11.5 * math.sin(k * math.pi)
            pos_changed = True

            # 让毛线球在空中被拍向相反方向高高弹飞旋转
            if self.active_prop is not None and self.active_prop.prop_type == "yarn":
                prop = self.active_prop
                ground_y = -self.display_height * 0.13
                ball_span = self.display_height * 0.56
                # 扑向右时球在右前被拍飞向左，扑向左时球在左前被拍飞向右
                ball_start_x = move_dir * (self.display_height * 0.34)
                ball_end_x = -move_dir * ball_span if self.yarn_hop_index < 3 else move_dir * (self.display_height * 0.30)
                prop.x = ball_start_x + (ball_end_x - ball_start_x) * k
                prop.y = ground_y - math.sin(k * math.pi) * (self.display_height * 0.34)
                prop.rotation += (-380.0 if move_dir > 0 else 380.0) * dt

            if self.yarn_hop_progress >= 1.0:
                self.anchor_x = self.yarn_hop_end_x
                self.jump_offset_y = 0.0
                self.tilt_angle = 0.0
                self._trigger_jelly(0.16)
                self._spawn_golden_stars(count=2)
                self.yarn_hop_index += 1
                self.yarn_hop_progress = 0.0

                if self.yarn_hop_index == 2:
                    self._show_bubble("嘿咻！左边也扑一下🧶", 1.5)
                elif self.yarn_hop_index == 3:
                    self._show_bubble("呀哈哈！抓到毛线球啦♪", 1.8)

                if self.yarn_hop_index >= 4:
                    # 4 次左右扑跳完成：开心收尾并奖励心情与好感
                    self.state = STATE_SITTING if self.sit_mode else STATE_IDLE
                    self.idle_wait_timer = random.uniform(3.5, 6.5)
                    if self.active_prop is not None and self.active_prop.prop_type == "yarn":
                        self.active_prop.y = -self.display_height * 0.13
                        self.active_prop.phase = "stay"
                        self.active_prop.phase_timer = 0.0
                        self.active_prop.max_stay = 1.6
                    self._trigger_happy(duration=2.0, hops=1)
                    self._spawn_hearts(count=3)
                    self._add_stats(hunger_delta=-4, mood_delta=22, affection_delta=5)
                    play_sound_if_exists("happy.wav")
                else:
                    # 规划下一次左右跳跃的目标位置（右 -> 左 -> 右 -> 回到原点）
                    hop_dist = self.display_height * 0.50
                    offsets = [hop_dist, -hop_dist, hop_dist * 0.85, 0.0]
                    self.yarn_hop_start_x = self.anchor_x
                    self.yarn_hop_end_x = self._clamp_anchor_x(self.yarn_origin_x + offsets[self.yarn_hop_index])

        elif self.state == STATE_FIREWORKS:
            # 放圣诞烟花：头顶绽放 3 朵彩色圣诞烟花，Kotone 兴奋欢呼小跳！
            self.play_timer += dt
            t = self.play_timer
            self.tilt_angle = 5.0 * math.sin(t * 7.0)
            palettes = [
                [QColor("#FF5252"), QColor("#FFD740"), QColor("#FFF59D")],
                [QColor("#FF80AB"), QColor("#40C4FF"), QColor("#FFFFFF")],
                [QColor("#69F0AE"), QColor("#FFD740"), QColor("#FF5252")],
            ]
            burst_times = [(0.15, -0.32, -1.16), (1.05, 0.34, -1.22), (1.95, 0.0, -1.26)]
            end_t, last_step = 3.2, 2
            if self._fireworks_deluxe:
                # 豪华烟花：六连发，更密更高
                burst_times = [(0.15, -0.32, -1.16), (0.75, 0.34, -1.22), (1.35, 0.0, -1.30),
                               (1.95, -0.40, -1.10), (2.45, 0.40, -1.14), (3.05, 0.0, -1.34)]
                palettes = palettes * 2
                end_t, last_step = 4.4, 5
            if self.play_step < len(burst_times) and t >= burst_times[self.play_step][0]:
                _, bx_r, by_r = burst_times[self.play_step]
                self._spawn_firework_burst(
                    bx_r * self.display_height,
                    by_r * self.display_height,
                    palettes[self.play_step],
                )
                if self._fireworks_deluxe and self.play_step == last_step:
                    self._spawn_firework_burst(-0.25 * self.display_height, -1.05 * self.display_height, palettes[0])
                    self._spawn_firework_burst(0.25 * self.display_height, -1.05 * self.display_height, palettes[1])
                    self._spawn_golden_stars(count=10)
                self._trigger_jelly(0.14)
                if self.play_step == 0:
                    first = "豪华烟花，发射！🎇" if self._fireworks_deluxe else self._fireworks_first_line
                    self._show_bubble(first, 2.0)
                    self._fireworks_first_line = "哇！圣诞烟花好漂亮🎆"
                elif self.play_step == last_step:
                    self._show_bubble("和你一起看烟花好幸福♡", 2.2)
                    self._trigger_happy(duration=2.0, hops=1)
                self.play_step += 1
            if t >= end_t:
                self.tilt_angle = 0.0
                self.state = STATE_SITTING if self.sit_mode else STATE_IDLE
                deluxe, self._fireworks_deluxe = self._fireworks_deluxe, False
                self._add_stats(mood_delta=32 if deluxe else 24, affection_delta=7 if deluxe else 5)
                play_sound_if_exists("happy.wav")
                self.idle_wait_timer = random.uniform(3.5, 6.5)

        elif self.state == STATE_GACHA:
            # 扭蛋机表演：站在原地看，跳起来时朝扭蛋机那边扑一下
            if abs(self.anchor_y - floor_y) > 0.5:
                self.anchor_y = floor_y
                pos_changed = True
            if self.jump_offset_y < 0.0 and self._gacha_lunge:
                target = self._gacha_side * 14.0
                self.tilt_angle += (target - self.tilt_angle) * min(1.0, dt * 14.0)
                lunge = self._gacha_side * self.display_height * 0.10 * min(1.0, -self.jump_offset_y / (self.display_height * 0.25))
                new_x = self._gacha_base_x + lunge
                if abs(new_x - self.anchor_x) > 0.1:
                    self.anchor_x = new_x
                    pos_changed = True
            else:
                if self.jump_offset_y >= 0.0:
                    self._gacha_lunge = False
                self.tilt_angle *= math.exp(-10.0 * dt)
                if abs(self.anchor_x - self._gacha_base_x) > 0.1:
                    self.anchor_x += (self._gacha_base_x - self.anchor_x) * min(1.0, dt * 10.0)
                    pos_changed = True

        elif self.state == STATE_MAGIC:
            # 魔法棒：转着圈挥棒，头顶不停落下星星雨
            self.play_timer += dt
            t = self.play_timer
            self.tilt_angle = 9.0 * math.sin(t * 8.0)
            if self.play_step < 8 and t >= 0.1 + self.play_step * 0.38:
                self._spawn_golden_stars(count=5)
                self._spawn_star_rain(count=4)
                self._trigger_jelly(0.08)
                if self.play_step == 0:
                    self._show_bubble("变变变~星星雨来啦🪄", 1.8)
                elif self.play_step == 5:
                    self._show_bubble("许个愿吧✨", 1.6)
                self.play_step += 1
            if t >= 3.6:
                self.tilt_angle = 0.0
                self.state = STATE_SITTING if self.sit_mode else STATE_IDLE
                self._add_stats(mood_delta=22, affection_delta=5)
                play_sound_if_exists("happy.wav")
                self.idle_wait_timer = random.uniform(3.5, 6.5)

        elif self.state == STATE_BUBBLES:
            # 吹泡泡：嘴边接连吹出晶莹彩虹泡泡，Kotone 轻晃欢笑！
            self.play_timer += dt
            t = self.play_timer
            self.tilt_angle = 6.5 * math.sin(t * 6.0)
            if self.play_step < 4 and t >= 0.15 + self.play_step * 0.72:
                self._spawn_soap_bubbles(count=4)
                self._trigger_jelly(0.09)
                if self.play_step == 0:
                    self._show_bubble("呼——吹泡泡啦🫧", 1.8)
                elif self.play_step == 2:
                    self._show_bubble("亮晶晶的彩虹泡泡♪", 1.8)
                self.play_step += 1
            if t >= 3.4:
                self.tilt_angle = 0.0
                self.state = STATE_SITTING if self.sit_mode else STATE_IDLE
                self._add_stats(mood_delta=18, affection_delta=4)
                play_sound_if_exists("happy.wav")
                self.idle_wait_timer = random.uniform(3.5, 6.5)

        elif self.state == STATE_NAPPING:
            # 小憩午睡：乖乖盘坐深呼吸，头顶缓缓飘出 Zzz，5 秒后伸懒腰元气醒来！
            self.play_timer += dt
            t = self.play_timer
            self.tilt_angle = 3.2 * math.sin(t * 1.6)
            if self.play_step < 5 and t >= 0.35 + self.play_step * 0.95:
                self._spawn_zzz()
                self.play_step += 1
            if t >= 5.0:
                self.tilt_angle = 0.0
                self.state = STATE_SITTING if self.sit_mode else STATE_IDLE
                self._trigger_happy(duration=1.8, hops=1)
                self._trigger_jelly(0.16)
                self._show_bubble("睡得好香呀！元气满满☀️", 2.4)
                self._add_stats(hunger_delta=-2, mood_delta=16, affection_delta=4)
                play_sound_if_exists("happy.wav")
                self.idle_wait_timer = random.uniform(4.0, 7.0)

        elif self.state == STATE_SLEEPING:
            # 你离开太久她自己睡着了：慢慢呼吸摇晃、头顶冒 Zzz，等你回来（动鼠标/键盘）就醒
            if abs(self.anchor_y - floor_y) > 1.0:
                self.anchor_y = floor_y
                pos_changed = True
            self.play_timer += dt
            self.tilt_angle = 2.5 * math.sin(self.breath_time * 1.3)
            if self.play_timer >= 2.4:
                self.play_timer = 0.0
                self._spawn_zzz()

        elif self.state in (STATE_SITTING, STATE_CORNER):
            if abs(self.anchor_y - floor_y) > 1.0:
                self.anchor_y = floor_y
                pos_changed = True
            self.tilt_angle *= math.exp(-12.0 * dt)

        # 听歌律动：电脑在放歌时跟着节奏摇摆、踩点
        try:
            self._update_groove(dt)
        except Exception:
            log.error("听歌律动出错:\n%s", traceback.format_exc())
            self.music_groove = False
            self._grooving = False

        # 更新粒子（爱心 / 金星）
        self._update_particles(dt)

        # 更新掉落道具
        self._update_prop(dt)

        # 闲置随机对话（待机 / 乖乖坐好 / 面壁时偶尔冒泡聊天，随好感度解锁不同台词）
        if (
            self.state in (STATE_IDLE, STATE_SITTING, STATE_CORNER)
            and self.active_prop is None
            and self.speech_bubble is None
            and self.happy_timer <= 0.0
            and self.pomo_phase != "focus"   # 番茄钟专注时安安静静不打扰
            and self.chatter_level != "off"
            and not self._in_quiet_hours()   # 勿扰时段不主动说话
        ):
            self.chatter_timer -= dt
            if self.chatter_timer <= 0.0:
                todo_hint = self._upcoming_todo_hint()
                special = self._birthday_lines() * 2 + self._name_chatter_lines()
                if self.omikuji_today() is None:
                    special.append("今天的运势还没抽哦~\n右键我「🎋 今日运势」")
                special = [s for s in special if s != self._last_chatter_text]
                if todo_hint and random.random() < 0.35:
                    msg = todo_hint
                elif special and random.random() < 0.25:
                    msg = random.choice(special)   # 偶尔叫你的名字 / 生日祝福
                else:
                    msg = pick_idle_chatter(
                        self.sit_mode,
                        self.corner_mode,
                        self.has_hat,
                        self._last_chatter_text,
                        hunger=self.hunger,
                        mood=self.mood,
                        affection=self.affection,
                        outfit=self.outfit,
                    )
                self._last_chatter_text = msg
                self._show_bubble(msg, duration=3.6)
                self._trigger_jelly(0.07)
                self.chatter_timer = self._next_chatter_delay()

        if pos_changed:
            self._update_window_geometry()

        self.update()
        self._set_fps_mode("fast" if self._is_animating() else "idle")

    # -------------------------------------------------------------------------
    # 空闲降帧与全屏自动隐藏
    # -------------------------------------------------------------------------

    def _is_animating(self) -> bool:
        """是否有需要 60 FPS 才流畅的动作；只剩呼吸起伏时用低帧率即可。"""
        if self.state == STATE_SLEEPING:
            # 睡着时只有慢悠悠的 Zzz，低帧率就够了
            return self._left_pressed or self.speech_bubble is not None or any(p.kind != "zzz" for p in self.particles)
        if self.state not in (STATE_IDLE, STATE_SITTING, STATE_CORNER):
            return True
        if self._grooving:
            return True
        if self._left_pressed or self.particles or self.active_prop is not None or self.speech_bubble is not None:
            return True
        if self.pat_timer > 0.0 or self.wiggle_timer > 0.0 or self.doze_timer > 0.0 or self._rubbing:
            return True
        # 朝鼠标探身是很慢很小的动作，低帧率就够了，不因为鼠标在旁边晃就切回 60 FPS
        if self.happy_timer > 0.0 or self.jump_queue > 0 or self.jump_offset_y != 0.0 or self.jump_vy != 0.0:
            return True
        if abs(self.jelly_sx - 1.0) > 0.003 or abs(self.jelly_sy - 1.0) > 0.003:
            return True
        if abs(self.jelly_vx) > 0.02 or abs(self.jelly_vy) > 0.02:
            return True
        if abs(self.tilt_angle) > 0.05 or self.hide_seek_scale != 1.0:
            return True
        if abs(self.display_height - self.target_display_height) > 0.01:
            return True
        return False

    def _set_fps_mode(self, mode: str) -> None:
        if mode == self._fps_mode:
            return
        self._fps_mode = mode
        interval = {
            "fast": TICK_INTERVAL_FAST_MS,
            "idle": TICK_INTERVAL_IDLE_MS,
            "hidden": TICK_INTERVAL_HIDDEN_MS,
        }[mode]
        self._timer.setInterval(interval)

    def _update_fullscreen_hide(self) -> None:
        """前台是全屏程序且与桌宠在同一块屏幕上时自动隐藏，退出全屏后自动回来。"""
        if self._hidden_by_user:
            return   # 用快捷键藏起来的，不由全屏检测来叫出来
        if IS_LINUX:
            self._update_fullscreen_hide_linux()
            return
        fs_mon = foreground_fullscreen_monitor() if self.auto_hide_fullscreen else None

        # 用户在全屏时手动唤出了她：直到全屏连续结束 5 秒前都不再自动隐藏
        if self._fullscreen_override:
            if fs_mon is None:
                self._fullscreen_clear_count += 1
                if self._fullscreen_clear_count >= 5:
                    self._fullscreen_override = False
            else:
                self._fullscreen_clear_count = 0
            fs_mon = None

        should_hide = False
        if fs_mon is not None and self.state != STATE_LIFTED and not self._left_pressed:
            my_mon = monitor_of_window(int(self.winId()))
            should_hide = my_mon is None or my_mon == fs_mon

        if should_hide and not self._hidden_for_fullscreen:
            self._hidden_for_fullscreen = True
            log.info("检测到全屏程序，自动隐藏")
            if self._grooving:
                self._stop_groove()
            stop_sound()
            self.hide()
            if self._status_card is not None and self._status_card.isVisible():
                self._status_card.hide()
            if self.snow_overlay is not None:
                # 让下雪层在它自己的下一帧正常结束（停计时器、回调、释放），避免残留
                self.snow_overlay._elapsed_sec = self.snow_overlay.DURATION_SEC
        elif not should_hide and self._hidden_for_fullscreen:
            self._hidden_for_fullscreen = False
            log.info("全屏结束，重新出现")
            self.show()
            self._set_fps_mode("fast")

    def _update_fullscreen_hide_linux(self) -> None:
        """Linux 版全屏自动隐藏：比较前台全屏窗口矩形与桌宠窗口是否相交。"""
        fs_rect = foreground_fullscreen_rect() if self.auto_hide_fullscreen else None
        if self._fullscreen_override:
            if fs_rect is None:
                self._fullscreen_clear_count += 1
                if self._fullscreen_clear_count >= 5:
                    self._fullscreen_override = False
            else:
                self._fullscreen_clear_count = 0
            fs_rect = None
        should_hide = False
        if fs_rect is not None and self.state != STATE_LIFTED and not self._left_pressed:
            fl, ft, fr, fb = fs_rect
            pl, pt, pr, pb = (float(self.x()), float(self.y()),
                              float(self.x() + self.width()), float(self.y() + self.height()))
            overlap_x = min(fr, pr) - max(fl, pl)
            overlap_y = min(fb, pb) - max(ft, pt)
            should_hide = overlap_x > 0 and overlap_y > 0

        if should_hide and not self._hidden_for_fullscreen:
            self._hidden_for_fullscreen = True
            log.info("检测到全屏程序，自动隐藏")
            if self._grooving:
                self._stop_groove()
            stop_sound()
            self.hide()
            if self._status_card is not None and self._status_card.isVisible():
                self._status_card.hide()
            if self.snow_overlay is not None:
                self.snow_overlay._elapsed_sec = self.snow_overlay.DURATION_SEC
        elif not should_hide and self._hidden_for_fullscreen:
            self._hidden_for_fullscreen = False
            log.info("全屏结束，重新出现")
            self.show()
            self._set_fps_mode("fast")

    def _cancel_fullscreen_hide(self) -> None:
        """托盘点击 / 再次双击 exe 等手动唤出时调用：暂时不再被全屏自动隐藏。"""
        if self._hidden_for_fullscreen or (foreground_fullscreen_rect() is not None if IS_LINUX
                                           else foreground_fullscreen_monitor() is not None):
            self._fullscreen_override = True
            self._fullscreen_clear_count = 0
        self._hidden_for_fullscreen = False
        self._set_fps_mode("fast")

    def _toggle_auto_hide_fullscreen(self) -> None:
        self.auto_hide_fullscreen = not self.auto_hide_fullscreen
        if not self.auto_hide_fullscreen and self._hidden_for_fullscreen:
            self._hidden_for_fullscreen = False
            self.show()
            self._set_fps_mode("fast")
        self._save_state()
        self._rebuild_tray_menu()
        self._show_bubble(
            "看视频/玩游戏全屏时我会自动躲起来哦♪" if self.auto_hide_fullscreen else "全屏时我也会一直陪着你♡",
            duration=2.6,
        )

    def on_another_instance_started(self) -> None:
        """有人又双击了一次程序：不再开第二个桌宠，而是把现在这只叫到屏幕中央。"""
        log.info("检测到重复启动，唤出已有桌宠")
        self._summon_to_center()
        self._show_bubble("我已经在这里啦~不用再叫一个我哦♡", duration=3.0)

    # -------------------------------------------------------------------------
    # 小助手：每日签到 / 待办提醒 / 番茄钟 / 喝水久坐提醒 / 开机自启动
    # -------------------------------------------------------------------------

    def _assistant_tick(self) -> None:
        for check in (self._check_sleep, self._check_birthday, self._check_daily_checkin, self._check_todos,
                      self._check_pomodoro, self._check_health_reminders, self._check_time_and_night,
                      self._check_quest_notify, self._check_ai_proactive, self._check_outfit_season,
                      self._check_ui_mode, self._check_weather):
            try:
                check()
            except Exception:
                log.error("小助手检查出错:\n%s", traceback.format_exc())

    def _pet_can_talk(self) -> bool:
        """当前是否适合冒一句提醒（没在说话、没被拎着、没在玩游戏）。"""
        return (
            self.speech_bubble is None
            and self.active_prop is None
            and self.state in (STATE_IDLE, STATE_SITTING, STATE_CORNER, STATE_WALK)
        )

    def _popup_pos(self, w: int, h: int) -> Tuple[int, int]:
        """弹窗优先放在桌宠左上方，靠边时翻到右上方，并保证不出屏幕。"""
        work = self._current_work_area()
        px = int(self.anchor_x - self.display_height * 0.45 - w)
        if px < work.x() + 12:
            px = int(self.anchor_x + self.display_height * 0.45)
        px = max(work.x() + 10, min(work.x() + work.width() - w - 10, px))
        py = int(self.anchor_y - h - 18)
        py = max(work.y() + 10, min(work.y() + work.height() - h - 10, py))
        return px, py

    # --- 称呼 / 生日 / 勿扰时段 / 闲聊频率 ---

    def _name_prefix(self) -> str:
        """有称呼时返回“小明，”，用来放在提醒和问候前面。"""
        return f"{self.user_name}，" if self.user_name else ""

    def _you(self) -> str:
        return self.user_name or "你"

    def _name_chatter_lines(self) -> List[str]:
        n = self.user_name
        if not n:
            return []
        return [
            f"{n}，今天也辛苦啦♡",
            f"最喜欢{n}啦！",
            f"{n}在忙什么呀？偷偷看一眼👀",
            f"有{n}在，桌面都变暖和了✨",
            f"{n}要记得休息眼睛哦~",
        ]

    def _name_click_lines(self) -> List[str]:
        n = self.user_name
        if not n:
            return []
        return [f"嘿嘿，{n}来摸我啦~", f"{n}的手暖暖的♡", f"是{n}呀！我在呢♪"]

    def _birthday_lines(self) -> List[str]:
        if not is_birthday(self.birthday, datetime.date.today()):
            return []
        return [f"今天是{self._you()}的生日！生日快乐🎂", "要记得许个愿哦✨", "生日这天要开开心心的♡"]

    def _in_quiet_hours(self, now: Optional[datetime.datetime] = None) -> bool:
        """是否在勿扰时段内（支持跨午夜，比如 22:00 到 08:00）。"""
        if not self.quiet_enabled:
            return False
        try:
            sh, sm = (int(v) for v in self.quiet_start.split(":"))
            eh, em = (int(v) for v in self.quiet_end.split(":"))
        except ValueError:
            return False
        now = now or datetime.datetime.now()
        start, end, cur = sh * 60 + sm, eh * 60 + em, now.hour * 60 + now.minute
        if start == end:
            return False
        if start < end:
            return start <= cur < end
        return cur >= start or cur < end

    def _next_chatter_delay(self) -> float:
        rng = next((c[2] for c in CHATTER_LEVELS if c[1] == self.chatter_level), (11.0, 20.0))
        return random.uniform(*rng) if rng else 9999.0

    def _check_birthday(self) -> None:
        today = datetime.date.today()
        if not is_birthday(self.birthday, today) or self.birthday_celebrated_year == today.year:
            return
        if not self.name_asked or self._dialog_open() or not self._pet_can_talk() or user_idle_seconds() > 60:
            return
        self.birthday_celebrated_year = today.year
        self._bump("birthdays")
        self._show_bubble(f"🎂 {self._name_prefix()}生日快乐！！\n今天是属于你的日子，\n愿你每天都开开心心♡", duration=6.5)
        self._add_stats(mood_delta=20, affection_delta=20)
        self._trigger_happy(duration=3.0, hops=3)
        self._spawn_hearts(count=5)
        self._spawn_golden_stars(count=10)
        play_sound_if_exists("bell.wav")
        log.info("生日惊喜")

        def _fireworks() -> None:
            if not self._hidden_for_fullscreen and self.state in (STATE_IDLE, STATE_SITTING, STATE_WALK):
                self._fireworks_first_line = "生日烟花放起来🎆"
                self._play_fireworks()

        def _cake() -> None:
            if not self._hidden_for_fullscreen and self.active_prop is None and self.state in (STATE_IDLE, STATE_SITTING):
                self._give_prop("cake")
                self._show_bubble("给你准备了生日蛋糕🍰\n…我可以也吃一口吗？", duration=3.5)

        QTimer.singleShot(7000, _fireworks)
        QTimer.singleShot(11500, _cake)

    # --- 首次见面 / 改称呼 ---

    def _dialog_open(self) -> bool:
        return self._welcome_dialog is not None and self._welcome_dialog.isVisible()

    def show_welcome_dialog(self, first_time: bool = False) -> None:
        if self._dialog_open():
            self._welcome_dialog.raise_()
            self._welcome_dialog.activateWindow()
            return
        self._welcome_dialog = WelcomeDialog(
            self.sprites[(True, "idle")].pixmap, self.user_name, self.birthday, first_time,
            on_save=self._on_welcome_saved, on_later=self._on_welcome_later,
        )
        dlg = self._welcome_dialog
        dlg.adjustSize()
        dlg.open_at(*self._popup_pos(dlg.width(), dlg.height()))
        if first_time:
            self._trigger_happy(duration=1.6, hops=1)
            self._spawn_hearts(count=2)

    def _show_help_hint_once(self) -> None:
        """第一次见面后提一句：右键菜单角落的小 ⓘ 可以看她会什么。"""
        QTimer.singleShot(4500, lambda: self._show_bubble(
            "对了！右键我，菜单右上角有个小 ⓘ，\n点开就能看到我会做的所有事哦♪", duration=5.0))

    def _on_welcome_saved(self, name: str, birthday: str) -> None:
        if not self.name_asked:
            self._show_help_hint_once()
        changed_birthday = birthday != self.birthday
        self.user_name = name
        self.birthday = birthday
        self.name_asked = True
        if changed_birthday and birthday and self.birthday_celebrated_year == datetime.date.today().year \
                and not is_birthday(birthday, datetime.date.today()):
            self.birthday_celebrated_year = 0
        self._save_state()
        self._trigger_happy(duration=1.8, hops=1)
        self._spawn_hearts(count=3)
        extra = "\n生日我也记住啦🎂" if birthday else ""
        self._show_bubble(f"好哒！以后就叫你「{name}」啦♡{extra}", duration=3.4)
        play_sound_if_exists("happy.wav")
        log.info("设置了称呼%s", "和生日" if birthday else "")

    def _on_welcome_later(self) -> None:
        if not self.name_asked:
            self.name_asked = True
            self._save_state()
            self._show_bubble("好~想好了随时右键「✏️ 修改称呼」告诉我哦", duration=3.0)
            self._show_help_hint_once()

    # --- ⚙️ 设置面板 ---

    def get_settings(self) -> dict:
        return {
            "user_name": self.user_name,
            "birthday": self.birthday,
            "pomo_focus_min": self.POMO_FOCUS_MIN,
            "pomo_break_min": self.POMO_BREAK_MIN,
            "water_interval_min": self.water_interval_min,
            "sit_interval_min": self.sit_interval_min,
            "quiet_enabled": self.quiet_enabled,
            "quiet_start": self.quiet_start,
            "quiet_end": self.quiet_end,
            "chatter_level": self.chatter_level,
            "hotkeys_enabled": self.hotkeys_enabled,
            "hotkey_toggle": self.hotkey_toggle,
            "hotkey_todo": self.hotkey_todo,
            "auto_hide_fullscreen": self.auto_hide_fullscreen,
            "autostart": read_autostart_value() is not None,
        }

    def apply_settings(self, v: dict) -> List[str]:
        """保存设置面板的修改，返回没能生效的项目说明（例如快捷键被占用）。"""
        problems: List[str] = []
        name_changed = v["user_name"] != self.user_name
        self.user_name = v["user_name"]
        if self.user_name:
            self.name_asked = True
        self.birthday = v["birthday"]
        self.POMO_FOCUS_MIN = int(v["pomo_focus_min"])
        self.POMO_BREAK_MIN = int(v["pomo_break_min"])
        now = time.time()
        if v["water_interval_min"] != self.water_interval_min:
            self.water_interval_min = int(v["water_interval_min"])
            self.next_water_ts = now + max(1, self.water_interval_min) * 60
        if v["sit_interval_min"] != self.sit_interval_min:
            self.sit_interval_min = int(v["sit_interval_min"])
            self.next_sit_ts = now + max(1, self.sit_interval_min) * 60
        self.quiet_enabled = bool(v["quiet_enabled"])
        self.quiet_start, self.quiet_end = v["quiet_start"], v["quiet_end"]
        if v["chatter_level"] != self.chatter_level:
            self.chatter_level = v["chatter_level"]
            self.chatter_timer = self._next_chatter_delay()
        if bool(v["auto_hide_fullscreen"]) != self.auto_hide_fullscreen:
            self.auto_hide_fullscreen = bool(v["auto_hide_fullscreen"])
            if not self.auto_hide_fullscreen and self._hidden_for_fullscreen:
                self._hidden_for_fullscreen = False
                self.show()
        if bool(v["autostart"]) != (read_autostart_value() is not None):
            if not set_autostart(bool(v["autostart"])):
                problems.append("开机自启动设置失败（详情见 kotone.log）")
        self.hotkeys_enabled = bool(v["hotkeys_enabled"])
        self.hotkey_toggle = v["hotkey_toggle"] or DEFAULT_HOTKEY_TOGGLE
        self.hotkey_todo = v["hotkey_todo"] or DEFAULT_HOTKEY_TODO
        problems += self.apply_hotkeys()
        self._save_state()
        self._rebuild_tray_menu()
        msg = "设置保存好啦♪"
        if name_changed and self.user_name:
            msg = f"好哒！以后就叫你「{self.user_name}」啦♡"
        self._show_bubble(msg, duration=2.6)
        self._trigger_jelly(0.14)
        log.info("设置已保存%s", "（有问题：" + "；".join(problems) + "）" if problems else "")
        return problems

    def open_settings(self) -> None:
        if self._settings_window is not None and self._settings_window.isVisible():
            self._settings_window.raise_()
            self._settings_window.activateWindow()
            return
        self._settings_window = SettingsWindow(self.sprites[(True, "idle")].pixmap, self.get_settings(), self.apply_settings)
        win = self._settings_window
        win.adjustSize()
        win.open_at(*self._popup_pos(win.width(), win.height()))

    # --- ⌨️ 全局快捷键 ---

    def apply_hotkeys(self) -> List[str]:
        """按当前设置（重新）注册快捷键，返回注册失败的说明。"""
        hwnd = int(self.winId())
        for hid in (HOTKEY_ID_TOGGLE, HOTKEY_ID_TODO):
            unregister_hotkey(hwnd, hid)
        self._hotkeys_active = []
        if not self.hotkeys_enabled:
            return []
        problems = []
        for hid, seq, label in ((HOTKEY_ID_TOGGLE, self.hotkey_toggle, "显示/隐藏"),
                                (HOTKEY_ID_TODO, self.hotkey_todo, "打开待办")):
            if register_hotkey(hwnd, hid, seq):
                self._hotkeys_active.append(seq)
            else:
                hint = "被别的程序占用了" if not IS_LINUX else "注册失败（请检查组合键是否带 Ctrl / Alt，且为字母、数字或 F1~F24）"
                problems.append(f"“{label}”的快捷键 {seq} {hint}，换一个试试")
        log.info("快捷键：已注册 %s；失败 %d 个", self._hotkeys_active, len(problems))
        return problems

    def _on_hotkey(self, hotkey_id: int) -> None:
        # 在 Qt 事件循环里由主线程定时器统一处理，这里只做防御：主线程外运行就直接忽略并记日志
        if threading.current_thread() is not threading.main_thread():
            log.warning("忽略非主线程的热键回调（线程=%s）", threading.current_thread().name)
            return
        if hotkey_id == HOTKEY_ID_TOGGLE:
            self.toggle_visibility_by_user()
        elif hotkey_id == HOTKEY_ID_TODO:
            if self._hidden_by_user:
                self.toggle_visibility_by_user()
            self.open_todo_window()

    def toggle_visibility_by_user(self) -> None:
        """快捷键藏起来 / 叫出来。藏起来时如果有待办到点，她会自己出来提醒。"""
        if self._hidden_by_user or not self.isVisible():
            self._hidden_by_user = False
            self._cancel_fullscreen_hide()
            self.show()
            self.raise_()
            self._trigger_jelly(0.18)
            self._spawn_golden_stars(count=4)
            self._show_bubble(f"{self._name_prefix()}我回来啦~", duration=2.0)
            log.info("快捷键：叫出桌宠")
        else:
            self._hidden_by_user = True
            if self._grooving:
                self._stop_groove()
            stop_sound()
            self.hide()
            if self._status_card is not None and self._status_card.isVisible():
                self._status_card.hide()
            log.info("快捷键：藏起桌宠")

    # --- 🏅 成就徽章 / 📈 每周小结 ---

    def _today_daily(self) -> Dict[str, float]:
        key = datetime.date.today().isoformat()
        day = self.daily.get(key)
        if day is None:
            day = self.daily[key] = {}
            # 只保留最近 70 天的每日记录
            cutoff = (datetime.date.today() - datetime.timedelta(days=70)).isoformat()
            for k in [k for k in self.daily if k < cutoff]:
                del self.daily[k]
        return day

    def _bump(self, key: str, n: float = 1, sub: Optional[str] = None, daily_key: Optional[str] = None) -> None:
        """统计计数 +n（同时记到今天），然后看看有没有新成就解锁。"""
        if sub is not None:
            bucket = self.stats.setdefault(key, {})
            bucket[sub] = bucket.get(sub, 0) + n
        else:
            self.stats[key] = self.stats.get(key, 0) + n
        dk = daily_key or (key if key in DAILY_KEYS else None)
        if dk:
            day = self._today_daily()
            day[dk] = day.get(dk, 0) + n
        self._check_achievements()

    def _check_achievements(self) -> None:
        if self._checking_ach:
            return
        self._checking_ach = True
        try:
            for a in ACHIEVEMENTS:
                if a.id in self.achievements:
                    continue
                try:
                    if a.value(self) >= a.goal:
                        self._unlock_achievement(a)
                except Exception:
                    log.warning("成就 %s 检查出错", a.id)
        finally:
            self._checking_ach = False
        # 这一轮全部检查完再弹卡片：同时解锁很多个时能合成一张
        if self._toast_queue and not self._hidden_for_fullscreen and not self._hidden_by_user:
            self._show_next_toast()

    def _unlock_achievement(self, a: Achievement) -> None:
        self.achievements[a.id] = datetime.date.today().isoformat()
        day = self._today_daily()
        day["achievements"] = day.get("achievements", 0) + 1
        self._toast_queue.append(a.id)
        self._add_stats(affection_delta=8 if a.hidden else 3, show_popup=False)
        log.info("解锁成就：%s%s", a.name, "（隐藏）" if a.hidden else "")
        self._earn_coins(COIN_ACH_HIDDEN if a.hidden else COIN_ACH, f"成就 {a.id}", popup=False)

    def _show_next_toast(self) -> None:
        if not self._toast_queue:
            return
        if self._ach_toast is not None and self._ach_toast.isVisible():
            return
        if self._ach_toast is None:
            self._ach_toast = AchievementToast(self.open_achievements)
        if len(self._toast_queue) > 3:
            # 一口气解锁太多（比如更新后第一次打开），合成一张卡片
            n = len(self._toast_queue)
            self._toast_queue.clear()
            self._ach_toast.show_text("🏅", "🏅 一口气解锁了好多成就！", f"{n} 个新成就",
                                      "点这里去徽章墙看看吧♪", self._toast_pos, ms=6000)
        else:
            a = ACHIEVEMENT_BY_ID[self._toast_queue.pop(0)]
            head = "🌟 发现隐藏成就！" if a.hidden else "🏅 解锁成就！"
            self._ach_toast.show_text(a.icon, head, a.name, a.desc + "　（点我看徽章墙）", self._toast_pos)
        self._trigger_happy(duration=1.4, hops=1) if self.state in (STATE_IDLE, STATE_SITTING) else None
        self._spawn_golden_stars(count=6)
        play_sound_if_exists("bell.wav")

    def _toast_pos(self, w: int, h: int) -> Tuple[int, int]:
        # 放在桌宠头顶上方，避开左边的提醒卡片 / 状态卡片
        work = self._current_work_area()
        x = int(self.anchor_x - w / 2)
        y = int(self.anchor_y - self.display_height * 1.25 - h)
        x = max(work.x() + 10, min(work.x() + work.width() - w - 10, x))
        y = max(work.y() + 10, y)
        return x, y

    def _check_time_and_night(self) -> None:
        """每秒：人在电脑前就累计“一起度过的时间”；凌晨 2~4 点还在 → 夜猫子。"""
        now = time.time()
        dt = min(2.0, max(0.0, now - self._last_time_track))
        self._last_time_track = now
        idle = user_idle_seconds()
        if self.state != STATE_SLEEPING and idle < 300:
            self._minutes_accum += dt / 60.0
        if self._minutes_accum >= 1.0:
            n, self._minutes_accum = self._minutes_accum, 0.0
            self._bump("minutes", n)
        today = datetime.date.today().isoformat()
        if 2 <= datetime.datetime.now().hour < 4 and idle < 60 and self._night_owl_day != today:
            self._night_owl_day = today
            self._bump("night_owl")
        if self._toast_queue:
            self._show_next_toast()

    def _get_week(self, offset: int):
        start = week_start(datetime.date.today()) + datetime.timedelta(weeks=offset)
        w = sum_week(self.daily, start)
        prev = sum_week(self.daily, start - datetime.timedelta(weeks=1))
        return start, w, prev, weekly_comment(w, self.user_name)

    def focus_days(self, start: datetime.date) -> List[Tuple[datetime.date, float, int, int]]:
        """一周 7 天每天的 (日期, 专注分钟, 番茄钟个数, 完成待办数)。"""
        out = []
        for i in range(7):
            d = start + datetime.timedelta(days=i)
            rec = self.daily.get(d.isoformat(), {})
            out.append((d, float(rec.get("focus_min", 0) or 0), int(rec.get("pomodoros", 0) or 0),
                        int(rec.get("todos_done", 0) or 0)))
        return out

    def focus_streak(self) -> int:
        """连续专注天数（今天还没专注的话，从昨天往前数）。"""
        d = datetime.date.today()
        if not self.daily.get(d.isoformat(), {}).get("focus_min"):
            d -= datetime.timedelta(days=1)
        n = 0
        while self.daily.get(d.isoformat(), {}).get("focus_min"):
            n += 1
            d -= datetime.timedelta(days=1)
        return n

    def open_weekly(self, offset: int = 0) -> None:
        if self._week_window is None:
            self._week_window = WeeklySummaryWindow(self.sprites[(True, "idle")].pixmap, self._get_week,
                                                    self.focus_days, self.focus_streak)
        self._week_window.open_at(self._popup_pos, offset)

    # --- 🌤️ 天气 ---

    def _weather_bridge(self) -> "WeatherBridge":
        if getattr(self, "_wb", None) is None:
            self._wb = WeatherBridge()
            self._wb.done.connect(self._on_weather)
        return self._wb

    def weather_query(self, city: Optional[str] = None, announce: bool = False) -> bool:
        if self._weather_busy:
            return False
        if city is not None:
            city = re.sub(r"\s+", " ", city).strip()[:30]
            if not city:
                return False
            if city != self.weather_city:
                self.weather_loc = {}
                self.weather_data = {}
                self.weather_ts = 0.0
            self.weather_city = city
        if not self.weather_city:
            return False
        self._weather_busy = True
        self._weather_announce = announce
        self._weather_try = time.time()
        self._weather_err = ""
        self._weather_bridge().query(self.weather_city, self.weather_loc or None)
        self._refresh_weather_window()
        return True

    def _on_weather(self, res: dict, err: str) -> None:
        self._weather_busy = False
        if err:
            self._weather_err = err
            log.info("查天气失败：%s", err.splitlines()[0])
            if getattr(self, "_weather_announce", False):
                self._show_bubble(err if len(err) <= 30 else err[:29] + "…", duration=3.2)
            self._refresh_weather_window()
            return
        self.weather_loc = dict(res.get("loc") or {})
        self.weather_data = dict(res.get("data") or {})
        self.weather_ts = time.time()
        self._weather_err = ""
        self.save_soon()
        self._refresh_weather_window()
        self._rebuild_tray_menu()
        if getattr(self, "_weather_announce", False):
            self.say_weather()

    def weather_fresh(self) -> bool:
        days = (self.weather_data or {}).get("days") or []
        return bool(days) and days[0].get("date") == datetime.date.today().isoformat() \
            and time.time() - self.weather_ts < 6 * 3600

    def weather_city_name(self) -> str:
        return str(self.weather_loc.get("name") or self.weather_city)

    def say_weather(self) -> None:
        if not self.weather_fresh():
            return
        day = self.weather_data["days"][0]
        self._show_bubble(f"{weather_line(self.weather_city_name(), self.weather_data)}\n{weather_advice(day)}",
                          duration=5.0)
        self._trigger_jelly(0.1)

    def weather_prompt_line(self) -> str:
        if not self.weather_fresh():
            return ""
        d = self.weather_data
        day = d["days"][0]
        desc = weather_desc(int(day["code"]))[0]
        line = (f"- 今天{self.weather_city_name()}的天气：{desc}，{round(day['min'])}~{round(day['max'])}°C，"
                f"降水概率 {int(day.get('rain', 0))}%，现在 {round(float(d['temp']))}°C。")
        if len(d["days"]) > 1:
            t = d["days"][1]
            line += f"明天{weather_desc(int(t['code']))[0]}，{round(t['min'])}~{round(t['max'])}°C。"
        return line

    def _check_weather(self) -> None:
        if not self.weather_city:
            return
        now = time.time()
        if (not self._weather_busy and now - self.weather_ts > WEATHER_REFRESH_SEC
                and now - getattr(self, "_weather_try", 0.0) > 600):
            self.weather_query()
            return
        dt = datetime.datetime.now()
        today = dt.date().isoformat()
        if (self.weather_morning and self.weather_morning_day != today and 6 <= dt.hour < 11
                and self.weather_fresh() and self._pet_can_talk() and not self._in_quiet_hours()
                and user_idle_seconds() < 120):
            self.weather_morning_day = today
            self.say_weather()
            self.save_soon()

    def _refresh_weather_window(self) -> None:
        win = self._alive(self._weather_window)
        if win is not None:
            win.reload()

    def open_weather(self) -> None:
        win = self._alive(self._weather_window)
        if win is None:
            if self._weather_window is None:
                self._weather_window = WeatherWindow(self.sprites[(True, "idle")].pixmap, self)
            win = self._weather_window
            win.reload()
            win.adjustSize()
            win.open_at(*self._popup_pos(win.width(), win.height()))
        else:
            win.raise_()
            win.activateWindow()
        if self.weather_city and not self.weather_fresh() and not self._weather_busy:
            self.weather_query()

    def _maybe_weekly_popup(self) -> None:
        """每周第一次签到时，自动弹出上周小结（上周有记录才弹）。"""
        today = datetime.date.today()
        cur = week_key(today)
        if self.last_weekly_week == cur:
            return
        self.last_weekly_week = cur
        last_week = sum_week(self.daily, week_start(today) - datetime.timedelta(weeks=1))
        if any(v > 0 for v in last_week.values()):
            log.info("自动弹出上周小结")
            QTimer.singleShot(6500, lambda: self.open_weekly(-1))

    def open_achievements(self) -> None:
        if self._ach_window is None:
            self._ach_window = AchievementsWindow(self.sprites[(True, "idle")].pixmap)
        win = self._ach_window
        win.refresh(self)
        work = self._current_work_area()
        max_h = work.height() - 40
        win.setFixedHeight(min(max_h, 560))
        win.open_at(*self._popup_pos(win.width(), win.height()), max_h)

    # --- 金币 / 背包 / 商店 / 任务 ---

    def _double_coin_active(self) -> bool:
        return time.time() < self.double_coin_until

    def _earn_coins(self, amount: int, reason: str = "", popup: bool = True) -> int:
        """赚金币（双倍金币卡生效时翻倍），返回实际到手的数量。"""
        amount = int(amount)
        if amount <= 0:
            return 0
        if self._double_coin_active():
            amount *= 2
        self.coins += amount
        self.stats["coins_earned"] = float(self.stats.get("coins_earned", 0)) + amount
        if popup:
            self._spawn_float_text(f"🪙+{amount}", QColor("#C98A00"), offset_x=0.0, delay_y=30.0)
        log.info("获得金币 +%d（%s），现在 %d", amount, reason, self.coins)
        self._check_achievements()
        self._refresh_economy_windows()
        self._save_state()
        return amount

    def _refresh_economy_windows(self) -> None:
        for w in (self._shop_window, self._quest_window, self._gacha_window):
            if w is not None and w.isVisible():
                w.refresh()

    def gacha_pull(self, count: int) -> Tuple[bool, str, List[Dict[str, object]]]:
        """转扭蛋机：count 为 1 或 10。返回 (成功, 提示, 每一抽的结果)。"""
        count = 10 if count >= 10 else 1
        cost = GACHA_TEN_COST if count == 10 else GACHA_SINGLE_COST
        if self.coins < cost:
            return False, f"金币不够呀，还差 🪙{cost - self.coins}", []
        self.coins -= cost
        rng = self._gacha_rng
        results: List[Dict[str, object]] = []
        for i in range(count):
            self.gacha_pity += 1
            pity_hit = self.gacha_pity >= GACHA_PITY
            # 十连的最后一抽：前面 9 抽都没出 SR 以上，就保底给 SR
            min_sr = count == 10 and i == 9 and all(r["rarity"] in ("N", "R") for r in results)
            rarity = gacha_roll_rarity(rng, pity_hit=pity_hit, min_sr=min_sr)
            if rarity == "SSR":
                self.gacha_pity = 0
            pool = GACHA_POOL[rarity]
            prize = rng.choices(pool, weights=[p.weight for p in pool], k=1)[0]
            results.append(self._grant_gacha_prize(prize))
        self.stats["gacha_pulls"] = float(self.stats.get("gacha_pulls", 0)) + count
        n_ssr = sum(1 for r in results if r["rarity"] == "SSR")
        if n_ssr:
            self.stats["gacha_ssr"] = float(self.stats.get("gacha_ssr", 0)) + n_ssr
        log.info("扭蛋 %d 抽（-%d）：%s", count, cost, " ".join(f"{r['rarity']}:{r['name']}" for r in results))
        self._check_achievements()
        self._refresh_economy_windows()
        self._save_state()
        return True, f"花了 🪙{cost}，抽了 {count} 次", results

    def _grant_gacha_prize(self, prize: GachaPrize) -> Dict[str, object]:
        res: Dict[str, object] = {"rarity": prize.rarity, "note": ""}
        if prize.kind == "coins":
            self.coins += prize.amount
            res.update(icon="🪙", name=f"{prize.amount} 金币")
            return res
        item = SHOP_BY_ID[prize.ref]
        res.update(icon=item.icon, name=item.name)
        if prize.kind == "item":
            self.inventory[item.id] = self.inventory.get(item.id, 0) + prize.amount
            if prize.amount > 1:
                res["name"] = f"{item.name} ×{prize.amount}"
        elif item.id in self.owned:
            dup = GACHA_DUP_COINS.get(prize.rarity, 50)
            self.coins += dup
            res["note"] = f"已拥有→🪙{dup}"
        else:
            self.owned.append(item.id)
            res["note"] = "新获得！"
        return res

    def react_to_gacha(self, results: List[Dict[str, object]]) -> None:
        """开完蛋后她的反应：看这一轮最好的稀有度。"""
        rank = {"N": 0, "R": 1, "SR": 2, "SSR": 3}
        best = max((rank[str(r["rarity"])] for r in results), default=0)
        if best == 3:
            self._show_bubble(random.choice(["哇——！是 SSR！✨\n你是欧皇吧！", "金光闪闪！SSR 出现啦🌟"]), duration=3.2)
            self._trigger_happy(duration=2.6, hops=3)
            self._spawn_golden_stars(count=12)
            self._spawn_hearts(count=4)
            play_sound_if_exists("happy.wav")
        elif best == 2:
            self._show_bubble(random.choice(["出了 SR！运气不错嘛~", "紫色的光！是 SR 哦♪"]), duration=2.4)
            self._trigger_happy(duration=1.6, hops=1)
            self._spawn_golden_stars(count=6)
            play_sound_if_exists("bell.wav")
        else:
            self._show_bubble(random.choice(["嗯…下次一定会更好的！", "零食也很好吃嘛~", "再来一次？"]), duration=2.2)
            self._trigger_jelly(0.12)

    def start_gacha_show(self, results: List[Dict[str, object]], count: int, on_done=None) -> bool:
        """在桌面上演一遍：扭蛋机出现在她旁边 → 她跳过去拍 → 出扭蛋 → 打开。她没空时返回 False。"""
        busy = (self._hidden_for_fullscreen or self._hidden_by_user or not self.isVisible()
                or self._gacha_stage is not None
                or self.state not in (STATE_IDLE, STATE_SITTING, STATE_CORNER, STATE_WALK))
        if busy:
            self.react_to_gacha(results)
            return False
        work = self._current_work_area()
        room_right = work.x() + work.width() - self.anchor_x
        room_left = self.anchor_x - work.x()
        need = self.display_height * 1.6
        side = 1 if room_right >= need or room_right >= room_left else -1
        self.state = STATE_GACHA
        self.active_prop = None
        self.speech_bubble = None
        self.facing_right = side > 0
        self._gacha_side = side
        self._gacha_base_x = self.anchor_x
        self.tilt_angle = 0.0

        def _finished() -> None:
            self._gacha_stage = None
            if self.state == STATE_GACHA:
                self.anchor_x = self._gacha_base_x
                self.tilt_angle = 0.0
                self.state = STATE_SITTING if self.sit_mode else (STATE_CORNER if self.corner_mode else STATE_IDLE)
                self.idle_wait_timer = random.uniform(4.0, 8.0)
                self._update_window_geometry()
            if on_done is not None:
                on_done()

        self._gacha_stage = GachaStage(self, results, side, on_bump=self._gacha_bump,
                                       on_reveal=lambda: self.react_to_gacha(results), on_finished=_finished)
        self._gacha_stage.show()
        self._show_bubble(random.choice(["扭蛋机！看我的~", "嘿咻，我来转！", "出个好东西吧~🙏"]), duration=1.4)
        self._set_fps_mode("fast")
        log.info("扭蛋表演开始（%d 抽，扭蛋颜色 %s）", count, self._gacha_stage.best)
        return True

    def _gacha_bump(self) -> None:
        """跳起来拍一下扭蛋机。"""
        if self.state != STATE_GACHA:
            return
        self.jump_vy = -470.0 * math.sqrt(self.display_height / 180.0)
        self.jump_offset_y = -0.01
        self._gacha_lunge = True
        self._trigger_jelly(0.14)

    # --- 听歌律动 ---

    GROOVE_STATES = (STATE_IDLE, STATE_SITTING, STATE_CORNER)

    def _update_groove(self, dt: float) -> None:
        """每帧：看电脑有没有在放声音；连续响 2.5 秒就开始跟着摇，安静 2.5 秒就停。"""
        if not self.music_groove or self._hidden_for_fullscreen or self._hidden_by_user:
            if self._grooving:
                self._stop_groove()
            return
        peak = audio_peak()
        if peak is None:
            if self._grooving:
                self._stop_groove()
            return
        now = time.time()
        own = now - _LAST_OWN_SOUND_TS < 6.0   # 她自己刚放过音效：这段时间不算数
        self._g_fast += (peak - self._g_fast) * (1.0 - math.exp(-dt / 0.06))
        self._g_slow += (peak - self._g_slow) * (1.0 - math.exp(-dt / 1.2))
        if not own:
            if self._g_fast > 0.006:
                self._g_active += dt
                self._g_silent = 0.0
            else:
                self._g_silent += dt
                if self._g_silent > 1.0:
                    self._g_active = 0.0
        if not self._grooving:
            if self._g_active >= 2.5 and self.state == STATE_WALK and self._pending_hop is None:
                self.state = STATE_IDLE      # 正在散步：听到音乐就停下来跟着摇
                self.idle_wait_timer = random.uniform(4.0, 9.5)
            if self._g_active >= 2.5 and self.state in self.GROOVE_STATES:
                self._start_groove()
            return
        if self._g_silent >= 2.5:
            self._stop_groove()
            return

        # 节拍：瞬时音量明显高过最近的平均值
        if peak > self._g_slow * 1.4 + 0.004 and now - self._g_last_beat > 0.27:
            iv = now - self._g_last_beat
            if 0.27 < iv < 1.2:
                self._g_beat_iv = self._g_beat_iv * 0.8 + iv * 0.2
            self._g_last_beat = now
            self._g_beats += 1
            self._on_groove_beat()

        # 左右摇摆：一拍摆一下，音乐越响摆得越开；跳了 10 分钟后会累，动作变小
        self._g_phase += dt * math.pi / float(np.clip(self._g_beat_iv, 0.3, 1.0))
        if self.state in self.GROOVE_STATES and self.active_prop is None and self.happy_timer <= 0.0:
            energy = min(1.0, self._g_slow * 5.0)
            calm = 0.5 if now - self._g_started > 600.0 else 1.0
            target = (4.0 + 7.0 * energy) * calm * math.sin(self._g_phase)
            self.tilt_angle += (target - self.tilt_angle) * min(1.0, dt * 12.0)
        self._g_minute_accum += dt
        if self._g_minute_accum >= 60.0:
            self._g_minute_accum -= 60.0
            self._bump("groove_min")

    def _on_groove_beat(self) -> None:
        if self.state not in self.GROOVE_STATES or self.active_prop is not None:
            return
        tired = time.time() - self._g_started > 600.0
        self._trigger_jelly(0.05 if tired else 0.07)
        energy = min(1.0, self._g_slow * 5.0)
        if self.state == STATE_IDLE and not tired and self._g_beats % 2 == 0 \
                and self.jump_offset_y == 0.0 and self.jump_vy == 0.0:
            self.jump_vy = -(120.0 + 150.0 * energy) * math.sqrt(self.display_height / 180.0)
            self.jump_offset_y = -0.01
        if self._g_beats % 4 == 0:
            self._spawn_music_notes(count=1)

    def _start_groove(self) -> None:
        now = time.time()
        self._grooving = True
        self._g_started = now
        self._g_beats = 0
        self._g_last_beat = now
        self._g_phase = 0.0
        self._g_minute_accum = 0.0
        log.info("检测到电脑在放歌，开始跟着摇摆")
        if now - self._g_greeted > 90.0 and self._pet_can_talk() and not self._in_quiet_hours() \
                and self.chatter_level != "off" and self.pomo_phase != "focus":
            self._g_greeted = now
            self._show_bubble(random.choice(["♪ 这首歌好好听~", "音乐响起来啦，一起摇摆吧♪", "嗯嗯~跟着节奏动起来！🎵"]),
                              duration=2.4)
        self._spawn_music_notes(count=2)

    def _stop_groove(self) -> None:
        self._grooving = False
        self._g_active = 0.0
        log.info("音乐停了，不摇了")

    def _set_music_groove(self, enabled: bool) -> None:
        self.music_groove = bool(enabled)
        if not enabled and self._grooving:
            self._stop_groove()
        self._save_state()
        self._show_bubble("好哒，放歌的时候我会跟着摇摆♪" if enabled else "好的，听歌时我乖乖不动~", duration=2.2)

    # -------------------------------------------------------------------------
    # 🎡 幸运转盘
    # -------------------------------------------------------------------------

    def save_soon(self) -> None:
        """编辑东西时别每敲一个字就写一次硬盘：停手 0.8 秒后再存。"""
        self._save_soon_timer.start()

    def open_wheel(self) -> None:
        if self._wheel_window is None:
            self._wheel_window = LuckyWheelWindow(self.sprites[(True, "idle")].pixmap, self)
        win = self._wheel_window
        if win.isVisible():
            win.raise_()
            win.activateWindow()
            return
        win.reload()
        win.adjustSize()
        win.open_at(*self._popup_pos(win.width(), win.height()))
        QTimer.singleShot(30, lambda: self._keep_on_screen(win))
        if self._pet_can_talk():
            self._show_bubble("要让转盘帮你做决定吗？🎡", duration=2.4)

    def wheel_started(self) -> None:
        if self._pet_can_talk() or (self.speech_bubble is not None and "转盘" in self.speech_bubble.text):
            self._say_queue = []
            self._show_bubble(random.choice(["转呀转~🎡", "会转到哪个呢…好紧张！", "转起来啦~"]), duration=2.6)
        self._trigger_jelly(0.12)

    def wheel_result(self, question: str, result: str) -> None:
        self._bump("wheel_spins")
        self._add_stats(mood_delta=3)
        self.save_soon()
        q = question.strip().rstrip("？?") if question else ""
        line = random.choice(["是「{r}」！就决定是它啦✨", "转到了「{r}」！\n听转盘的准没错♪", "「{r}」！\n天意如此~"]).format(r=result)
        if q:
            line = f"{q}？\n" + line
        self._say_queue = []
        self.speech_bubble = None
        self._say_long(line)
        if self.state in (STATE_IDLE, STATE_SITTING, STATE_CORNER):
            self._trigger_happy(duration=1.4, hops=1 if self.state == STATE_IDLE else 0)
        self._spawn_golden_stars(count=6)
        play_sound_if_exists("happy.wav")
        log.info("幸运转盘转完了")

    # -------------------------------------------------------------------------
    # 🎋 今日运势
    # -------------------------------------------------------------------------

    def omikuji_today(self) -> Optional[dict]:
        if self.omikuji.get("date") == datetime.date.today().isoformat():
            return self.omikuji
        return None

    def _keep_on_screen(self, win: QWidget) -> None:
        work = self._current_work_area()
        x = max(work.x() + 10, min(work.x() + work.width() - win.width() - 10, win.x()))
        y = max(work.y() + 10, min(work.y() + work.height() - win.height() - 10, win.y()))
        win.move(x, y)

    def open_omikuji(self) -> None:
        if self._omikuji_window is None:
            self._omikuji_window = OmikujiWindow(self.sprites[(True, "idle")].pixmap, self)
        win = self._omikuji_window
        if win.isVisible():
            win.raise_()
            win.activateWindow()
            return
        today = self.omikuji_today()
        if today is not None:
            win.show_result(today)
        else:
            self._omikuji_pending_no = random.randint(1, 99)
            win.start_draw(self._omikuji_pending_no)
            if self._pet_can_talk():
                self._show_bubble("让我来摇一摇签筒~🎋", duration=2.2)
            self._trigger_happy(duration=1.0, hops=1 if self.state == STATE_IDLE else 0)
        win.adjustSize()
        win.open_at(*self._popup_pos(win.width(), max(win.height(), 560)))
        QTimer.singleShot(30, lambda: self._keep_on_screen(win))

    def omikuji_reveal(self) -> None:
        """签筒里掉出签了：正式抽签、给奖励、她做出反应。"""
        win = self._omikuji_window
        data = self.omikuji_today()
        if data is None:
            data = roll_omikuji(datetime.date.today())
            if self._omikuji_pending_no:
                data["no"] = self._omikuji_pending_no
            self.omikuji = data
            lv = OMIKUJI_LEVELS[int(data["level"])]
            self._bump("omikuji_draws")
            if lv.name == "大吉":
                self._bump("omikuji_daikichi")
            if lv.coins:
                self._earn_coins(lv.coins, f"今日运势：{lv.name}")
            self._save_state()
            log.info("今日运势：%s", lv.name)
            self._omikuji_react(lv)
        if win is not None:
            win.show_result(data)
            QTimer.singleShot(30, lambda: self._keep_on_screen(win))

    def _omikuji_react(self, lv: OmikujiLevel) -> None:
        line = random.choice(OMIKUJI_DRAW_LINES[lv.tier]).format(lv=lv.name)
        calm = self.state in (STATE_IDLE, STATE_SITTING, STATE_CORNER)
        if lv.tier == "good":
            if calm:
                self._trigger_happy(duration=2.2, hops=2 if self.state == STATE_IDLE else 0)
            self._spawn_golden_stars(count=12 if lv.name == "大吉" else 7)
            self._spawn_hearts(count=3)
            self._add_stats(mood_delta=10)
            play_sound_if_exists("bell.wav" if lv.name == "大吉" else "happy.wav")
        elif lv.tier == "mid":
            if calm:
                self._trigger_happy(duration=1.2, hops=1 if self.state == STATE_IDLE else 0)
            self._spawn_golden_stars(count=4)
            self._add_stats(mood_delta=5)
        else:
            self._trigger_jelly(0.2)
        self._say_queue = []
        self.speech_bubble = None
        self._say_long(line)

    def omikuji_tie(self) -> Tuple[bool, str]:
        """把凶签系在签绳上化解：她说吉祥话，送一个小御守（金币 + 心情）。"""
        data = self.omikuji_today()
        if data is None:
            return False, "今天还没抽签"
        lv = OMIKUJI_LEVELS[int(data["level"])]
        if lv.tier != "bad" or data.get("tied"):
            return False, "这支签不用化解"
        data["tied"] = True
        self._bump("omikuji_ties")
        self._earn_coins(OMIKUJI_TIE_COINS, "御守")
        self._add_stats(mood_delta=15)
        self._save_state()
        self._spawn_golden_stars(count=12)
        self._spawn_hearts(count=4)
        if self.state in (STATE_IDLE, STATE_SITTING, STATE_CORNER):
            self._trigger_happy(duration=2.0, hops=2 if self.state == STATE_IDLE else 0)
        play_sound_if_exists("bell.wav")
        self._say_queue = []
        self.speech_bubble = None
        self._say_long(random.choice(OMIKUJI_TIE_LINES))
        log.info("今日运势：%s 已化解", lv.name)
        win = self._omikuji_window
        if win is not None and win.isVisible():
            win.show_result(data)
            QTimer.singleShot(30, lambda: self._keep_on_screen(win))
        return True, ""

    # -------------------------------------------------------------------------
    # 🤖 AI 聊天（各家公司的 API key）+ 主动搭话
    # -------------------------------------------------------------------------

    AI_PROACTIVE_NOTE = (
        "（这条是系统提示，不是对方说的话：对方正在用电脑，有一阵子没和你说话了。"
        "请你主动对对方说一句简短的话，比如关心一下、分享一个小想法、聊聊现在的时间或你的状态，"
        "别和之前说过的重复。不要提到这条提示。）"
    )

    def _load_ai_state(self, data: dict) -> None:
        def sdict(v) -> Dict[str, str]:
            return {str(k): str(x) for k, x in v.items() if k in AI_PROVIDER_BY_ID and x} if isinstance(v, dict) else {}

        pid = str(data.get("ai_provider", self.ai_provider))
        self.ai_provider = pid if pid in AI_PROVIDER_BY_ID else "deepseek"
        self.ai_keys = sdict(data.get("ai_keys"))
        self.ai_models = sdict(data.get("ai_models"))
        self.ai_urls = sdict(data.get("ai_urls"))
        lvl = str(data.get("ai_proactive", "low"))
        self.ai_proactive = lvl if lvl in {c[1] for c in AI_PROACTIVE_LEVELS} else "low"
        self.ai_persona = str(data.get("ai_persona", ""))[:200]
        hist = data.get("ai_history", [])
        self.ai_history = []
        if isinstance(hist, list):
            for h in hist[-AI_HISTORY_KEEP:]:
                if isinstance(h, dict) and h.get("role") in ("user", "assistant") and h.get("content"):
                    item = {"role": h["role"], "content": str(h["content"])[:2000]}
                    if h.get("hidden"):
                        item["hidden"] = True
                    self.ai_history.append(item)
        self.ai_proactive_day = str(data.get("ai_proactive_day", ""))
        self.ai_proactive_count = int(data.get("ai_proactive_count", 0))
        self.ai_todo_ask = bool(data.get("ai_todo_ask", True))
        self.ai_todo_snooze_day = str(data.get("ai_todo_snooze_day", ""))
        self.ai_memory_on = bool(data.get("ai_memory_on", True))
        mem = data.get("ai_memory", [])
        self.ai_memory = []
        if isinstance(mem, list):
            for it in mem[-AI_MEMORY_MAX:]:
                if isinstance(it, dict) and str(it.get("text", "")).strip():
                    self.ai_memory.append({"text": str(it["text"])[:AI_MEMORY_LEN], "day": str(it.get("day", ""))[:10]})

    # --- 她记住的关于你的事 ---

    def ai_remember(self, text: str, day: Optional[str] = None) -> bool:
        """记下一件事；和已有的重复（或包含关系）就用新的替换旧的。"""
        text = re.sub(r"\s+", " ", text).strip()[:AI_MEMORY_LEN]
        if len(_mem_norm(text)) < 2:
            return False
        n = _mem_norm(text)
        for it in list(self.ai_memory):
            o = _mem_norm(it["text"])
            if o == n:
                return False
            if o in n or n in o:
                self.ai_memory.remove(it)
        self.ai_memory.append({"text": text, "day": day or datetime.date.today().isoformat()})
        self.ai_memory = self.ai_memory[-AI_MEMORY_MAX:]
        self.save_soon()
        self._refresh_memory_window()
        return True

    def ai_forget(self, keyword: str) -> int:
        kw = _mem_norm(keyword)
        if not kw:
            return 0
        before = len(self.ai_memory)
        self.ai_memory = [it for it in self.ai_memory if kw not in _mem_norm(it["text"])]
        removed = before - len(self.ai_memory)
        if removed:
            self.save_soon()
            self._refresh_memory_window()
        return removed

    def ai_forget_index(self, idx: int) -> None:
        if 0 <= idx < len(self.ai_memory):
            del self.ai_memory[idx]
            self.save_soon()
            self._refresh_memory_window()

    def ai_forget_all(self) -> None:
        self.ai_memory = []
        self._save_state()
        self._refresh_memory_window()

    def set_ai_memory_on(self, on: bool) -> None:
        self.ai_memory_on = bool(on)
        self._save_state()

    def _refresh_memory_window(self) -> None:
        win = self._alive(getattr(self, "_memory_window", None))
        if win is not None:
            win.reload()

    def open_memory_window(self) -> None:
        win = self._alive(getattr(self, "_memory_window", None))
        if win is None:
            win = AIMemoryWindow(self.sprites[(True, "idle")].pixmap, self)
            win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            self._memory_window = win
            win.adjustSize()
            x, y = self._popup_pos(win.width(), win.height())
            chat = self._alive(self._ai_chat_window)
            if chat is not None:
                work = self._current_work_area()
                x = chat.x() - win.width() - 8 if chat.x() - win.width() - 8 >= work.x() else chat.x() + chat.width() + 8
                y = max(work.y() + 10, min(work.y() + work.height() - win.height() - 10, chat.y()))
            win.open_at(x, y)
        else:
            win.raise_()
            win.activateWindow()

    @staticmethod
    def _alive(w):
        """窗口还开着就返回它（关掉 / 已销毁返回 None）。"""
        try:
            return w if w is not None and w.isVisible() else None
        except RuntimeError:
            return None

    def ai_get_key(self, pid: str) -> str:
        stored = self.ai_keys.get(pid, "")
        return unprotect_secret(stored) if stored else ""

    def ai_config(self) -> Optional[dict]:
        """当前选的那家公司的完整配置；没设置好返回 None。"""
        pid = self.ai_provider
        prov = AI_PROVIDER_BY_ID.get(pid)
        if prov is None:
            return None
        key = self.ai_get_key(pid)
        if not key and pid != "custom":
            return None
        model = self.ai_models.get(pid) or (prov.models[0] if prov.models else "")
        url = self.ai_urls.get(pid, prov.base_url)
        if not model or (prov.kind != "anthropic" and not url):
            return None
        return {"provider": pid, "kind": prov.kind, "key": key, "model": model, "base_url": url}

    def ai_busy(self) -> bool:
        return self._ai_rid != 0

    def ai_system_prompt(self, persona: Optional[str] = None, todo: bool = False, memory_tags: bool = False) -> str:
        now = datetime.datetime.now()
        _, tier_title, _, _ = get_affection_tier(self.affection)
        h = now.hour
        period = ("凌晨" if h < 5 else "早上" if h < 9 else "上午" if h < 12 else "中午" if h < 14
                  else "下午" if h < 18 else "晚上" if h < 22 else "深夜")
        dress = self.current_outfit()
        hat_note = ""
        if dress.hat_name and not self.has_hat:
            hat_note = f"（现在{dress.hat_name}摘下来了）"
        lines = [
            "你是 Kotone（小名 KTN），一只住在对方电脑桌面上的棉花娃娃桌宠：金色双马尾，"
            f"现在穿着「{dress.name}」——{dress.look}{hat_note}，性格温柔元气、有点黏人，偶尔害羞。",
            "说话规则：",
            "- 用和对方相同的语言回答（默认中文），语气可爱自然，像好朋友聊天。",
            "- 回答要短：一般 1~2 句、不超过 40 个字（你的话会显示在头顶的小气泡里）；"
            "对方明确想要详细解答时也不要超过 120 字。",
            "- 不要用 Markdown、标题、列表或代码块；可以偶尔用一个 emoji 或颜文字。",
            "- 你只是桌宠，不能真的上网、操作电脑或设定提醒；对方想记事情时，告诉对方右键你打开「📝 待办小本本」。",
            "- 回复最前面可以加一个心情标签（只选一个）：" + " ".join(f"[{m}]" for m in AI_MOODS)
            + "；没有特别的情绪就不加。",
            "当前情况：",
            f"- 你称呼对方为「{self.user_name}」。" if self.user_name else "- 对方还没告诉你称呼，就叫“你”。",
            f"- 现在是 {now:%Y-%m-%d}，星期{'一二三四五六日'[now.weekday()]}{period} {now:%H:%M}。",
            f"- 你的饱食度 {int(self.hunger)}/100，心情 {int(self.mood)}/100，你们的关系：{tier_title}。",
        ]
        holiday = get_holiday(now.date())
        if holiday is not None:
            lines.append(f"- 今天是{holiday[0]}。")
        if is_birthday(self.birthday, now.date()):
            lines.append("- 今天是对方的生日！")
        if self._grooving:
            lines.append("- 电脑正在放音乐，你在跟着节奏摇摆。")
        elif self.perch_hwnd is not None:
            lines.append("- 你正坐在一个窗口的顶上。")
        elif self.corner_mode:
            lines.append("- 你正在墙角面壁（被罚站中）。")
        elif self.sit_mode:
            lines.append("- 你正乖乖坐着。")
        if self.pomo_phase == "focus":
            lines.append("- 对方正在番茄钟专注中，回答简短些，鼓励对方继续专注。")
        omi = self.omikuji_today()
        if omi is not None:
            lines.append(f"- 对方今天抽的今日运势是「{OMIKUJI_LEVELS[int(omi['level'])].name}」"
                         + ("，已经系上签绳化解了。" if omi.get("tied") else "。"))
        if todo:
            lines += [
                "待办标记：",
                "- 如果对方说了一件以后要做的具体事情或计划（比如“我今天要去取快递”“明天下午三点开会”），"
                "就在回复的最后另起一行写：[待办|要做的事|时间]。",
                "- 要做的事写成简短的动作（不超过 20 字，比如“去取快递”）；时间按上面的当前日期换算成 "
                "YYYY-MM-DD HH:MM，只知道哪天就写 YYYY-MM-DD，完全没提时间就空着，比如 [待办|去取快递|]。",
                "- 只是闲聊、已经做完的事、过去的事或者在问你问题时不要加。正文里不要提到这个标记，"
                "也不用问要不要记下来（桌宠会自己问）。",
            ]
        wline = self.weather_prompt_line()
        if wline:
            lines.append(wline)
        if self.ai_memory_on and self.ai_memory:
            lines.append("你记得的关于对方的事（以前聊天时记下的，括号里是记下的日期）：")
            for it in self.ai_memory[-AI_MEMORY_MAX:]:
                lines.append(f"- {it['text']}（{it.get('day', '')[5:] or '以前'}）")
            lines.append("- 自然地用上这些记忆，比如关心最近要发生或刚发生的事；不要一次全部列出来。")
        if memory_tags and self.ai_memory_on:
            lines += [
                "记忆标记：",
                "- 如果对方说了值得长期记住的关于自己的事（喜好、生日纪念日、身体情况、家人宠物、"
                "重要的考试/面试/旅行等安排），在回复最后另起一行写：[记住|一句话写清楚的事实]，"
                "有日期就按上面的当前日期换算成具体日期写进去，比如 [记住|对方 2026-12-23 考高数]。",
                "- 上面已经记住的不要重复记；闲聊、一时的情绪不用记。对方让你忘掉什么时写 [忘记|关键词]。",
                "- 正文里不要提到这个标记。",
            ]
        persona = self.ai_persona if persona is None else persona
        if persona:
            lines.append(f"对方希望你：{persona}")
        return "\n".join(lines)

    def _ai_messages(self, extra_user: Optional[str] = None) -> List[dict]:
        msgs = [{"role": m["role"], "content": m["content"]} for m in self.ai_history[-AI_HISTORY_SEND:]]
        while msgs and msgs[0]["role"] != "user":
            msgs.pop(0)                    # 第一条必须是对方说的
        if extra_user:
            msgs.append({"role": "user", "content": extra_user})
        return msgs

    def _ai_start(self, cfg: dict, proactive: bool, extra_user: Optional[str] = None) -> None:
        self._ai_rid_proactive = proactive
        system = self.ai_system_prompt(todo=not proactive and self.ai_todo_enabled(),
                                       memory_tags=not proactive)
        self._ai_rid = self.ai_bridge.chat(cfg, system, self._ai_messages(extra_user))

    def ai_send(self, text: str) -> Tuple[bool, str]:
        text = text.strip()[:500]
        if not text:
            return False, ""
        cfg = self.ai_config()
        if cfg is None:
            return False, "还没有设置好 AI：点右上角「⚙️ AI 设置」选一家公司、填上 key"
        if self.ai_busy():
            return False, "她还在想上一句呢，等一下下~"
        self.ai_history.append({"role": "user", "content": text})
        self._ai_start(cfg, proactive=False)
        win = self._alive(self._ai_chat_window)
        if win is not None:
            win.add_message("user", text)
            win.set_busy(True)
        self._say_queue = []
        if self._can_show_ai_bubble():
            self._show_bubble("嗯…让我想想💭", duration=25.0)
        self._trigger_jelly(0.1)
        self._ai_next_proactive = max(self._ai_next_proactive, time.time() + 600)   # 刚聊过，别马上主动搭话
        return True, ""

    def _can_show_ai_bubble(self) -> bool:
        return not (self._hidden_for_fullscreen or self._hidden_by_user or not self.isVisible())

    def _ai_on_done(self, rid: int, text: str, err: str) -> None:
        if rid != self._ai_rid:
            return              # 不是她自己发的（比如设置里的测试），或者已经过时
        self._ai_rid = 0
        proactive = self._ai_rid_proactive
        win = self._alive(self._ai_chat_window)
        if win is not None:
            win.set_busy(False)
        thinking = self.speech_bubble is not None and "让我想想" in self.speech_bubble.text
        if err:
            log.info("AI %s失败：%s", "主动搭话" if proactive else "回复", err.splitlines()[0])
            if proactive:
                return
            if self.ai_history and self.ai_history[-1]["role"] == "user":
                self.ai_history.pop()          # 没回答成功的那句不留在记忆里
            if win is not None:
                win.add_note(err, error=True)
            if thinking:
                self.speech_bubble = None
            if self._can_show_ai_bubble():
                self._show_bubble("呜…我的小脑袋连不上网了\n" + ("原因写在聊天框里了" if win is not None
                                                          else err.splitlines()[0][:26]), duration=4.0)
            return
        todo, text = extract_ai_todo(text)
        remember, forget, text = extract_ai_memory(text)
        mood, clean = split_ai_mood(text)
        if not clean.strip():
            clean = "嗯嗯，我记住啦♪" if remember else "嗯嗯~"
        mem_notes: List[str] = []
        if self.ai_memory_on and not proactive:
            for kw in forget:
                if self.ai_forget(kw):
                    mem_notes.append(f"🧠 忘掉了和「{kw}」有关的事")
            for fact in remember:
                if self.ai_remember(fact):
                    mem_notes.append(f"🧠 记住了：{fact}")
        if proactive:
            self.ai_history.append({"role": "user", "content": self.AI_PROACTIVE_NOTE, "hidden": True})
        self.ai_history.append({"role": "assistant", "content": clean})
        self.ai_history = self.ai_history[-AI_HISTORY_KEEP:]
        self._save_state()
        if win is not None:
            win.add_message("assistant", clean)
            for note in mem_notes:
                win.add_note(note)
        if mem_notes:
            log.info("AI 记忆更新：%d 条", len(mem_notes))      # 不写内容，保护隐私
        if thinking:
            self.speech_bubble = None
        if proactive and not self._pet_can_talk():
            return       # 正忙着别的（被拎起来、在吃东西…），就不冒气泡了，聊天框里还能看到
        self._say_long(clean, ai=True)
        self._ai_react(mood)
        if todo is not None and not proactive and self.ai_todo_enabled():
            self._ai_offer_todo(*todo)

    # --- 聊天里提到的事 → 问要不要加进待办 ---

    def ai_todo_enabled(self) -> bool:
        return self.ai_todo_ask and self.ai_todo_snooze_day != datetime.date.today().isoformat()

    def ai_todo_snooze(self, kind: str) -> None:
        if kind == "forever":
            self.ai_todo_ask = False
            msg = "好的，以后不问啦~\n想要的话去「AI 设置」打开就行"
        else:
            self.ai_todo_snooze_day = datetime.date.today().isoformat()
            msg = "好的，今天不再问你啦~"
        self._save_state()
        self._say_queue = []
        self._show_bubble(msg, duration=3.0)

    def _ai_offer_todo(self, title: str, when: str) -> None:
        norm = re.sub(r"\s+", "", title)
        if any(re.sub(r"\s+", "", it["title"]) == norm for it in self.todo_store.items):
            return                  # 已经在待办里了
        due, said = parse_todo_when(when, datetime.datetime.now())
        card = self._alive(self._todo_card)
        if card is None:
            card = TodoSuggestCard(self.sprites[(True, "idle")].pixmap, self)
            self._todo_card = card
        card.set_todo(title, due, said)
        card.adjustSize()
        chat = self._alive(self._ai_chat_window)
        if chat is not None:
            work = self._current_work_area()
            x = chat.x() + chat.width() + 6
            if x + card.width() > work.x() + work.width():
                x = chat.x() - card.width() - 6
            y = chat.y() + chat.height() - card.height()
        else:
            x, y = self._popup_pos(card.width(), card.height())
        card.open_at(x, y)
        QTimer.singleShot(30, lambda: self._keep_on_screen(card))
        short = title if len(title) <= 10 else title[:9] + "…"
        self._say_queue.append(f"要我帮你把「{short}」\n记到待办里吗？📝")
        log.info("聊天里发现一件要做的事，问要不要加进待办")

    def ai_todo_accept(self, title: str, due: datetime.datetime) -> None:
        item = self.todo_store.add(title, due, "none")
        self._refresh_todo_window()
        self._say_queue = []
        self.speech_bubble = None
        self._on_todo_added(item)
        chat = self._alive(self._ai_chat_window)
        if chat is not None:
            chat.add_note(f"📝 已加入待办：{item['title']}（{friendly_time(due)}）")

    def _say_long(self, text: str, ai: bool = False) -> None:
        if not self._can_show_ai_bubble():
            return
        if ai:
            # AI 的长回复头顶最多说两段，完整的在聊天框里
            hint = "（剩下的写在聊天框里啦）" if self._alive(self._ai_chat_window) is not None \
                else "（右键我「💬 和她聊天」\n能看到全部哦）"
            chunks = wrap_bubble_text(text, max_chunks=2, more_hint=hint)
        else:
            chunks = wrap_bubble_text(text)
        self._say_queue = chunks[1:]
        self._show_chunk(chunks[0])

    def _show_chunk(self, chunk: str) -> None:
        self._show_bubble(chunk, duration=float(np.clip(1.8 + 0.085 * _units(chunk), 2.6, 7.0)))

    def _ai_react(self, mood: Optional[str]) -> None:
        calm = self.state in (STATE_IDLE, STATE_SITTING, STATE_CORNER)
        if mood == "开心" and calm:
            self._trigger_happy(duration=1.2, hops=1 if self.state == STATE_IDLE else 0)
            self._spawn_hearts(count=2)
        elif mood == "害羞":
            self._spawn_hearts(count=3)
            self._trigger_jelly(0.12)
        elif mood == "惊讶":
            self._trigger_jelly(0.24)
        else:
            self._trigger_jelly(0.08)

    def _check_ai_proactive(self) -> None:
        rng = next((c[2] for c in AI_PROACTIVE_LEVELS if c[1] == self.ai_proactive), None)
        if rng is None or (not self.ai_keys and self.ai_provider != "custom"):
            return
        now = time.time()
        if self._ai_next_proactive <= 0.0:
            self._ai_next_proactive = now + random.uniform(*rng) * 60.0
            return
        if now < self._ai_next_proactive:
            return
        if (self.ai_busy() or self.chatter_level == "off" or self._in_quiet_hours() or self.pomo_phase == "focus"
                or self._hidden_for_fullscreen or self._hidden_by_user or not self._pet_can_talk()
                or self._dialog_open() or user_idle_seconds() > 120):
            self._ai_next_proactive = now + 60.0          # 现在不方便，过一分钟再看看
            return
        today = datetime.date.today().isoformat()
        if self.ai_proactive_day != today:
            self.ai_proactive_day, self.ai_proactive_count = today, 0
        if self.ai_proactive_count >= AI_PROACTIVE_DAILY_CAP:
            self._ai_next_proactive = now + 3600.0
            return
        cfg = self.ai_config()
        if cfg is None:
            self._ai_next_proactive = now + 600.0
            return
        self.ai_proactive_count += 1
        self._ai_next_proactive = now + random.uniform(*rng) * 60.0
        log.info("AI 主动搭话（今天第 %d 次）", self.ai_proactive_count)
        self._ai_start(cfg, proactive=True, extra_user=self.AI_PROACTIVE_NOTE)

    def ai_clear_history(self) -> None:
        self.ai_history = []
        self._save_state()

    def apply_ai_settings(self, provider: str, new_keys: Dict[str, str], clear_keys: set,
                          models: Dict[str, str], urls: Dict[str, str], proactive: str, persona: str,
                          todo_ask: Optional[bool] = None) -> None:
        if todo_ask is not None:                  # 只在勾选状态被改过时才传进来
            if todo_ask:
                self.ai_todo_snooze_day = ""      # 重新打开时，“今天不再询问”也一起取消
            self.ai_todo_ask = bool(todo_ask)
        for pid in clear_keys:
            self.ai_keys.pop(pid, None)
        for pid, k in new_keys.items():
            if k and pid in AI_PROVIDER_BY_ID:
                self.ai_keys[pid] = protect_secret(k)
        self.ai_provider = provider
        self.ai_models.update({k: v for k, v in models.items() if k in AI_PROVIDER_BY_ID})
        self.ai_urls = {k: v for k, v in urls.items() if v and k in AI_PROVIDER_BY_ID}
        if proactive != self.ai_proactive:
            self._ai_next_proactive = 0.0
        self.ai_proactive = proactive
        self.ai_persona = persona[:200]
        self._save_state()
        win = self._alive(self._ai_chat_window)
        if win is not None:
            win.reload()
        log.info("AI 设置已保存：%s", provider)
        self._show_bubble("AI 设置好啦！\n右键我选「💬 和她聊天」\n就能跟我说话啦♡", duration=3.6)
        self._trigger_happy(duration=1.0, hops=1 if self.state == STATE_IDLE else 0)

    def open_ai_chat(self) -> None:
        if self._ai_chat_window is None:
            self._ai_chat_window = AIChatWindow(self.sprites[(True, "idle")].pixmap, self)
        win = self._ai_chat_window
        if not win.isVisible():
            win.reload()
            win.open_at(*self._popup_pos(win.width(), win.height()))
        else:
            win.raise_()
            win.activateWindow()
        # 没设置 AI 时不再自动弹出设置窗口：聊天框里已经有提示，想设置时点「⚙️ AI 设置」即可

    def open_ai_settings(self) -> None:
        win = self._alive(self._ai_settings_window)
        if win is not None:
            win.raise_()
            win.activateWindow()
            return
        win = AISettingsWindow(self.sprites[(True, "idle")].pixmap, self)
        win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._ai_settings_window = win
        win.adjustSize()
        x, y = self._popup_pos(win.width(), win.height())
        chat = self._alive(self._ai_chat_window)
        if chat is not None:     # 别正好盖住聊天框
            work = self._current_work_area()
            x = chat.x() - win.width() - 8 if chat.x() - win.width() - 8 >= work.x() else chat.x() + chat.width() + 8
            x = max(work.x() + 10, min(work.x() + work.width() - win.width() - 10, x))
            y = max(work.y() + 10, min(work.y() + work.height() - win.height() - 10, chat.y()))
        win.open_at(x, y)

    def open_gacha(self) -> None:
        if self._gacha_window is None:
            self._gacha_window = GachaWindow(self.sprites[(True, "idle")].pixmap, self)
        win = self._gacha_window
        win.set_msg("")
        win.refresh()
        work = self._current_work_area()
        max_h = work.height() - 40
        win.open_at(*self._popup_pos(win.width(), min(max_h, 560)), max_h)

    def buy_item(self, item_id: str) -> Tuple[bool, str]:
        item = SHOP_BY_ID.get(item_id)
        if item is None:
            return False, "没有这件商品哦"
        if item.gacha:
            return False, f"{item.name} 是扭蛋限定，只能从扭蛋机里抽到哦🎰"
        permanent = item.kind in ("toy", "title", "theme")
        if permanent and item_id in self.owned:
            return False, f"{item.name} 已经买过啦"
        if self.coins < item.price:
            return False, f"金币不够呀，还差 🪙{item.price - self.coins}"
        self.coins -= item.price
        if permanent:
            self.owned.append(item_id)
            if item.kind == "title":
                self.equipped_title = item_id
            elif item.kind == "theme":
                self.bubble_theme = item_id
        else:
            self.inventory[item_id] = self.inventory.get(item_id, 0) + 1
        self._spawn_float_text(f"🪙-{item.price}", QColor("#9A7A50"), offset_x=0.0, delay_y=30.0)
        self._bump("purchases")
        log.info("购买 %s（-%d），剩 %d", item_id, item.price, self.coins)
        if item.kind == "toy":
            line = f"买到{item.name}啦！去「陪她玩耍」里找它吧♪"
        elif item.kind == "title":
            line = f"新称号{item.name}已经戴上啦✨"
        elif item.kind == "theme":
            line = f"换上{item.name}啦，好看吗？"
        else:
            line = random.choice(["谢谢惠顾~放进背包啦♪", f"{item.icon} 收好啦！", "嘿嘿，又买了好东西~"])
        if self._pet_can_talk_or_idle():
            self._show_bubble(line, duration=2.2)
            self._trigger_jelly(0.12)
        play_sound_if_exists("bell.wav")
        self._refresh_economy_windows()
        self._save_state()
        return True, line

    def feed_from_bag(self, food_id: str) -> Tuple[bool, str]:
        item = SHOP_BY_ID.get(food_id)
        if item is None or item.kind != "food":
            return False, "这个不能吃哦"
        if self.inventory.get(food_id, 0) <= 0:
            self._show_bubble(f"背包里没有{item.name}啦…\n去小卖部买一点吧🛒", duration=2.6)
            return False, f"背包里没有{item.name}了"
        if self.active_prop is not None:
            self._show_bubble("等我吃完这个嘛~", duration=1.6)
            return False, "她还在吃上一个呢，等一下下"
        if self.state in (STATE_LIFTED, STATE_FALLING, STATE_WINDOW_HOP):
            return False, "她现在腾不出手~"
        self.inventory[food_id] -= 1
        if self.inventory[food_id] <= 0:
            del self.inventory[food_id]
        self._give_prop(food_id)
        self._refresh_economy_windows()
        self._save_state()
        return True, f"递给她{item.name}啦"

    def use_item(self, item_id: str) -> Tuple[bool, str]:
        item = SHOP_BY_ID.get(item_id)
        if item is None:
            return False, "没有这件东西哦"
        if item.kind == "food":
            return self.feed_from_bag(item_id)
        if self.inventory.get(item_id, 0) <= 0:
            return False, f"背包里没有{item.name}了"
        if item_id == "makeup":
            return False, "补签卡不用手动用：漏签时会自动帮你补上"
        self.inventory[item_id] -= 1
        if self.inventory[item_id] <= 0:
            del self.inventory[item_id]
        if item_id == "candy":
            self._add_stats(mood_delta=30)
            self._show_bubble("甜甜的~心情一下子变好啦🍭", duration=2.4)
            self._trigger_happy(duration=1.6, hops=1)
            msg = "她吃了心情棒棒糖，心情 +30"
        else:   # double
            self.double_coin_until = max(time.time(), self.double_coin_until) + DOUBLE_COIN_SECONDS
            self._show_bubble("双倍金币时间开始！💰\n接下来赚的金币都翻倍哦", duration=3.0)
            self._spawn_golden_stars(count=8)
            msg = f"双倍金币生效到 {datetime.datetime.fromtimestamp(self.double_coin_until):%H:%M}"
        play_sound_if_exists("bell.wav")
        log.info("使用道具 %s", item_id)
        self._refresh_economy_windows()
        self._save_state()
        return True, msg

    def toggle_equip(self, item_id: str) -> Tuple[bool, str]:
        """装备/卸下称号或气泡主题；item_id 为 "th_default" 表示换回默认气泡。"""
        if item_id == "th_default":
            self.bubble_theme = ""
            self._show_bubble("换回圣诞红气泡啦~", duration=2.0)
            self._refresh_economy_windows()
            self._save_state()
            return True, "已换回默认气泡"
        item = SHOP_BY_ID.get(item_id)
        if item is None or item_id not in self.owned or item.kind not in ("title", "theme"):
            return False, "还没有这件装饰哦"
        if item.kind == "title":
            self.equipped_title = "" if self.equipped_title == item_id else item_id
            msg = f"戴上称号{item.name}" if self.equipped_title else "已卸下称号"
        else:
            self.bubble_theme = "" if self.bubble_theme == item_id else item_id
            msg = f"换上{item.name}" if self.bubble_theme else "换回默认气泡"
            self._show_bubble("这个颜色怎么样？♪", duration=2.0)
        self._refresh_economy_windows()
        self._save_state()
        return True, msg

    def _quest_bucket(self, scope: str) -> Dict[str, object]:
        today = datetime.date.today()
        key = today.isoformat() if scope == "daily" else week_key(today)
        b = self.quest_state.get(scope)
        if not isinstance(b, dict) or b.get("key") != key:
            b = {"key": key, "claimed": [], "notified": [], "bonus": False}
            self.quest_state[scope] = b
        return b

    def quest_list(self, scope: str) -> List[Tuple[Quest, int, str]]:
        """[(任务, 当前进度, 状态)]，状态：doing 进行中 / ready 可领取 / claimed 已领取。"""
        today = datetime.date.today()
        if scope == "daily":
            quests = daily_quests(today)
            src = self.daily.get(today.isoformat(), {})
        else:
            quests = weekly_quests(today)
            src = sum_week(self.daily, week_start(today))
        b = self._quest_bucket(scope)
        out = []
        for q in quests:
            prog = int(min(q.goal, float(src.get(q.key, 0) or 0)))
            status = "claimed" if q.id in b["claimed"] else ("ready" if prog >= q.goal else "doing")
            out.append((q, prog, status))
        return out

    def daily_bonus_status(self) -> str:
        b = self._quest_bucket("daily")
        if b.get("bonus"):
            return "claimed"
        return "ready" if all(s == "claimed" for _q, _p, s in self.quest_list("daily")) else "doing"

    def quests_claimable(self) -> int:
        n = sum(1 for sc in ("daily", "weekly") for _q, _p, s in self.quest_list(sc) if s == "ready")
        return n + (1 if self.daily_bonus_status() == "ready" else 0)

    def claim_quest(self, scope: str, quest_id: str) -> Tuple[bool, str]:
        for q, _prog, status in self.quest_list(scope):
            if q.id != quest_id:
                continue
            if status != "ready":
                return False, "这个任务还没完成哦" if status == "doing" else "已经领过啦"
            self._quest_bucket(scope)["claimed"].append(q.id)
            got = self._earn_coins(q.reward, f"任务 {q.id}")
            self._bump("quests_done")
            self._show_bubble(f"任务完成！拿到 🪙{got} 金币~", duration=2.2)
            self._trigger_happy(duration=1.4, hops=1) if self.state in (STATE_IDLE, STATE_SITTING) else None
            play_sound_if_exists("bell.wav")
            self._refresh_economy_windows()
            self._save_state()
            return True, f"领取了 🪙{got}"
        return False, "找不到这个任务"

    def claim_daily_bonus(self) -> Tuple[bool, str]:
        if self.daily_bonus_status() != "ready":
            return False, "今天的每日任务还没全部领完哦"
        self._quest_bucket("daily")["bonus"] = True
        got = self._earn_coins(DAILY_ALL_BONUS, "每日全勤")
        self._show_bubble(f"今天的任务全部完成！额外奖励 🪙{got}✨", duration=2.6)
        self._spawn_golden_stars(count=8)
        play_sound_if_exists("happy.wav")
        self._refresh_economy_windows()
        self._save_state()
        return True, f"领取了全勤奖励 🪙{got}"

    def _check_quest_notify(self) -> None:
        """任务刚完成时她提醒一句（等她空闲再说，不打断别的气泡）。"""
        if not self._pet_can_talk() or self._in_quiet_hours():
            return
        for scope in ("daily", "weekly"):
            b = self._quest_bucket(scope)
            for q, _prog, status in self.quest_list(scope):
                if status == "ready" and q.id not in b["notified"]:
                    b["notified"].append(q.id)
                    self._show_bubble(f"任务「{q.text}」完成啦！\n右键点「任务」领 🪙{q.reward} 吧~", duration=3.4)
                    self._trigger_jelly(0.10)
                    return

    def open_shop(self, tab: str = "") -> None:
        if self._shop_window is None:
            self._shop_window = ShopWindow(self.sprites[(True, "idle")].pixmap, self)
        win = self._shop_window
        if tab:
            win.tab = tab
        win.set_msg("")
        win.refresh()
        work = self._current_work_area()
        max_h = work.height() - 40
        win.open_at(*self._popup_pos(win.width(), min(max_h, 560)), max_h)

    def open_quests(self) -> None:
        if self._quest_window is None:
            self._quest_window = QuestWindow(self.sprites[(True, "idle")].pixmap, self)
        win = self._quest_window
        win.set_msg("")
        win.refresh()
        work = self._current_work_area()
        max_h = work.height() - 40
        win.open_at(*self._popup_pos(win.width(), min(max_h, 560)), max_h)

    # --- 自动睡觉 / 欢迎回来 / 深夜打瞌睡 ---

    SLEEP_AFTER_IDLE = 600.0   # 离开电脑 10 分钟后睡着
    YAWN_AFTER_IDLE = 480.0    # 8 分钟时先打个哈欠

    def _check_sleep(self) -> None:
        idle = user_idle_seconds()
        now = time.time()
        if self.state == STATE_SLEEPING:
            if idle < 2.0:
                self._wake_up(welcome=True)
            return
        if idle < 60.0:
            self._yawned = False
        if self.pomo_phase == "focus" or not self._pet_can_talk_or_idle():
            return
        if idle >= self.SLEEP_AFTER_IDLE:
            self._fall_asleep(away_since=now - idle)
            return
        if idle >= self.YAWN_AFTER_IDLE and not self._yawned and self.speech_bubble is None:
            self._yawned = True
            self._show_bubble("哈啊~有点困了…你去哪儿啦？", duration=3.0)
            self._trigger_jelly(0.10)
            return
        # 深夜（23 点到 5 点）你还在用电脑：她偶尔撑不住打瞌睡，每 20 分钟最多一次
        hour = datetime.datetime.now().hour
        if (hour >= 23 or hour < 5) and idle < 30.0 and now - self._last_doze_ts > 1200.0 \
                and not self._in_quiet_hours() \
                and self._pet_can_talk() and self.state in (STATE_IDLE, STATE_SITTING):
            self._last_doze_ts = now
            self.doze_timer = 2.6
            self._show_bubble("呼…zzZ…", duration=2.0)

    def _pet_can_talk_or_idle(self) -> bool:
        return self.active_prop is None and self.state in (STATE_IDLE, STATE_SITTING, STATE_CORNER, STATE_WALK)

    def _fall_asleep(self, away_since: float) -> None:
        stop_sound()
        self._sleep_started_ts = away_since
        self.state = STATE_SLEEPING
        self.play_timer = 2.0
        self.happy_timer = 0.0
        self.speech_bubble = None
        self._trigger_jelly(0.10)
        log.info("你离开了电脑，Kotone 睡着了")

    def _wake_up(self, welcome: bool) -> None:
        self.state = STATE_SITTING if self.sit_mode else (STATE_CORNER if self.corner_mode else STATE_IDLE)
        self.tilt_angle = 0.0
        self.particles = [p for p in self.particles if p.kind != "zzz"]
        self._trigger_happy(duration=1.8, hops=1)
        self._trigger_jelly(0.18)
        self._spawn_hearts(count=3)
        if welcome:
            away_min = max(1, int((time.time() - self._sleep_started_ts) / 60))
            hour = datetime.datetime.now().hour
            name = f"，{self.user_name}" if self.user_name else ""
            if hour >= 23 or hour < 5:
                msg = f"{self._name_prefix()}这么晚还回来呀…\n忙完就早点睡哦🌙"
            elif away_min < 30:
                msg = f"欢迎回来{name}~ 你离开了 {away_min} 分钟，\n我刚刚眯了一小会儿♪"
            elif away_min < 120:
                msg = f"欢迎回来{name}！你离开了 {away_min} 分钟，\n我都睡着啦~"
            else:
                msg = f"终于回来啦{name}！我睡了好大一觉…\n好想你♡"
            self._show_bubble(msg, duration=3.6)
            self._add_stats(mood_delta=3, affection_delta=1, show_popup=False)
            self._bump("welcomes")
            play_sound_if_exists("happy.wav")
        log.info("Kotone 醒来")

    # --- 每日签到 + 节日彩蛋 ---

    def _check_daily_checkin(self) -> None:
        today = datetime.date.today()
        today_s = today.isoformat()
        if self.last_checkin == today_s:
            return
        # 等她空闲、并且人在电脑前时再打招呼（过零点时人可能已经睡了）；首次见面对话框开着时先不打扰
        if not self.name_asked or self._dialog_open() or not self._pet_can_talk() or user_idle_seconds() > 60:
            return   # 第一次见面还没问称呼时，先等对话框答完再签到

        try:
            prev = datetime.date.fromisoformat(self.last_checkin) if self.last_checkin else None
        except ValueError:
            prev = None
        gap = (today - prev).days if prev else None
        # 漏签了几天：背包里补签卡够的话自动补上，连续签到不断
        used_makeup = 0
        streak_gap = gap
        if gap is not None and 2 <= gap <= 8 and self.checkin_streak > 0 \
                and self.inventory.get("makeup", 0) >= gap - 1:
            used_makeup = gap - 1
            self.inventory["makeup"] -= used_makeup
            if self.inventory["makeup"] <= 0:
                del self.inventory["makeup"]
            streak_gap = 1
        self.checkin_streak = self.checkin_streak + 1 if streak_gap == 1 else 1
        self.checkin_total += 1
        self.last_checkin = today_s
        self._today_daily()["checkin"] = 1
        self.stats["best_streak"] = max(float(self.stats.get("best_streak", 0)), float(self.checkin_streak))

        reward = min(3 + (self.checkin_streak - 1), 10)
        week_bonus = 10 if self.checkin_streak % 7 == 0 else 0
        holiday = get_holiday(today)

        if holiday is not None:
            greet = self._name_prefix() + holiday[1]
        elif gap is None:
            greet = f"{self._name_prefix()}第一次签到！以后每天都要来看我哦♡"
        elif gap >= 3:
            greet = f"好久不见{('，' + self.user_name) if self.user_name else ''}！整整 {gap} 天没见，好想你呀♡"
        else:
            greet = self._name_prefix() + time_greeting(datetime.datetime.now())

        old_tier, _, _, _ = get_affection_tier(self.affection)
        self._add_stats(mood_delta=10, affection_delta=reward + week_bonus)
        new_tier, new_title, _, _ = get_affection_tier(self.affection)

        lines = [greet, f"📅 签到成功！连续 {self.checkin_streak} 天 · 累计 {self.checkin_total} 天"]
        if used_makeup:
            lines.append(f"📅 自动用了 {used_makeup} 张补签卡，连续签到没断~")
        for k, n in CHECKIN_GIFT.items():
            self.inventory[k] = self.inventory.get(k, 0) + n
        coins = self._earn_coins(10 + 2 * min(self.checkin_streak, 7), "签到", popup=False)
        gift = " + ".join(f"{SHOP_BY_ID[k].icon}×{n}" for k, n in CHECKIN_GIFT.items())
        lines.append(f"🪙 签到奖励 {coins} 金币，零食 {gift} 放进背包啦")
        if week_bonus:
            lines.append(f"🎉 连续签到满 {self.checkin_streak} 天，额外好感+{week_bonus}！")
        if new_tier > old_tier:
            lines.append(f"✨好感度升级 → {new_title}")
        self._show_bubble("\n".join(lines), duration=6.0)
        self._trigger_happy(duration=2.2, hops=2 if week_bonus else 1)
        self._spawn_hearts(count=3)
        if week_bonus:
            self._spawn_golden_stars(count=8)
        play_sound_if_exists("bell.wav")
        log.info("每日签到：连续 %d 天，累计 %d 天", self.checkin_streak, self.checkin_total)
        if (today.month, today.day) == (12, 25):
            self._bump("xmas")
        self._check_achievements()      # 签到 / 连续签到类成就
        self._maybe_weekly_popup()      # 新的一周第一次见面：弹出上周小结

        if holiday is not None and holiday[2]:
            effect, name = holiday[2], holiday[0]
            QTimer.singleShot(6500, lambda: self._play_holiday_effect(effect, name))

    def _play_holiday_effect(self, effect: str, name: str) -> None:
        if self._hidden_for_fullscreen or self.state == STATE_LIFTED:
            return
        if effect == "snow":
            self._start_snow()
        elif effect == "fireworks":
            self._fireworks_first_line = f"{name}快乐！一起放烟花🎆"
            self._play_fireworks()
        elif effect == "bubbles":
            self._play_bubbles()
        elif effect == "hearts":
            self._trigger_happy(duration=2.0, hops=2)
            self._spawn_hearts(count=6)

    # --- 待办提醒 ---

    def _check_todos(self) -> None:
        if not self._ringing_loaded:
            # 上次退出时还没处理的提醒，启动后重新弹出来
            self._ringing_loaded = True
            for it in self.todo_store.ringing_items():
                self._enqueue_reminder(it, True, self.todo_store.effective_time(it))

        fired = self.todo_store.collect_due()
        for it, missed, when in fired:
            self._enqueue_reminder(it, missed, when)
        if fired:
            log.info("待办到点：%s", ", ".join(it["title"] for it, _, _ in fired))
            self._refresh_todo_window()

        card_visible = self._reminder_card is not None and self._reminder_card.isVisible()
        if self._reminder_queue and not card_visible:
            self._show_next_reminder(announce=True)
        elif card_visible and fired:
            self._show_next_reminder(announce=False)  # 更新“后面还有 N 条”

    def _enqueue_reminder(self, it: dict, missed: bool, when: datetime.datetime) -> None:
        if any(e["id"] == it["id"] for e in self._reminder_queue):
            return
        self._reminder_queue.append({
            "id": it["id"],
            "title": it["title"],
            "repeat": it["repeat"],
            "when_text": friendly_time(when),
            "missed": missed,
        })

    def _show_next_reminder(self, announce: bool) -> None:
        if not self._reminder_queue:
            if self._reminder_card is not None:
                self._reminder_card.hide()
            return
        entry = self._reminder_queue[0]
        if self._reminder_card is None:
            self._reminder_card = ReminderCard(
                self.sprites[(True, "idle")].pixmap, self._on_reminder_done, self._on_reminder_snooze
            )
        card = self._reminder_card
        card.show_reminder(entry, len(self._reminder_queue) - 1)
        card.adjustSize()
        if announce or not card.isVisible():
            card.move(*self._popup_pos(card.width(), card.height()))
        card.show()
        card.raise_()
        if announce:
            if self._hidden_by_user:
                self.toggle_visibility_by_user()   # 藏起来时有待办到点：出来提醒
            if self.state in (STATE_SLEEPING, STATE_NAPPING):
                self._wake_up(welcome=False)
            play_sound_if_exists("bell.wav")
            if self.state not in (STATE_LIFTED, STATE_FALLING):
                self._trigger_happy(duration=2.0, hops=2)
            self._trigger_jelly(0.2)
            self._spawn_golden_stars(count=4)
            self._show_bubble(f"🔔 {self._name_prefix()}到时间啦：「{entry['title']}」", duration=4.0)

    def _on_reminder_done(self) -> None:
        if not self._reminder_queue:
            self._show_next_reminder(announce=False)
            return
        entry = self._reminder_queue.pop(0)
        self.todo_store.complete(entry["id"], from_ring=True)
        self._celebrate_todo_done()
        self._refresh_todo_window()
        self._show_next_reminder(announce=False)

    def _on_reminder_snooze(self) -> None:
        if not self._reminder_queue:
            self._show_next_reminder(announce=False)
            return
        entry = self._reminder_queue.pop(0)
        self.todo_store.snooze(entry["id"], 10)
        self._show_bubble(f"好哒，10 分钟后再提醒你「{entry['title']}」~", duration=2.8)
        self._trigger_jelly(0.12)
        self._refresh_todo_window()
        self._show_next_reminder(announce=False)

    def _celebrate_todo_done(self) -> None:
        self._bump("todos_done")
        self._add_stats(mood_delta=5, affection_delta=2)
        if self._today_daily().get("todos_done", 0) <= TODO_COIN_DAILY_CAP:   # 每天前 10 项有金币，防刷
            self._earn_coins(COIN_TODO, "完成待办")
        self._trigger_happy(duration=1.8, hops=1)
        self._spawn_hearts(count=3)
        self._show_bubble(random.choice([
            "完成啦！你真棒✨",
            "又搞定一件事♪ 摸摸头~",
            "效率超高！奖励你一颗小星星⭐",
            "好厉害！今天也在认真生活呢♡",
        ]), duration=2.6)
        play_sound_if_exists("happy.wav")

    def _drop_from_reminder_queue(self, item_id: str) -> None:
        before = len(self._reminder_queue)
        self._reminder_queue = [e for e in self._reminder_queue if e["id"] != item_id]
        if len(self._reminder_queue) != before:
            self._show_next_reminder(announce=False)

    def open_todo_window(self, prefill: str = "") -> None:
        if self._todo_window is None:
            self._todo_window = TodoWindow(
                self.todo_store,
                self.sprites[(True, "idle")].pixmap,
                on_added=self._on_todo_added,
                on_completed=self._on_todo_completed_in_window,
                on_deleted=self._drop_from_reminder_queue,
            )
        win = self._todo_window
        win.refresh()
        win.adjustSize()
        if not win.isVisible():
            win.open_at(*self._popup_pos(win.width(), win.height()))
        else:
            win.raise_()
            win.activateWindow()
        if prefill:
            win.title_edit.setText(prefill)
            win.title_edit.setFocus()
            win.title_edit.selectAll()

    def _refresh_todo_window(self) -> None:
        if self._todo_window is not None and self._todo_window.isVisible():
            self._todo_window.refresh()

    def _on_todo_added(self, item: dict) -> None:
        due = self.todo_store.effective_time(item)
        tag = REPEAT_TAGS.get(item["repeat"])
        extra = f"（{tag}）" if tag else ""
        self._show_bubble(f"记下啦！{friendly_time(due)}{extra}\n我会提醒你「{item['title']}」♪", duration=3.2)
        self._trigger_jelly(0.14)
        self._spawn_hearts(count=2)
        self._add_stats(affection_delta=1, show_popup=False)
        play_sound_if_exists("poke_2.wav")

    def _on_todo_completed_in_window(self, item: dict) -> None:
        self._drop_from_reminder_queue(item["id"])
        self._celebrate_todo_done()

    def _upcoming_todo_hint(self) -> Optional[str]:
        nxt = self.todo_store.next_upcoming()
        if nxt is None:
            return None
        when = self.todo_store.effective_time(nxt)
        minutes = (when - datetime.datetime.now()).total_seconds() / 60.0
        if 0 < minutes <= 60:
            return f"⏰ {when.strftime('%H:%M')} 有「{nxt['title']}」哦，别忘啦~"
        return None

    # --- 番茄钟 ---

    def start_pomodoro(self) -> None:
        if self.pomo_phase == "focus":
            return
        if self.state in (STATE_DANCING, STATE_PLAY_YARN, STATE_FIREWORKS, STATE_BUBBLES, STATE_NAPPING):
            stop_sound()
        self.pomo_phase = "focus"
        self.pomo_end_ts = time.time() + self.POMO_FOCUS_MIN * 60
        self._pomo_prev_sit = self.sit_mode
        if not self.sit_mode:
            self._toggle_sit_mode()
        self._show_bubble(f"开始专注 {self.POMO_FOCUS_MIN} 分钟！\n我会安安静静陪着你🍅", duration=3.2)
        self._trigger_jelly(0.14)
        play_sound_if_exists("bell.wav")
        log.info("番茄钟开始")

    def _restore_sit_after_pomodoro(self) -> None:
        if self.sit_mode != self._pomo_prev_sit:
            self._toggle_sit_mode()

    def stop_pomodoro(self) -> None:
        if self.pomo_phase is None:
            return
        was_focus = self.pomo_phase == "focus"
        self.pomo_phase = None
        if was_focus:
            self._restore_sit_after_pomodoro()
        self._show_bubble("番茄钟停下啦~想继续的时候随时叫我♡", duration=2.6)
        self._trigger_jelly(0.10)

    def _check_pomodoro(self) -> None:
        if self.pomo_phase is None or time.time() < self.pomo_end_ts:
            return
        now = time.time()
        if self.pomo_phase == "focus":
            today = datetime.date.today().isoformat()
            if self.pomo_date != today:
                self.pomo_date = today
                self.pomo_count = 0
            self.pomo_count += 1
            self._bump("focus_min", self.POMO_FOCUS_MIN)
            self._bump("pomodoros")
            self.pomo_phase = "break"
            self.pomo_end_ts = now + self.POMO_BREAK_MIN * 60
            self._restore_sit_after_pomodoro()
            self._add_stats(mood_delta=8, affection_delta=3)
            self._earn_coins(COIN_POMODORO, "番茄钟")
            self._show_bubble(
                f"{self._name_prefix()}专注完成🍅 今天第 {self.pomo_count} 个啦！\n休息 {self.POMO_BREAK_MIN} 分钟，喝口水伸个懒腰吧☕",
                duration=5.0,
            )
            self._trigger_happy(duration=2.2, hops=2)
            self._spawn_hearts(count=3)
            self._spawn_golden_stars(count=6)
            play_sound_if_exists("bell.wav")
            log.info("番茄钟专注完成，今天第 %d 个", self.pomo_count)
        else:
            self.pomo_phase = None
            self._show_bubble("休息结束啦！要再来一个番茄吗？\n（右键 → 小助手 → 开始专注）", duration=4.5)
            self._trigger_happy(duration=1.5, hops=1)
            play_sound_if_exists("bell.wav")

    def _pomodoro_today_count(self) -> int:
        return self.pomo_count if self.pomo_date == datetime.date.today().isoformat() else 0

    # --- 喝水 / 久坐提醒 ---

    WATER_LINES = (
        "💧 该喝水啦！小口小口慢慢喝~",
        "💧 喝杯水休息一下吧，我陪你一起喝热可可☕",
        "💧 补充水分时间到！身体会谢谢你的♡",
    )
    SIT_LINES = (
        "🧍 坐了好久啦，站起来伸个懒腰吧~",
        "🧍 起来活动一下肩膀和脖子吧！",
        "🧍 去走两步、看看远处，眼睛也休息一下~",
    )

    def _check_health_reminders(self) -> None:
        now = time.time()
        idle = user_idle_seconds()
        # 人离开电脑 5 分钟以上，说明已经起来活动过了，久坐重新计时
        if self.sit_interval_min > 0 and idle >= 300:
            self.next_sit_ts = now + self.sit_interval_min * 60
        if self.pomo_phase == "focus" or idle >= 120 or not self._pet_can_talk() or self._in_quiet_hours():
            return  # 专注中、勿扰时段不打扰；人不在就等回来再说
        if self.water_interval_min > 0 and now >= self.next_water_ts:
            self.next_water_ts = now + self.water_interval_min * 60
            self._health_remind(random.choice(self.WATER_LINES), "💧", QColor("#1E88E5"))
        elif self.sit_interval_min > 0 and now >= self.next_sit_ts:
            self.next_sit_ts = now + self.sit_interval_min * 60
            self._health_remind(random.choice(self.SIT_LINES), "🧍", QColor("#43A047"))

    def _health_remind(self, text: str, icon: str, color: QColor) -> None:
        if text.startswith(icon):   # “💧 该喝水啦” -> “💧 小明，该喝水啦”
            text = f"{icon} {self._name_prefix()}{text[len(icon):].lstrip()}"
        self._show_bubble(text, duration=4.5)
        self._trigger_happy(duration=1.6, hops=1)
        self._spawn_float_text(icon, color)
        play_sound_if_exists("bell.wav")

    def _set_water_interval(self, minutes: int) -> None:
        self.water_interval_min = minutes
        self.next_water_ts = time.time() + max(1, minutes) * 60
        self._save_state()
        self._show_bubble(f"好哒，每 {minutes} 分钟提醒你喝水💧" if minutes else "喝水提醒已关闭~", duration=2.4)

    def _set_sit_interval(self, minutes: int) -> None:
        self.sit_interval_min = minutes
        self.next_sit_ts = time.time() + max(1, minutes) * 60
        self._save_state()
        self._show_bubble(f"好哒，坐满 {minutes} 分钟我就叫你起来活动🧍" if minutes else "久坐提醒已关闭~", duration=2.4)

    # --- 开机自启动 ---

    def _set_autostart_enabled(self, enable: bool) -> None:
        if (read_autostart_value() is not None) == enable:
            self._show_bubble("开机自启动已经是开启的啦~" if enable else "开机自启动本来就是关闭的哦~", duration=2.2)
            return
        if set_autostart(enable):
            self._show_bubble("以后开机我就会自动出现啦♡" if enable else "已关闭开机自启动~\n想我的时候再手动叫我哦", duration=2.8)
            log.info("开机自启动：%s", "开启" if enable else "关闭")
        else:
            self._show_bubble("设置开机自启动失败了…详情写在 kotone.log 里", duration=3.0)
        self._rebuild_tray_menu()

    # --- 菜单构建辅助 ---

    def _build_choice_menu(self, parent: QMenu, title: str, options, current, setter) -> QMenu:
        """二选一/多选一子菜单：当前选项前显示 ●，其他显示 ○，一眼就能看出现在的状态。"""
        sub = create_styled_menu(parent, title)
        for text, val in options:
            a = QAction(("●  " if val == current else "○  ") + text, sub)
            a.triggered.connect(lambda _c=False, v=val: setter(v))
            sub.addAction(a)
        return sub

    def _build_interval_menu(self, parent: QMenu, icon: str, name: str, current: int, setter) -> QMenu:
        label = f"每 {current} 分钟" if current else "关闭"
        options = (("关闭", 0), ("每 30 分钟", 30), ("每 45 分钟", 45), ("每 60 分钟", 60), ("每 90 分钟", 90))
        return self._build_choice_menu(parent, f"{icon} {name}：{label}", options, current, setter)

    def _build_autostart_menu(self, parent: QMenu) -> QMenu:
        enabled = read_autostart_value() is not None
        return self._build_choice_menu(
            parent,
            f"🚀 开机自启动：{'已开启' if enabled else '已关闭'}",
            (("开启：开机后自动出现", True), ("关闭：不自动启动", False)),
            enabled,
            self._set_autostart_enabled,
        )

    def _build_assistant_menu(self, parent: QMenu) -> QMenu:
        helper = create_styled_menu(parent, "⏰ 小助手")

        nxt = self.todo_store.next_upcoming()
        if self._reminder_queue:
            info = f"🔔 有 {len(self._reminder_queue)} 条提醒等你处理"
        elif nxt is not None:
            info = f"下一个：{friendly_time(self.todo_store.effective_time(nxt))} {nxt['title']}"
        else:
            info = "暂时没有待办~"
        info_act = QAction(info, helper)
        info_act.setEnabled(False)
        helper.addAction(info_act)

        act_todo = QAction("📝 打开待办小本本", helper)
        act_todo.triggered.connect(lambda _c=False: self.open_todo_window())
        helper.addAction(act_todo)
        helper.addSeparator()

        if self.pomo_phase is None:
            done = self._pomodoro_today_count()
            label = f"🍅 开始专注 {self.POMO_FOCUS_MIN} 分钟" + (f"（今天已完成 {done} 个）" if done else "")
            act_pomo = QAction(label, helper)
            act_pomo.triggered.connect(self.start_pomodoro)
        else:
            remain = max(0, int(self.pomo_end_ts - time.time()))
            phase = "专注中" if self.pomo_phase == "focus" else "休息中"
            act_pomo = QAction(f"⏹ 结束番茄钟（{phase} {remain // 60:02d}:{remain % 60:02d}）", helper)
            act_pomo.triggered.connect(self.stop_pomodoro)
        helper.addAction(act_pomo)
        helper.addSeparator()

        helper.addMenu(self._build_interval_menu(helper, "💧", "喝水提醒", self.water_interval_min,
                                                 self._set_water_interval))
        helper.addMenu(self._build_interval_menu(helper, "🧍", "久坐提醒", self.sit_interval_min,
                                                 self._set_sit_interval))
        helper.addSeparator()

        checkin_act = QAction(f"📅 已连续签到 {self.checkin_streak} 天 · 累计 {self.checkin_total} 天", helper)
        checkin_act.setEnabled(False)
        helper.addAction(checkin_act)

        helper.addMenu(self._build_autostart_menu(helper))
        helper.addMenu(self._build_choice_menu(
            helper,
            f"🎵 听歌律动：{'已开启' if self.music_groove else '已关闭'}",
            (("开启：放歌时跟着节奏摇摆", True), ("关闭：听歌时不动", False)),
            self.music_groove,
            self._set_music_groove,
        ))
        return helper

    def _paint_pomodoro_badge(self, painter: QPainter, ax: float, ay: float, draw_w: float, draw_h: float) -> None:
        remain = max(0, int(math.ceil(self.pomo_end_ts - time.time())))
        mm, ss = divmod(remain, 60)
        focus = self.pomo_phase == "focus"
        text = f"{'🍅' if focus else '☕'} {mm:02d}:{ss:02d}"
        painter.save()
        _f9 = QFont("Microsoft YaHei UI", 9, QFont.Weight.Bold)
        if sys.platform != "win32":
            _f9.setFamilies(["Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI"])
        painter.setFont(_f9)
        fm = painter.fontMetrics()
        w = fm.horizontalAdvance(text) + 16
        h = fm.height() + 6
        x = min(self._canvas_w - w - 4.0, ax + draw_w * 0.36)
        y = ay - draw_h * 0.42
        rect = QRectF(x, y, w, h)
        path = QPainterPath()
        path.addRoundedRect(rect, h / 2.0, h / 2.0)
        painter.fillPath(path, QColor(255, 251, 248, 238))
        painter.setPen(QPen(QColor("#E25B67") if focus else QColor("#43A047"), 1.5))
        painter.drawPath(path)
        painter.setPen(QColor("#C62839") if focus else QColor("#2E7D32"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    def _begin_random_walk(self) -> None:
        self._pending_hop = None
        # 坐在窗口上时，偶尔去看看旁边有没有更低的窗口可以跳过去
        if self.perch_hwnd is not None and random.random() < WINDOW_HOP_CHANCE:
            hop = self._find_window_hop()
            if hop is not None:
                self._pending_hop = hop
                if abs(hop["take_x"] - self.anchor_x) <= 3.0:
                    self._pending_hop = None
                    if self._start_window_hop(hop):
                        return
                else:
                    self.walk_target_x = hop["take_x"]
                    self.facing_right = hop["take_x"] > self.anchor_x
                    self.walk_phase = 0.0
                    self.state = STATE_WALK
                    if random.random() < 0.5 and self.speech_bubble is None:
                        self._show_bubble(random.choice(["那边的窗口看起来好好玩~", "我要跳过去啦！", "嘿嘿，去隔壁串门~"]), duration=1.8)
                    return

        _floor, lo, hi = self._ground()
        margin = self._perch_margin() if self.perch_hwnd is not None else max(60.0, self.display_height * 0.42)
        min_x = lo + margin
        max_x = hi - margin
        if max_x - min_x < 120.0:
            self.idle_wait_timer = 5.0
            return

        # 选取距离当前位置 120 ~ 460 px 的目标点
        step = random.uniform(120.0, 460.0)
        if self.anchor_x - min_x < 140.0:
            direction = 1.0
        elif max_x - self.anchor_x < 140.0:
            direction = -1.0
        else:
            direction = random.choice([-1.0, 1.0])

        target = float(np.clip(self.anchor_x + direction * step, min_x, max_x))
        if abs(target - self.anchor_x) < 40.0:
            self.idle_wait_timer = random.uniform(2.5, 5.0)
            return

        self.walk_target_x = target
        self.facing_right = target > self.anchor_x
        self.walk_phase = 0.0
        self.state = STATE_WALK

    def _show_bubble(self, text: str, duration: float = 1.6) -> None:
        self.speech_bubble = SpeechBubble(text=text, life=0.0, max_life=duration)

    def _spawn_firework_burst(self, cx: float, cy: float, palette: List[QColor]) -> None:
        """在头顶空中绽放一朵绚丽的圣诞烟花粒子环。"""
        scale = self.display_height / 180.0
        ring_count = 16
        for i in range(ring_count):
            ang = (math.tau * i / ring_count) + random.uniform(-0.12, 0.12)
            spd = random.uniform(68.0, 125.0) * scale
            self.particles.append(
                Particle(
                    kind="star" if i % 3 == 0 else "spark",
                    x=cx,
                    y=cy,
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd - 12.0 * scale,
                    size=random.uniform(7.0, 12.5) * scale,
                    life=0.0,
                    max_life=random.uniform(0.80, 1.20),
                    phase=random.uniform(0.0, math.tau),
                    rotation=random.uniform(0.0, 360.0),
                    rot_speed=random.uniform(-200.0, 200.0),
                    color=palette[i % len(palette)],
                )
            )

    def _spawn_soap_bubbles(self, count: int = 4) -> None:
        """从嘴边吹出晶莹彩虹肥皂泡。"""
        scale = self.display_height / 180.0
        palette = [QColor("#90CAF9"), QColor("#F48FB1"), QColor("#CE93D8"), QColor("#80DEEA"), QColor("#FFF59D")]
        mouth_y = -self.display_height * 0.42
        for i in range(count):
            self.particles.append(
                Particle(
                    kind="bubble",
                    x=random.uniform(-16.0, 26.0) * scale,
                    y=mouth_y + random.uniform(-8.0, 8.0) * scale,
                    vx=random.uniform(-24.0, 32.0) * scale,
                    vy=random.uniform(-58.0, -34.0) * scale,
                    size=random.uniform(10.0, 20.0) * scale,
                    life=0.0,
                    max_life=random.uniform(1.6, 2.3),
                    phase=random.uniform(0.0, math.tau),
                    rotation=0.0,
                    rot_speed=0.0,
                    color=palette[i % len(palette)],
                )
            )

    def _spawn_zzz(self) -> None:
        """小憩午睡时在头顶慢慢飘起的软萌 Zzz 粒子。"""
        scale = self.display_height / 180.0
        self.particles.append(
            Particle(
                kind="zzz",
                x=random.uniform(10.0, 26.0) * scale,
                y=-self.display_height * 0.72,
                vx=random.uniform(6.0, 14.0) * scale,
                vy=-26.0 * scale,
                size=random.uniform(11.0, 15.0) * scale,
                life=0.0,
                max_life=1.75,
                phase=random.uniform(0.0, math.tau),
                rotation=random.uniform(-10.0, 10.0),
                rot_speed=random.uniform(-8.0, 8.0),
                color=QColor("#9FA8DA"),
                text=random.choice(["Z", "z", "Zzz"]),
            )
        )

    def _spawn_crumbs(self, origin_x: float, origin_y: float, count: int = 6, palette: Optional[List[QColor]] = None) -> None:
        """吃小点心时从嘴边蹦出的碎屑粒子。"""
        if palette is None:
            palette = [QColor("#D99452"), QColor("#B97232"), QColor("#E7B174"), QColor("#FFF8EE")]
        scale = self.display_height / 180.0
        for _ in range(count):
            self.particles.append(
                Particle(
                    kind="crumb",
                    x=origin_x + random.uniform(-6.0, 6.0) * scale,
                    y=origin_y + random.uniform(-5.0, 5.0) * scale,
                    vx=random.uniform(-75.0, 75.0) * scale,
                    vy=random.uniform(-95.0, -25.0) * scale,
                    size=random.uniform(4.0, 7.5) * scale,
                    life=0.0,
                    max_life=random.uniform(0.55, 0.90),
                    phase=random.uniform(0.0, math.tau),
                    rotation=random.uniform(0.0, 360.0),
                    rot_speed=random.uniform(-320.0, 320.0),
                    color=random.choice(palette),
                )
            )

    def _spawn_steam(self, origin_x: float, origin_y: float, count: int = 3) -> None:
        """喝热可可时冒出的暖呼呼白雾粒子。"""
        scale = self.display_height / 180.0
        for _ in range(count):
            self.particles.append(
                Particle(
                    kind="steam",
                    x=origin_x + random.uniform(-8.0, 8.0) * scale,
                    y=origin_y + random.uniform(-6.0, 2.0) * scale,
                    vx=random.uniform(-10.0, 10.0) * scale,
                    vy=random.uniform(-42.0, -26.0) * scale,
                    size=random.uniform(7.0, 12.0) * scale,
                    life=0.0,
                    max_life=random.uniform(0.85, 1.25),
                    phase=random.uniform(0.0, math.tau),
                    rotation=0.0,
                    rot_speed=0.0,
                    color=QColor(255, 250, 245, 210),
                )
            )

    def _spawn_confetti(self, origin_x: float, origin_y: float, count: int = 18) -> None:
        """打开圣诞小礼盒时喷涌而出的彩色礼花彩带粒子。"""
        palette = [
            QColor("#FF5252"),
            QColor("#FFD740"),
            QColor("#4CAF50"),
            QColor("#FF80AB"),
            QColor("#40C4FF"),
            QColor("#FFF59D"),
        ]
        scale = self.display_height / 180.0
        for i in range(count):
            ang = math.pi * 0.18 + math.pi * 0.64 * random.random()
            spd = random.uniform(85.0, 185.0) * scale
            kind = "star" if i % 4 == 0 else "confetti"
            self.particles.append(
                Particle(
                    kind=kind,
                    x=origin_x + random.uniform(-8.0, 8.0) * scale,
                    y=origin_y + random.uniform(-6.0, 4.0) * scale,
                    vx=math.cos(ang) * spd * random.choice([-1.0, 1.0]) * 0.75,
                    vy=-abs(math.sin(ang)) * spd - 25.0 * scale,
                    size=random.uniform(7.5, 13.0) * scale,
                    life=0.0,
                    max_life=random.uniform(1.0, 1.55),
                    phase=random.uniform(0.0, math.tau),
                    rotation=random.uniform(0.0, 360.0),
                    rot_speed=random.uniform(-340.0, 340.0),
                    color=palette[i % len(palette)],
                )
            )

    def _update_particles(self, dt: float) -> None:
        alive: List[Particle] = []
        for pt in self.particles:
            pt.life += dt
            if pt.life >= pt.max_life:
                continue
            if pt.kind == "dizzy":
                # 晕乎乎：小星星绕着头顶转圈（vx=转圈半径，vy=圈心高度）
                pt.phase += 5.5 * dt
                pt.x = math.cos(pt.phase) * pt.vx
                pt.y = pt.vy + math.sin(pt.phase) * pt.vx * 0.28
                pt.rotation += pt.rot_speed * dt
                alive.append(pt)
                continue
            pt.x += pt.vx * dt
            pt.y += pt.vy * dt
            if pt.kind == "emoji":
                pt.vy *= math.exp(-2.5 * dt)
            elif pt.kind == "heart":
                pt.x += math.sin(pt.life * 5.0 + pt.phase) * 16.0 * dt
                pt.vy *= math.exp(-0.5 * dt)
            elif pt.kind == "note":
                pt.x += math.sin(pt.life * 6.0 + pt.phase) * 20.0 * dt
                pt.vy *= math.exp(-0.4 * dt)
            elif pt.kind == "bubble":
                pt.x += math.sin(pt.life * 4.2 + pt.phase) * 20.0 * dt
                pt.vy *= math.exp(-0.25 * dt)
            elif pt.kind == "spark":
                pt.vy += 95.0 * dt
                pt.vx *= math.exp(-1.8 * dt)
            elif pt.kind == "zzz":
                pt.x += math.sin(pt.life * 3.0 + pt.phase) * 10.0 * dt
                pt.size += 2.2 * dt
            elif pt.kind == "float_text":
                pt.vy *= math.exp(-0.8 * dt)
            elif pt.kind == "steam":
                pt.x += math.sin(pt.life * 4.5 + pt.phase) * 12.0 * dt
                pt.size += 5.5 * dt
            elif pt.kind == "crumb":
                pt.vy += 460.0 * dt
            elif pt.kind == "confetti":
                pt.vy += 240.0 * dt
                pt.vx *= math.exp(-1.2 * dt)
                pt.x += math.sin(pt.life * 7.0 + pt.phase) * 18.0 * dt
            else:  # star
                pt.vy += 120.0 * dt
                pt.vx *= math.exp(-1.4 * dt)
            pt.rotation += pt.rot_speed * dt
            alive.append(pt)
        self.particles = alive

        if self.speech_bubble is not None:
            self.speech_bubble.life += dt
            if self.speech_bubble.life >= self.speech_bubble.max_life:
                self.speech_bubble = None
        # AI 的长回复分几段接着说
        if self.speech_bubble is None and self._say_queue:
            self._show_chunk(self._say_queue.pop(0))

    def _update_prop(self, dt: float) -> None:
        prop = self.active_prop
        if prop is None:
            return

        prop.anim_time += dt
        ground_y = -self.display_height * 0.13
        # 角色嘴部相对脚底锚点的坐标（精准贴近小嘴下方，绝不遮挡灵动大眼睛）
        mouth_y = -self.display_height * (0.29 if self.sit_mode else 0.36)
        mouth_x = self.display_height * 0.165 * (1.0 if prop.ground_x >= 0 else -1.0)

        if prop.phase == "falling":
            prop.vy += 1350.0 * dt
            prop.y += prop.vy * dt
            if prop.y >= ground_y:
                prop.y = ground_y
                if prop.bounce_count == 0:
                    prop.vy = -abs(prop.vy) * 0.34
                    prop.bounce_count = 1
                    prop.squash = 0.22
                else:
                    prop.vy = 0.0
                    prop.squash = 0.14
                    prop.phase = "interact"
                    prop.phase_timer = 0.0
                    prop.step_index = 0
                    if prop.prop_type == "gift":
                        self._show_bubble("是什么呢？", 1.1)

        elif prop.phase == "interact":
            prop.phase_timer += dt
            t = prop.phase_timer

            if prop.prop_type in ("cocoa", "milktea"):
                # 喝饮品（热可可 / 珍珠奶茶）：捧到嘴边 -> 咕嘟咕嘟喝 3 口 -> 满足放下
                is_milktea = prop.prop_type == "milktea"
                if t < 0.45:
                    k = t / 0.45
                    ease = 1.0 - (1.0 - k) ** 3
                    prop.x = prop.ground_x + (mouth_x - prop.ground_x) * ease
                    prop.y = ground_y + (mouth_y - ground_y) * ease
                    prop.rotation = (-20.0 if mouth_x >= 0 else 20.0) * ease
                elif t < 2.85:
                    sip_t = t - 0.45
                    sip_wave = math.sin(sip_t * math.pi * 2.5)
                    base_tilt = (-18.0 if is_milktea else -24.0) * (1.0 if mouth_x >= 0 else -1.0)
                    prop.x = mouth_x
                    prop.y = mouth_y - abs(sip_wave) * (self.display_height * 0.025)
                    prop.rotation = base_tilt + (-8.0 if mouth_x >= 0 else 8.0) * max(0.0, sip_wave)
                    prop.drink_level = max(0.15, 1.0 - (sip_t / 2.4) * 0.82)

                    if prop.step_index == 0 and t >= 0.45:
                        prop.step_index = 1
                        self._trigger_jelly(0.10)
                        play_sound_if_exists("sip_loop.wav")
                        if is_milktea:
                            self._show_bubble("吸溜~Q弹珍珠🧋", 1.3)
                        else:
                            self._spawn_steam(prop.x, prop.y - self.display_height * 0.12, count=3)
                            self._show_bubble("咕嘟咕嘟~", 1.3)
                    elif prop.step_index == 1 and t >= 1.45:
                        prop.step_index = 2
                        self._trigger_jelly(0.12)
                        if not is_milktea:
                            self._spawn_steam(prop.x, prop.y - self.display_height * 0.12, count=3)
                        self._spawn_hearts(count=2)
                    elif prop.step_index == 2 and t >= 2.25:
                        prop.step_index = 3
                        self._trigger_jelly(0.11)
                        self._show_bubble("全糖去冰最棒啦♡" if is_milktea else "暖呼呼♡", 1.5)
                        if not is_milktea:
                            self._spawn_steam(prop.x, prop.y - self.display_height * 0.12, count=2)
                elif t < 3.30:
                    k = (t - 2.85) / 0.45
                    ease = k * k * (3.0 - 2.0 * k)
                    prop.x = mouth_x + (prop.ground_x - mouth_x) * ease
                    prop.y = mouth_y + (ground_y - mouth_y) * ease
                    prop.rotation = (-22.0 if mouth_x >= 0 else 22.0) * (1.0 - ease)
                else:
                    prop.x = prop.ground_x
                    prop.y = ground_y
                    prop.rotation = 0.0
                    prop.squash = 0.12
                    prop.phase = "stay"
                    prop.phase_timer = 0.0
                    prop.max_stay = 2.0
                    self._trigger_happy(duration=1.6, hops=1)
                    self._spawn_hearts(count=3)
                    if is_milktea:
                        self._add_stats(hunger_delta=25, mood_delta=16, affection_delta=4)
                    else:
                        self._add_stats(hunger_delta=20, mood_delta=12, affection_delta=3)
                    play_sound_if_exists("bell.wav")

            elif prop.prop_type in ("gingerbread", "cake", "apple", "pudding") or prop.prop_type in EXTRA_FOOD_CFG:
                # 吃美食（姜饼人 / 草莓蛋糕 / 红苹果 / 焦糖布丁）：飘到嘴边 -> 分 3 口真实啃出缺口 + 定制碎屑 -> 吃完欢呼
                food_cfg = {
                    "gingerbread": (
                        "咔嚓咔嚓~", "好香呀♡", "吃光光♡",
                        [QColor("#D99452"), QColor("#B97232"), QColor("#E7B174"), QColor("#FFF8EE")],
                        28, 10, 3,
                    ),
                    "cake": (
                        "草莓好甜呀🍓", "奶油入口即化♡", "超级满足✨",
                        [QColor("#FFFDF9"), QColor("#FF6B81"), QColor("#FFE6A7"), QColor("#FF9EB5")],
                        32, 18, 5,
                    ),
                    "apple": (
                        "咔嚓！脆脆甜甜🍎", "平安夜红苹果♡", "好清爽呀✨",
                        [QColor("#E82C3C"), QColor("#FFF3C4"), QColor("#FF7A80")],
                        22, 14, 4,
                    ),
                    "pudding": (
                        "duang~好Q弹🍮", "焦糖甜丝丝的♡", "入口即化呀✨",
                        [QColor("#FFD15C"), QColor("#8C4318"), QColor("#FFF099"), QColor("#FFFDF9")],
                        24, 16, 4,
                    ),
                }
                if prop.prop_type in EXTRA_FOOD_CFG:
                    item = SHOP_BY_ID[prop.prop_type]
                    b1, b2, b3, pal = EXTRA_FOOD_CFG[prop.prop_type]
                    food_cfg[prop.prop_type] = (b1, b2, b3, [QColor(c) for c in pal], item.hunger, item.mood, 4)
                b1_txt, b2_txt, b3_txt, crumb_pal, h_val, m_val, a_val = food_cfg[prop.prop_type]

                if t < 0.40:
                    k = t / 0.40
                    ease = 1.0 - (1.0 - k) ** 3
                    prop.x = prop.ground_x + (mouth_x - prop.ground_x) * ease
                    prop.y = ground_y + (mouth_y - ground_y) * ease
                    prop.rotation = (-10.0 if mouth_x >= 0 else 10.0) * ease
                else:
                    chew_wiggle = math.sin(t * 22.0) * 5.0
                    prop.x = mouth_x
                    prop.y = mouth_y + math.sin(t * 14.0) * (self.display_height * 0.015)
                    prop.rotation = (-8.0 if mouth_x >= 0 else 8.0) + chew_wiggle

                    if prop.step_index == 0 and t >= 0.44:
                        # 开始吃第一口：立刻播放覆盖整个进食过程的连续“咔哧咔哧”咀嚼音轨！
                        prop.step_index = 1
                        play_sound_if_exists("chew.wav")
                    elif prop.step_index == 1 and t >= 0.72:
                        prop.step_index = 2
                        prop.bite_stage = 1
                        prop.squash = 0.22
                        self._trigger_jelly(0.15)
                        self._spawn_crumbs(prop.x, prop.y, count=6, palette=crumb_pal)
                        self._show_bubble(b1_txt, 1.1)
                    elif prop.step_index == 2 and t >= 1.55:
                        prop.step_index = 3
                        prop.bite_stage = 2
                        prop.squash = 0.24
                        self._trigger_jelly(0.16)
                        self._spawn_crumbs(prop.x, prop.y, count=6, palette=crumb_pal)
                        self._show_bubble(b2_txt, 1.1)
                    elif prop.step_index == 3 and t >= 2.38:
                        prop.step_index = 4
                        prop.bite_stage = 3
                        self._trigger_happy(duration=2.0, hops=2)
                        self._trigger_jelly(0.18)
                        self._spawn_crumbs(prop.x, prop.y, count=7, palette=crumb_pal)
                        self._spawn_hearts(count=3)
                        self._spawn_golden_stars(count=4)
                        self._show_bubble(b3_txt, 1.6)
                        self._add_stats(hunger_delta=h_val, mood_delta=m_val, affection_delta=a_val)
                        play_sound_if_exists("happy.wav")
                        self.active_prop = None
                        return

            elif prop.prop_type == "yarn":
                # 落地后立刻切换 Kotone 进入左右跳跃扑毛线球状态（物理运动由 STATE_PLAY_YARN 驱动）
                if self.state != STATE_PLAY_YARN:
                    self.state = STATE_PLAY_YARN
                    self.yarn_origin_x = self.anchor_x
                    self.yarn_hop_index = 0
                    self.yarn_hop_progress = 0.0
                    hop_dist = self.display_height * 0.50
                    self.yarn_hop_start_x = self.anchor_x
                    self.yarn_hop_end_x = self._clamp_anchor_x(self.yarn_origin_x + hop_dist)
                    self._show_bubble("接招！毛线球大作战🧶", 1.6)
                    play_sound_if_exists("yarn_loop.wav")

            else:  # "gift" 小礼盒：兴奋摇晃 -> 砰地开盖弹出圣诞惊喜 + 礼花彩带
                if t < 1.05:
                    # 频率越来越快的期待摇晃
                    wiggle_amp = 6.0 + 9.0 * (t / 1.05)
                    prop.rotation = math.sin(t * (16.0 + t * 14.0)) * wiggle_amp
                    prop.y = ground_y - abs(math.sin(t * 12.0)) * (self.display_height * 0.02)
                    if prop.step_index == 0 and t >= 0.55:
                        prop.step_index = 1
                        self._trigger_jelly(0.10)
                else:
                    prop.y = ground_y
                    prop.rotation = 0.0
                    if prop.step_index < 2:
                        prop.step_index = 2
                        prop.squash = 0.26
                        self._trigger_happy(duration=2.4, hops=2)
                        self._spawn_confetti(prop.x, prop.y - self.display_height * 0.08, count=18)
                        self._spawn_hearts(count=2)
                        surprise_label = {
                            "tree": "哇！迷你圣诞树✨",
                            "candycane": "哇！是拐杖糖✨",
                            "bell": "叮铃铃！金铃铛✨",
                        }.get(prop.surprise_kind, "哇——！✨")
                        self._show_bubble(surprise_label, 2.2)
                        self._add_stats(mood_delta=22, affection_delta=6)
                        play_sound_if_exists("bell.wav")

                    prop.open_progress = min(1.0, (t - 1.05) / 0.55)
                    if t >= 1.75:
                        prop.phase = "stay"
                        prop.phase_timer = 0.0
                        prop.max_stay = 3.2

        else:  # "stay" 展示后优雅渐隐
            prop.phase_timer += dt
            if prop.phase_timer >= prop.max_stay + prop.fade_duration:
                self.active_prop = None
                return

        if prop.squash > 0.0:
            prop.squash = max(0.0, prop.squash - dt * 1.4)

    # -------------------------------------------------------------------------
    # 绘制逻辑（立绘 + 粒子 + 道具）
    # -------------------------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        action_key = self._active_action_key()
        sprite = self.sprites[(self.has_hat, action_key)]

        # 保持所有动作与有帽/无帽状态之间的等比例尺寸
        draw_h = self.display_height * (sprite.rel_height / self.ref_rel_height)
        draw_w = draw_h * (sprite.width / max(1, sprite.height))

        # 待机/坐姿/面壁/午睡时的柔和呼吸微缩放
        breath_sx = 1.0
        breath_sy = 1.0
        if action_key.replace("_closed", "") in ("idle", "sitting", "back", "sleeping") and self.state != STATE_FALLING:
            freq = 1.55 if action_key == "sleeping" else 2.5
            amp = 0.022 if action_key == "sleeping" else 0.017
            wave = math.sin(self.breath_time * freq)
            breath_sy = 1.0 + amp * wave
            breath_sx = 1.0 - amp * 0.52 * wave

        # 企鹅走路时的轻微迈步起伏
        walk_hop_y = 0.0
        if action_key == "side" and self.state in (STATE_WALK, STATE_WALK_TO_CORNER, STATE_WALK_TO_CENTER):
            walk_hop_y = -abs(math.sin(self.walk_phase)) * (self.display_height * 0.022)

        final_sx = self.jelly_sx * breath_sx * self.hide_seek_scale
        final_sy = self.jelly_sy * breath_sy * self.hide_seek_scale

        # 跳舞转圈圈时的水平翻转律动
        dance_spin_x = 1.0
        if self.state == STATE_DANCING:
            spin = math.cos(self.dance_phase * 0.55)
            dance_spin_x = max(0.28, abs(spin)) * (1.0 if spin >= 0 else -1.0)

        # 脚底中心在窗口内的绘制位置
        ax = self._local_anchor_x
        ay = self._local_anchor_y + self.jump_offset_y + walk_hop_y

        # 绘制角色立绘
        painter.save()
        if self.state == STATE_LIFTED:
            # 拎起时以头顶/拎点为旋转枢轴产生自然吊摆感
            pivot_x = ax
            pivot_y = ay - draw_h * 0.82
            painter.translate(pivot_x, pivot_y)
            painter.rotate(self.tilt_angle)
            painter.translate(0.0, draw_h * 0.82)
        else:
            # 地面动作以脚底中心为缩放与企鹅摇摆枢轴，保证脚底稳稳贴合任务栏
            # 额外叠加：朝鼠标方向微微探身、被挠痒痒时左右乱扭、深夜打瞌睡点头
            painter.translate(ax, ay)
            painter.rotate(self.tilt_angle + self.lean_angle + self._wiggle_angle())

        # 向左走时对侧面图自动水平镜像翻转；跳舞时支持欢快转圈
        mirror_x = -1.0 if (action_key == "side" and not self.facing_right) else dance_spin_x
        painter.scale(final_sx * mirror_x, final_sy)

        anchor_px_x = draw_w * sprite.anchor_x_ratio
        target_rect = QRectF(-anchor_px_x, -draw_h, draw_w, draw_h)
        if action_key == "side" and self.walk_rigs.get(self.has_hat) is not None:
            self._draw_rigged_walk(painter, sprite, self.walk_rigs[self.has_hat], target_rect)
        elif action_key == "lifted" and self.lifted_rigs.get(self.has_hat) is not None:
            self._draw_rigged_lifted(painter, sprite, self.lifted_rigs[self.has_hat], target_rect)
        else:
            painter.drawPixmap(target_rect, sprite.pixmap, QRectF(sprite.pixmap.rect()))
        painter.restore()

        # 绘制投喂道具（支持喝热可可 / 咬姜饼人 / 开盖小礼盒）
        if self.active_prop is not None:
            self._paint_prop(painter, self.active_prop)

        # 绘制飘浮粒子（爱心 / 金星 / 饼干碎屑 / 礼花彩带 / 热气）
        for pt in self.particles:
            self._paint_particle(painter, pt)

        # 番茄钟倒计时小徽章
        if self.pomo_phase is not None:
            self._paint_pomodoro_badge(painter, ax, ay, draw_w, draw_h)

        # 绘制头顶软萌互动气泡
        if self.speech_bubble is not None:
            self._paint_speech_bubble(painter, self.speech_bubble)

    def _draw_rotated_part(
        self,
        painter: QPainter,
        part_pm: QPixmap,
        src_rect: QRectF,
        target_rect: QRectF,
        pivot_src: Tuple[float, float],
        angle_deg: float,
        offset_ratio: Tuple[float, float] = (0.0, 0.0),
    ) -> None:
        """绕指定源图关节枢轴旋转绘制肢体分层部件。"""
        sx = target_rect.width() / max(1.0, src_rect.width())
        sy = target_rect.height() / max(1.0, src_rect.height())
        px = target_rect.x() + pivot_src[0] * sx
        py = target_rect.y() + pivot_src[1] * sy

        painter.save()
        painter.translate(px + offset_ratio[0] * target_rect.width(), py + offset_ratio[1] * target_rect.height())
        painter.rotate(angle_deg)
        painter.translate(-px, -py)
        painter.drawPixmap(target_rect, part_pm, src_rect)
        painter.restore()

    def _draw_rigged_walk(
        self,
        painter: QPainter,
        sprite: ProcessedSprite,
        rig: RiggedWalkSprite,
        target_rect: QRectF,
    ) -> None:
        """走路分层渲染：远侧反相摆臂 -> 身体 -> 近侧前后摆臂。"""
        src_rect = QRectF(0.0, 0.0, float(sprite.width), float(sprite.height))
        swing = math.sin(self.walk_phase)
        arm_angle = -28.0 * swing
        far_angle = 26.0 * swing

        # 1) 远侧手臂在身体后面反相前后摆动（向前摆时微微探出胸前）
        far_dx = 0.095 + 0.055 * (-swing)
        self._draw_rotated_part(
            painter,
            rig.far_arm_pixmap,
            src_rect,
            target_rect,
            (rig.far_pivot_x, rig.far_pivot_y),
            far_angle,
            offset_ratio=(far_dx, 0.0),
        )

        # 2) 主体身体层
        painter.drawPixmap(target_rect, rig.body_pixmap, src_rect)

        # 3) 近侧手臂在身体前方随步伐前后自然摆动
        near_dx = 0.032 * swing
        self._draw_rotated_part(
            painter,
            rig.arm_pixmap,
            src_rect,
            target_rect,
            (rig.pivot_x, rig.pivot_y),
            arm_angle,
            offset_ratio=(near_dx, 0.0),
        )

    def _draw_rigged_lifted(
        self,
        painter: QPainter,
        sprite: ProcessedSprite,
        rig: RiggedLiftedSprite,
        target_rect: QRectF,
    ) -> None:
        """拎起分层渲染：双脚略微上移进裙底后左右轻快摆动 -> 完整前景主体。"""
        src_rect = QRectF(0.0, 0.0, float(sprite.width), float(sprite.height))
        p = self.flail_phase

        # 两只小脚略微上移藏进裙边，再左右自然摆动（完全无空白缺口、无穿模）
        ll_angle = 14.0 * math.sin(p)
        rl_angle = -14.0 * math.sin(p + 0.35)
        lift_up = -0.015  # 相对角色高度上移 1.5%，让腿根牢牢嵌在厚白裙边里

        # 1) 后景双脚略微上移并绕裙内枢轴左右摆动
        self._draw_rotated_part(
            painter, rig.left_leg_pixmap, src_rect, target_rect, rig.left_leg_pivot, ll_angle, offset_ratio=(0.0, lift_up)
        )
        self._draw_rotated_part(
            painter, rig.right_leg_pixmap, src_rect, target_rect, rig.right_leg_pivot, rl_angle, offset_ratio=(0.0, lift_up)
        )

        # 2) 前景身体、双手、发丝与白绒裙边原图无损覆盖
        painter.drawPixmap(target_rect, rig.body_pixmap, src_rect)

    def _paint_prop(self, painter: QPainter, prop: ActiveProp) -> None:
        alpha = 1.0
        if prop.phase == "stay" and prop.phase_timer > prop.max_stay:
            t = (prop.phase_timer - prop.max_stay) / prop.fade_duration
            alpha = max(0.0, 1.0 - t)
        if alpha <= 0.01:
            return

        prop_size = self.display_height * 0.35
        px = self._local_anchor_x + prop.x
        py = self._local_anchor_y + prop.y
        on_ground = (prop.phase != "interact") or (prop.prop_type == "gift")

        painter.save()
        painter.setOpacity(alpha)
        painter.translate(px, py)
        painter.rotate(prop.rotation)
        sx = 1.0 + prop.squash
        sy = 1.0 - prop.squash * 0.8
        painter.scale(sx, sy)

        if prop.pixmap is not None:
            pw = prop_size
            ph = prop_size * (prop.pixmap.height() / max(1, prop.pixmap.width()))
            painter.drawPixmap(QRectF(-pw * 0.5, -ph * 0.5, pw, ph), prop.pixmap, QRectF(prop.pixmap.rect()))
        else:
            draw_prop_icon(
                painter,
                prop.prop_type,
                prop_size,
                bite_stage=prop.bite_stage,
                drink_level=prop.drink_level,
                open_progress=prop.open_progress,
                surprise_kind=prop.surprise_kind,
                anim_time=prop.anim_time,
                show_shadow=on_ground,
            )
        painter.restore()

    def _paint_speech_bubble(self, painter: QPainter, bubble: SpeechBubble) -> None:
        t = bubble.life / max(0.01, bubble.max_life)
        if t < 0.12:
            scale = 0.72 + 0.28 * (t / 0.12)
            alpha = t / 0.12
        elif t > 0.82:
            scale = 1.0
            alpha = max(0.0, 1.0 - (t - 0.82) / 0.18)
        else:
            scale = 1.0
            alpha = 1.0

        sprite = self.sprites[(self.has_hat, self._active_action_key())]
        draw_h = self.display_height * (sprite.rel_height / self.ref_rel_height)

        font_pt = max(9, min(12, int(round(self.display_height * 0.056))))
        font = QFont("Microsoft YaHei UI", font_pt, QFont.Weight.Bold)
        if sys.platform != "win32":
            font.setFamilies(["Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI"])
        painter.save()
        painter.setOpacity(alpha)
        painter.setFont(font)
        fm = painter.fontMetrics()

        lines = bubble.text.split("\n")
        line_h = fm.height()
        line_gap = 3
        max_tw = max((fm.horizontalAdvance(ln) for ln in lines), default=20)
        total_th = line_h * len(lines) + line_gap * max(0, len(lines) - 1)

        pad_x, pad_y = 12.0, 7.0
        rw = max_tw + pad_x * 2.0
        rh = total_th + pad_y * 2.0

        # 气泡底部位于头顶上方，并保证绝不超出窗口顶部边界
        bx = self._local_anchor_x
        desired_by = self._local_anchor_y - draw_h - rh * 0.5 - 12.0 - min(4.0, t * 5.0)
        by = max(rh * 0.5 + 4.0, desired_by)

        painter.translate(bx, by)
        painter.scale(scale, scale)

        rect = QRectF(-rw * 0.5, -rh * 0.5, rw, rh)
        radius = min(14.0, rh * 0.46)

        # 气泡配色（商店里能买别的主题）
        border_c, fill_rgba, head_c, body_c, shadow_rgba = BUBBLE_THEMES.get(self.bubble_theme, BUBBLE_THEMES[""])
        # 默认气泡跟着衣服换主色；深色模式下所有气泡都变成深底浅字
        acc = None if self.bubble_theme in ("", None) or self.bubble_theme not in BUBBLE_THEMES else ""

        def _c(hexc: str, role: str = "bg") -> str:
            r_, g_, b_ = map_ui_color(*_hex_rgb(hexc), role=role, accent=acc)
            return f"#{r_:02X}{g_:02X}{b_:02X}"

        border_c, head_c, body_c = _c(border_c), _c(head_c, "text"), _c(body_c, "text")
        fill_rgba = tuple(map_ui_color(*fill_rgba[:3], accent=acc)) + tuple(fill_rgba[3:])
        shadow_rgba = tuple(map_ui_color(*shadow_rgba[:3], accent=acc)) + tuple(shadow_rgba[3:])

        # 轻微底影
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(*shadow_rgba))
        painter.drawRoundedRect(rect.translated(0.0, 2.0), radius, radius)

        # 圆角小气泡 + 描边
        painter.setPen(QPen(QColor(border_c), 1.6))
        painter.setBrush(QColor(*fill_rgba))
        painter.drawRoundedRect(rect, radius, radius)

        # 小尖角
        tail = QPainterPath()
        tail.moveTo(-4.8, rh * 0.5 - 1.0)
        tail.lineTo(0.0, rh * 0.5 + 5.5)
        tail.lineTo(4.8, rh * 0.5 - 1.0)
        painter.setPen(QPen(QColor(border_c), 1.5))
        painter.drawPath(tail)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(QRectF(-4.4, rh * 0.5 - 2.3, 8.8, 2.5))

        # 逐行居中绘制文字（多行报时首行深玫瑰红，次行温柔暖棕红）
        y_cursor = -total_th * 0.5
        for idx, ln in enumerate(lines):
            if len(lines) > 1 and idx == 0:
                painter.setPen(QColor(head_c))
            else:
                painter.setPen(QColor(body_c))
            ln_rect = QRectF(-rw * 0.5 + pad_x, y_cursor, max_tw, line_h)
            painter.drawText(ln_rect, Qt.AlignmentFlag.AlignCenter, ln)
            y_cursor += line_h + line_gap

        painter.restore()

    def _paint_particle(self, painter: QPainter, pt: Particle) -> None:
        t = pt.life / pt.max_life
        # 快速弹出，后半段柔滑淡出
        if t < 0.18:
            scale = 0.4 + 0.6 * (t / 0.18)
            alpha = t / 0.18
        elif t > 0.62:
            scale = 1.0 - 0.15 * ((t - 0.62) / 0.38)
            alpha = max(0.0, 1.0 - (t - 0.62) / 0.38)
        else:
            scale = 1.0
            alpha = 1.0

        painter.save()
        painter.setOpacity(alpha)
        painter.translate(self._local_anchor_x + pt.x, self._local_anchor_y + pt.y)
        painter.rotate(pt.rotation)
        painter.scale(scale, scale)

        s = pt.size
        if pt.kind == "heart":
            path = QPainterPath()
            path.moveTo(0, s * 0.35)
            path.cubicTo(-s * 0.62, -s * 0.08, -s * 0.52, -s * 0.62, 0, -s * 0.22)
            path.cubicTo(s * 0.52, -s * 0.62, s * 0.62, -s * 0.08, 0, s * 0.35)
            painter.setPen(QPen(QColor(255, 255, 255, 190), 1.4))
            painter.setBrush(pt.color)
            painter.drawPath(path)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 200))
            painter.drawEllipse(QPointF(-s * 0.18, -s * 0.22), s * 0.10, s * 0.07)
        elif pt.kind == "crumb":
            painter.setPen(QPen(QColor("#784216"), 0.8))
            painter.setBrush(pt.color)
            painter.drawRoundedRect(QRectF(-s * 0.45, -s * 0.35, s * 0.9, s * 0.7), s * 0.2, s * 0.2)
        elif pt.kind == "confetti":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(pt.color)
            painter.drawRoundedRect(QRectF(-s * 0.48, -s * 0.22, s * 0.96, s * 0.44), 1.5, 1.5)
        elif pt.kind == "steam":
            grad = QRadialGradient(0.0, 0.0, s * 0.6)
            grad.setColorAt(0.0, QColor(255, 252, 248, 170))
            grad.setColorAt(1.0, QColor(255, 252, 248, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(grad))
            painter.drawEllipse(QPointF(0.0, 0.0), s * 0.6, s * 0.5)
        elif pt.kind == "bubble":
            # 晶莹剔透的彩虹肥皂泡
            rad = s * 0.52
            b_grad = QRadialGradient(-rad * 0.3, -rad * 0.3, rad * 1.3)
            b_grad.setColorAt(0.0, QColor(255, 255, 255, 190))
            b_grad.setColorAt(0.55, QColor(pt.color.red(), pt.color.green(), pt.color.blue(), 65))
            b_grad.setColorAt(1.0, QColor(pt.color.red(), pt.color.green(), pt.color.blue(), 175))
            painter.setPen(QPen(QColor(255, 255, 255, 210), 1.3))
            painter.setBrush(QBrush(b_grad))
            painter.drawEllipse(QPointF(0.0, 0.0), rad, rad)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 225))
            painter.drawEllipse(QPointF(-rad * 0.35, -rad * 0.35), rad * 0.24, rad * 0.16)
        elif pt.kind == "spark":
            # 烟花发光火星圆点
            rad = s * 0.42
            g = QRadialGradient(0.0, 0.0, rad)
            g.setColorAt(0.0, QColor(255, 255, 255, 240))
            g.setColorAt(0.45, pt.color)
            g.setColorAt(1.0, QColor(pt.color.red(), pt.color.green(), pt.color.blue(), 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(g))
            painter.drawEllipse(QPointF(0.0, 0.0), rad, rad)
        elif pt.kind == "zzz":
            font = QFont("Comic Sans MS", max(9, int(round(s * 0.85))), QFont.Weight.Bold)
            painter.setFont(font)
            painter.setPen(pt.color)
            painter.drawText(QRectF(-s * 1.4, -s, s * 2.8, s * 2.0), Qt.AlignmentFlag.AlignCenter, pt.text or "Z")
        elif pt.kind == "note":
            font = QFont("Segoe UI Symbol", max(10, int(round(s))), QFont.Weight.Bold)
            painter.setFont(font)
            painter.setPen(pt.color)
            painter.drawText(QRectF(-s, -s, s * 2.0, s * 2.0), Qt.AlignmentFlag.AlignCenter, pt.text or "♪")
        elif pt.kind == "emoji":
            font = QFont("Segoe UI Emoji", max(10, int(round(s))))
            painter.setFont(font)
            painter.drawText(QRectF(-s * 1.2, -s * 1.2, s * 2.4, s * 2.4), Qt.AlignmentFlag.AlignCenter, pt.text)
        elif pt.kind == "float_text":
            font = QFont("Microsoft YaHei UI", max(9, int(round(pt.size))), QFont.Weight.Bold)
            if sys.platform != "win32":
                font.setFamilies(["Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI"])
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(pt.text)
            th = fm.height()
            box = QRectF(-tw * 0.5 - 6.0, -th * 0.5 - 2.0, tw + 12.0, th + 4.0)
            painter.setPen(QPen(pt.color, 1.2))
            painter.setBrush(QColor(255, 252, 249, 235))
            painter.drawRoundedRect(box, box.height() * 0.45, box.height() * 0.45)
            painter.setPen(pt.color)
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, pt.text)
        else:
            # 闪烁金色五角星
            path = QPainterPath()
            outer_r = s * 0.55
            inner_r = s * 0.24
            for i in range(10):
                r = outer_r if i % 2 == 0 else inner_r
                ang = -math.pi / 2.0 + i * math.pi / 5.0
                px = math.cos(ang) * r
                py = math.sin(ang) * r
                if i == 0:
                    path.moveTo(px, py)
                else:
                    path.lineTo(px, py)
            path.closeSubpath()
            painter.setPen(QPen(QColor("#FFF8E1"), 1.2))
            painter.setBrush(pt.color)
            painter.drawPath(path)

        painter.restore()

    # -------------------------------------------------------------------------
    # 鼠标交互（左键戳脸 / 拖动拎起 / 滚轮缩放 / 右键菜单）
    # -------------------------------------------------------------------------

    THROW_SPEED = 900.0   # 松手时鼠标速度超过它（逻辑像素/秒）就算“甩飞”

    def _sample_drag_velocity(self, x: float, y: float) -> None:
        """用真实时间间隔估算拖动速度（不同回报率的鼠标都准确），平滑后用于摆动和甩飞。"""
        now = time.perf_counter()
        dt = now - self._last_drag_t
        if dt < 0.004:   # 同一帧内的多次事件，等攒够位移再算
            return
        dt = min(dt, 0.1)
        inst_vx = (x - self._last_drag_x) / dt
        inst_vy = (y - self._last_drag_y) / dt
        self._last_drag_x, self._last_drag_y, self._last_drag_t = x, y, now
        self._drag_vx_smooth = self._drag_vx_smooth * 0.6 + inst_vx * 0.4
        self._drag_vy_smooth = self._drag_vy_smooth * 0.6 + inst_vy * 0.4

    def _finish_drag(self) -> None:
        """统一结束拎起拖动：快速甩出就飞出去；放在窗口顶上就坐上去；否则重力下落或落地回弹。"""
        self._left_pressed = False
        self._is_dragging = False
        self.perch_hwnd = None
        self.perch_rect = None
        work = self._current_work_area()
        floor_y = float(work.y() + work.height())
        vx, vy = self._drag_vx_smooth, self._drag_vy_smooth
        self._perch_candidates = enum_perchable_windows()
        self._perch_snapshot_ts = time.time()

        if math.hypot(vx, vy) >= self.THROW_SPEED:
            # 甩飞！
            self._thrown = True
            self._bounces = 0
            self._bump("throws")
            self.vx = float(np.clip(vx, -2600.0, 2600.0))
            self.vy = float(np.clip(vy, -2200.0, 1800.0))
            self.state = STATE_FALLING
            self.speech_bubble = None
            self._show_bubble(random.choice(["呀啊啊啊——！", "飞、飞起来啦！！", "哇哇哇不要扔我~"]), duration=1.4)
            log.info("被甩飞 vx=%.0f vy=%.0f", self.vx, self.vy)
            self._update_window_geometry()
            return

        self._thrown = False
        self.vx = 0.0
        self.anchor_x = self._clamp_anchor_x(self.anchor_x)
        # 松手时脚正好在某个窗口顶边附近（顶边在脚下 24px 以内，或脚踩进标题栏 20px 以内）→ 直接坐上去
        if self._try_land_on_window(self.anchor_y - 20.0, self.anchor_y + 24.0):
            self._land(self.anchor_y)
        elif self.anchor_y < floor_y - 2.0:
            self.state = STATE_FALLING
            self.vy = 0.0
        else:
            self.anchor_y = floor_y
            self.tilt_angle = 0.0
            self.swing_angle = 0.0
            self._trigger_jelly(0.16)
            play_sound_if_exists("squish.wav")
            self.state = STATE_SITTING if self.sit_mode else STATE_IDLE
        self._update_window_geometry()

    def _land(self, floor_y: float) -> None:
        """落地（任务栏或窗口顶）：果冻回弹、音效；被甩飞的话会晕乎乎。"""
        self._ignore_perch_hwnd = None
        self.anchor_y = floor_y
        impact = min(1.0, max(0.0, self.vy) / 950.0)
        self.vy = 0.0
        self.vx = 0.0
        self.tilt_angle = 0.0
        self.swing_angle = 0.0
        self._trigger_jelly(0.12 + 0.16 * impact)
        play_sound_if_exists("squish.wav")
        was_thrown = self._thrown
        self._thrown = False
        if self.sit_mode:
            self.state = STATE_SITTING
        else:
            self.corner_mode = False
            self.state = STATE_IDLE
            self.idle_wait_timer = random.uniform(3.0, 6.5)
        if was_thrown:
            self._become_dizzy("好晕~@_@ 天旋地转…")
            self._add_stats(mood_delta=-3, show_popup=False)
        elif self.perch_hwnd is not None:
            self._show_bubble(random.choice([
                "坐在窗口上看风景~",
                "这里视野好好呀♪",
                "嘿咻，找到一个好位置！",
            ]), duration=2.4)
        if self._after_landing is not None:
            cb, self._after_landing = self._after_landing, None
            QTimer.singleShot(250, cb)

    def _bounce_off_screen_edges(self, work) -> None:
        """被甩飞时撞到屏幕左右边缘/顶部会“咚”地弹回来。"""
        half_w = self.display_height * 0.30
        left = work.x() + half_w
        right = work.x() + work.width() - half_w
        hit = False
        if self.anchor_x < left:
            self.anchor_x = left
            self.vx = abs(self.vx) * 0.55
            hit = True
        elif self.anchor_x > right:
            self.anchor_x = right
            self.vx = -abs(self.vx) * 0.55
            hit = True
        sprite_h = self.display_height
        if self.anchor_y - sprite_h < work.y() and self.vy < 0.0:
            self.anchor_y = work.y() + sprite_h
            self.vy = abs(self.vy) * 0.35
            hit = True
        if hit:
            self._bump("wall_hits")
            self._trigger_jelly(0.22)
            play_sound_if_exists("squish.wav")
            if self.speech_bubble is None or "咚" not in self.speech_bubble.text:
                self._show_bubble("咚！好痛…", duration=1.0)

    def _become_dizzy(self, line: str) -> None:
        """头顶转圈的小星星 + 气泡。"""
        scale = self.display_height / 180.0
        head_y = -self.display_height * 0.98
        for i in range(3):
            self.particles.append(Particle(
                kind="dizzy", x=0.0, y=head_y, vx=self.display_height * 0.20, vy=head_y,
                size=11.0 * scale, life=0.0, max_life=2.6, phase=i * math.tau / 3.0,
                rotation=0.0, rot_speed=220.0, color=QColor("#FFD54F"),
            ))
        self._show_bubble(line, duration=2.4)

    def _spawn_anger_mark(self) -> None:
        scale = self.display_height / 180.0
        self.particles.append(Particle(
            kind="emoji", x=self.display_height * 0.22, y=-self.display_height * 0.92,
            vx=6.0 * scale, vy=-26.0 * scale, size=17.0 * scale, life=0.0, max_life=1.6,
            phase=0.0, rotation=-8.0, rot_speed=0.0, color=QColor("#E53935"), text="💢",
        ))

    # --- 坐在窗口上 ---

    def _try_land_on_window(self, prev_y: float, new_y: float) -> bool:
        """脚从 prev_y 落到 new_y 的过程中如果穿过某个（没被别的窗口挡住的）窗口顶边，就坐上去。"""
        if self.perch_hwnd is not None or (sys.platform != "win32" and not IS_LINUX):
            return False
        now = time.time()
        if self.state == STATE_FALLING and now - self._perch_snapshot_ts > 0.25:
            self._perch_candidates = enum_perchable_windows()   # 下落途中窗口可能移动，定期刷新
            self._perch_snapshot_ts = now
        x = self.anchor_x
        margin = self._perch_margin()
        for hwnd, (l, t, r, b) in self._perch_candidates:
            if hwnd == self._ignore_perch_hwnd:
                continue   # 刚从这个窗口跳下来，别又落回去
            if not (l + margin <= x <= r - margin):
                continue
            if not (prev_y - 1.0 <= t <= new_y + 1.0):
                continue
            # 遮挡判断：顶边下面一点的这个点，最上层的窗口必须就是它
            probe_y = t + 4.0
            top_hwnd = next((h for h, (l2, t2, r2, b2) in self._perch_candidates
                             if l2 <= x <= r2 and t2 <= probe_y <= b2), None)
            if top_hwnd != hwnd:
                continue
            self.perch_hwnd = hwnd
            self.perch_rect = (l, t, r, b)
            self.anchor_y = t
            log.info("坐到窗口上 hwnd=%s", hwnd)
            self._bump("perches")
            return True
        return False

    def _update_perch(self) -> bool:
        """坐在窗口上时，窗口移动就跟着走；窗口关掉/最小化/变窄就掉下来。返回位置是否变化。"""
        rect = window_logical_rect(self.perch_hwnd)
        if rect is None:
            self._unperch(fall=True)
            self._show_bubble("哇啊！窗口不见啦——", duration=1.8)
            return True
        l, t, r, b = rect
        ol, ot, _or, _ob = self.perch_rect
        changed = False
        if abs(l - ol) > 0.1 or abs(t - ot) > 0.1:
            moved = math.hypot(l - ol, t - ot)
            self.anchor_x += l - ol
            self.anchor_y += t - ot
            self.walk_target_x += l - ol
            changed = True
            if moved > 25.0 and time.time() - self._last_ride_ts > 8.0:
                self._last_ride_ts = time.time()
                self._bump("rides")
                if self.speech_bubble is None:
                    self._show_bubble(random.choice(["哇~坐车车！", "慢点慢点，要掉下去啦！", "呼呼~兜风真开心♪"]), duration=1.8)
        self.perch_rect = rect
        margin = self._perch_margin()
        if r - l < margin * 2 + 10:
            self._unperch(fall=True)
            return True
        clamped = float(np.clip(self.anchor_x, l + margin, r - margin))
        if abs(clamped - self.anchor_x) > 0.1:
            self.anchor_x = clamped
            changed = True
        if self.state in (STATE_IDLE, STATE_SITTING, STATE_CORNER, STATE_SLEEPING, STATE_WALK) and abs(self.anchor_y - t) > 0.5:
            self.anchor_y = t
            changed = True
        return changed

    def _unperch(self, fall: bool) -> None:
        if self.perch_hwnd is None:
            return
        self._ignore_perch_hwnd = self.perch_hwnd
        self.perch_hwnd = None
        self.perch_rect = None
        if fall and self.state not in (STATE_LIFTED,):
            self.state = STATE_FALLING
            self.vy = 0.0
            self.vx = 0.0
            self._thrown = False
            self._perch_candidates = enum_perchable_windows()
            self._perch_snapshot_ts = time.time()

    def _jump_down_from_window(self) -> None:
        self._unperch(fall=True)
        self._show_bubble("嘿！跳下来啦~", duration=1.6)

    # --- 在窗口之间跳来跳去（只能从高往低，离太远不跳）---

    def _window_hop_limits(self) -> Tuple[float, float]:
        """(最大水平间隙, 最大落差)：都按她的身高算，个子越大能跳得越远。"""
        dh = self.display_height
        return max(60.0, dh * 0.55), max(180.0, dh * 1.6)

    @staticmethod
    def _top_window_at(x: float, y: float, cands) -> Optional[int]:
        return next((h for h, (l, t, r, b) in cands if l <= x <= r and t <= y <= b), None)

    def _plan_window_hop(self, src_rect, dst_hwnd: int, dst_rect, direction: int, cands) -> Optional[dict]:
        """从 src 窗口的左/右边缘跳到 dst 窗口顶上，可行就返回跳跃计划。"""
        l, t, r, _b = src_rect
        l2, t2, r2, _b2 = dst_rect
        margin = self._perch_margin()
        max_gap, max_drop = self._window_hop_limits()
        drop = t2 - t
        if drop < WINDOW_HOP_MIN_DROP or drop > max_drop:
            return None   # 只能往下跳，而且不能太深
        if direction > 0:
            gap = l2 - r
            take_x = r - margin
            land_x = max(r + margin, l2 + margin)
            if land_x > r2 - margin:
                return None   # 目标窗口在边缘外面露出来的部分太窄，站不下
        else:
            gap = l - r2
            take_x = l + margin
            land_x = min(l - margin, r2 - margin)
            if land_x < l2 + margin:
                return None
        if gap > max_gap:
            return None   # 两个窗口隔得太远
        if take_x < l + margin - 0.5 or take_x > r - margin + 0.5:
            return None
        # 落脚点必须看得见（没被别的窗口挡住）
        if self._top_window_at(land_x, t2 + 4.0, cands) != dst_hwnd:
            return None
        return {"src": self.perch_hwnd, "dst": dst_hwnd, "dir": direction,
                "take_x": take_x, "land_x": land_x, "gap": max(0.0, gap), "drop": drop}

    def _find_window_hop(self) -> Optional[dict]:
        """找一个旁边更低、离得不远的窗口，返回跳跃计划（随机挑一个，近的更容易被挑中）。"""
        if self.perch_hwnd is None or self.perch_rect is None or (sys.platform != "win32" and not IS_LINUX):
            return None
        cands = enum_perchable_windows()
        self._perch_candidates = cands
        self._perch_snapshot_ts = time.time()
        src_rect = next((rect for h, rect in cands if h == self.perch_hwnd), self.perch_rect)
        plans = []
        for hwnd, rect in cands:
            if hwnd == self.perch_hwnd:
                continue
            for direction in (1, -1):
                plan = self._plan_window_hop(src_rect, hwnd, rect, direction, cands)
                if plan is not None:
                    plans.append(plan)
        if not plans:
            return None
        weights = [1.0 / (1.0 + (p["gap"] + p["drop"] + abs(p["take_x"] - self.anchor_x) * 0.3) / 120.0) for p in plans]
        return random.choices(plans, weights=weights, k=1)[0]

    def _start_window_hop(self, hop: dict) -> bool:
        """走到窗口边缘后起跳：重新确认两个窗口的位置，还能跳才跳。"""
        if self.perch_hwnd is None or self.perch_hwnd != hop.get("src") or self.perch_rect is None:
            return False
        if self.state not in (STATE_IDLE, STATE_WALK):
            return False
        dst = hop["dst"]
        dst_rect = window_logical_rect(dst)
        if dst_rect is None:
            return False
        cands = enum_perchable_windows()
        self._perch_candidates = cands
        self._perch_snapshot_ts = time.time()
        plan = self._plan_window_hop(self.perch_rect, dst, dst_rect, hop["dir"], cands)
        if plan is None or abs(plan["take_x"] - self.anchor_x) > 4.0:
            return False
        x0, y0 = self.anchor_x, self.anchor_y
        x1, y1 = plan["land_x"], dst_rect[1]
        dist = math.hypot(x1 - x0, y1 - y0)
        self._hop = {
            "dst": dst, "rect": dst_rect, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
            "t": 0.0, "dur": float(np.clip(0.42 + dist / 900.0, 0.45, 0.95)),
            "peak": max(28.0, self.display_height * 0.28) + plan["drop"] * 0.35, "dir": plan["dir"],
        }
        self._ignore_perch_hwnd = None
        self.perch_hwnd = None
        self.perch_rect = None
        self.facing_right = plan["dir"] > 0
        self.tilt_angle = 0.0
        self.state = STATE_WINDOW_HOP
        self._trigger_jelly(0.14)
        log.info("跳向窗口 hwnd=%s 间隙=%.0f 落差=%.0f", dst, plan["gap"], plan["drop"])
        return True

    def _update_window_hop(self, dt: float) -> bool:
        """空中抛物线；目标窗口在这期间移动了，落点跟着移；窗口没了就直接往下掉。"""
        h = self._hop
        if h is None:
            self.state = STATE_FALLING
            self.vy = 0.0
            return True
        rect = window_logical_rect(h["dst"])
        if rect is None:
            self._hop = None
            self.state = STATE_FALLING
            self.vy = 0.0
            self.vx = 0.0
            self._thrown = False
            self._perch_candidates = enum_perchable_windows()
            self._perch_snapshot_ts = time.time()
            self._show_bubble("诶？窗口跑掉啦——", duration=1.6)
            return True
        ol, ot = h["rect"][0], h["rect"][1]
        h["x1"] += rect[0] - ol
        h["y1"] += rect[1] - ot
        h["rect"] = rect
        h["t"] += dt
        p = min(1.0, h["t"] / h["dur"])
        self.anchor_x = h["x0"] + (h["x1"] - h["x0"]) * p
        self.anchor_y = h["y0"] + (h["y1"] - h["y0"]) * p - h["peak"] * 4.0 * p * (1.0 - p)
        self.tilt_angle = h["dir"] * 10.0 * math.sin(math.pi * p)
        if p >= 1.0:
            self._hop = None
            self.perch_hwnd = h["dst"]
            self.perch_rect = rect
            self.anchor_x = float(np.clip(h["x1"], rect[0] + self._perch_margin(), rect[2] - self._perch_margin()))
            self.vy = 420.0   # 让落地的果冻回弹有点分量
            self._land(rect[1])
            self._bump("window_hops")
            self._show_bubble(random.choice(["嘿咻！跳过来啦~", "安全着陆！✨", "这边的风景也不错♪"]), duration=2.0)
        return True

    def mousePressEvent(self, event) -> None:
        self._set_fps_mode("fast")
        if event.button() == Qt.MouseButton.LeftButton:
            gpos = event.globalPosition()
            self._left_pressed = True
            self._is_dragging = False
            self._left_release_grace = 0.0
            self._press_global_pos = QPointF(gpos.x(), gpos.y())
            self._drag_anchor_offset = QPointF(self.anchor_x - gpos.x(), self.anchor_y - gpos.y())
            self._last_drag_x = gpos.x()
            self._last_drag_y = gpos.y()
            self._last_drag_t = time.perf_counter()
            self._drag_vx_smooth = 0.0
            self._drag_vy_smooth = 0.0
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            if self._is_dragging or self.state == STATE_LIFTED:
                self._finish_drag()
            self._show_context_menu(event.globalPosition().toPoint())
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if not self._left_pressed:
            # 没按键时鼠标在她头上来回晃 = 蹭蹭头
            self._on_hover_move(event.position())
            super().mouseMoveEvent(event)
            return

        # 关键防卡死保护：若移动事件中左键已不再处于按下状态，立刻松手下落
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            if self._is_dragging or self.state == STATE_LIFTED:
                self._finish_drag()
            else:
                self._left_pressed = False
            event.accept()
            return

        gpos = event.globalPosition()
        if not self._is_dragging:
            dist = math.hypot(gpos.x() - self._press_global_pos.x(), gpos.y() - self._press_global_pos.y())
            if dist >= 6.0:
                self._is_dragging = True
                stop_sound()
                self.perch_hwnd = None      # 从窗口上被拎起来
                self.perch_rect = None
                self._thrown = False
                self.vx = 0.0
                self._rubbing = False
                self.pat_timer = 0.0
                self.wiggle_timer = 0.0
                self.state = STATE_LIFTED
                self.corner_mode = False
                self.active_prop = None
                self.speech_bubble = None
                self.happy_timer = 0.0
                self.jump_queue = 0
                self.jump_offset_y = 0.0
                self.jump_vy = 0.0
                self.vy = 0.0
                self.swing_angle = 0.0
                self.swing_vel = 0.0
                self._last_drag_x = gpos.x()
                self._last_drag_y = gpos.y()

        if self._is_dragging:
            self._sample_drag_velocity(gpos.x(), gpos.y())

            self.anchor_x = gpos.x() + self._drag_anchor_offset.x()
            self.anchor_y = gpos.y() + self._drag_anchor_offset.y()
            self._update_window_geometry()
            self.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            was_dragging = self._is_dragging or self.state == STATE_LIFTED
            self._left_pressed = False
            self._left_release_grace = 0.0
            if was_dragging:
                self._finish_drag()
            else:
                # 左键单击：按点到的部位（帽子/头顶/脸蛋/身体）给出不同反应
                self._on_pet_clicked(event.position())
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def _next_click_reaction_line(self) -> str:
        """从当前好感度等级对应的洗牌队列中取出不重复的点击互动台词。"""
        tier_idx, _, _, _ = get_affection_tier(self.affection)
        if not self._click_line_queue or self._click_queue_tier != tier_idx:
            pool = list(CLICK_REACTIONS_COMMON) + list(CLICK_REACTIONS_BY_TIER[tier_idx]) + self._name_click_lines()
            if self.hunger < 32.0:
                pool.append("戳我可以，顺便投喂点好吃的嘛🍪")
            if not self.has_hat:
                pool.append("摸光光的小脑袋好痒呀~")
            random.shuffle(pool)
            # 防止新一轮第一句与上一轮最后一句撞车
            if len(pool) > 1 and pool[0] == self._last_click_line:
                pool[0], pool[-1] = pool[-1], pool[0]
            self._click_line_queue = pool
            self._click_queue_tier = tier_idx

        line = self._click_line_queue.pop(0)
        self._last_click_line = line
        return line

    PAT_LINES = (
        "呼噜~摸摸头好舒服♡",
        "嘿嘿，被摸头了~",
        "再摸摸嘛，头顶软乎乎的♪",
        "摸摸头充电中…⚡",
    )
    TICKLE_LINES = (
        "哈哈哈好痒好痒！不要挠啦~",
        "噗哈哈！肚子不可以！",
        "呀哈哈哈，投降投降♪",
        "咯咯咯…痒死啦！",
    )
    HAT_LINES = (
        "别戳帽子啦，要歪掉了~",
        "帽子帽子！扶好扶好…",
    )
    ANGRY_LINES = (
        "不要再戳啦！(╯‵□′)╯ 生气了！",
        "戳戳戳…脸都要戳扁啦！哼！",
        "够啦够啦！我要生气了哦！💢",
    )

    def _click_zone(self, pos: Optional[QPointF]) -> str:
        """根据点击位置判断点到了哪里：hat / head / face / body。"""
        if pos is None:
            return "face"
        base = self._base_action_key()
        sprite = self.sprites[(self.has_hat, base)]
        draw_h = self.display_height * (sprite.rel_height / self.ref_rel_height) * self.jelly_sy
        feet_y = self._local_anchor_y + self.jump_offset_y
        rel_y = (feet_y - pos.y()) / max(1.0, draw_h)   # 0 = 脚底，1 = 头顶
        face_lo, face_hi, hat_lo = self.touch_zones.get(
            (self.has_hat, base), (0.36, 0.62, 0.87 if self.has_hat else 1.01)
        )
        if base not in ("idle", "happy", "sitting"):
            # 侧面/背面/拎起等姿势：只分头和身体
            return "head" if rel_y >= 0.62 else "body"
        if self.has_hat and rel_y >= hat_lo:
            return "hat"
        if rel_y >= face_hi:
            return "head"
        if rel_y >= face_lo:
            return "face"
        return "body"

    def _on_pet_clicked(self, pos: Optional[QPointF] = None) -> None:
        # 睡着了（小憩或你离开后自己睡着）：轻点一下会迷迷糊糊醒来
        if self.state in (STATE_NAPPING, STATE_SLEEPING):
            stop_sound()
            self.state = STATE_SITTING if self.sit_mode else STATE_IDLE
            self.tilt_angle = 0.0
            self._trigger_happy(duration=1.6, hops=1)
            self._trigger_jelly(0.18)
            self._spawn_hearts(count=2)
            self._show_bubble("唔…被你叫醒啦，早安♡", duration=2.4)
            play_sound_if_exists("poke_1.wav")
            self._bump("wake_clicks")
            return

        now_ts = time.time()
        self._bump("pokes")   # 每次摸摸戳戳都算（成就 + 每周小结）

        # 生气中：再戳只会“哼”，没有奖励
        if self.angry_timer > 0.0:
            self.angry_timer = max(self.angry_timer, 2.0)
            self._trigger_jelly(0.16)
            self._spawn_anger_mark()
            self._show_bubble(random.choice(["哼！不理你了…", "还戳！(｀へ´)", "生气中，请勿打扰💢"]), duration=1.6)
            return

        # 连续狂戳：3 秒内 8 下就生气
        self._click_times = [t for t in self._click_times if now_ts - t < 3.0] + [now_ts]
        if len(self._click_times) >= 8:
            self._click_times.clear()
            self._get_angry()
            return

        zone = self._click_zone(pos)
        self._poke_sfx_idx = (self._poke_sfx_idx % 3) + 1
        play_sound_if_exists(f"poke_{self._poke_sfx_idx}.wav")

        if zone == "hat":
            self._poke_hat(now_ts)
            return

        old_tier_idx, _, _, _ = get_affection_tier(self.affection)
        if now_ts - self._last_click_affection_ts >= 1.2:
            self._last_click_affection_ts = now_ts
            self._add_stats(mood_delta=4, affection_delta=2, show_popup=True)
        new_tier_idx, _, _, _ = get_affection_tier(self.affection)
        tier_up = new_tier_idx != old_tier_idx

        if zone == "head":
            # 摸头：眯起眼睛享受
            self.pat_timer = 1.6
            self._trigger_jelly(0.12)
            self._spawn_hearts(count=2)
            if not tier_up:
                self._show_bubble(random.choice(self.PAT_LINES), duration=2.2)
        elif zone == "body":
            # 挠痒痒：笑着左右乱扭
            self.wiggle_timer = 1.3
            self._trigger_jelly(0.22)
            self._spawn_music_notes(count=2)
            if not tier_up:
                self._show_bubble(random.choice(self.TICKLE_LINES), duration=2.2)
            if self.state == STATE_WALK:
                self.state = STATE_IDLE
                self.tilt_angle = 0.0
        else:
            # 戳脸：原来的反应
            self._trigger_happy(duration=1.5, hops=0)
            self._trigger_jelly(0.20)
            self._spawn_hearts(count=random.choice([2, 3]))
            if not tier_up:
                self._show_bubble(self._next_click_reaction_line(), duration=2.6)
        self.chatter_timer = random.uniform(10.0, 18.0)

    def _poke_hat(self, now_ts: float) -> None:
        """戳帽子：前两下帽子歪一歪，4 秒内第 3 下帽子就被戳掉了。"""
        self._hat_pokes = [t for t in self._hat_pokes if now_ts - t < 4.0] + [now_ts]
        if len(self._hat_pokes) >= 3:
            self._hat_pokes.clear()
            self.has_hat = False
            self._bump("hat_knocks")
            self._trigger_jelly(0.22)
            self._spawn_golden_stars(count=6)
            self._trigger_happy(duration=1.4, hops=1)
            self._show_bubble("呀！帽子被你戳掉啦！\n（右键可以帮我戴回去哦）", duration=3.0)
            play_sound_if_exists("bell.wav")
            self._rebuild_tray_menu()
            self._save_state()
            return
        self.tilt_angle = random.choice([-7.0, 7.0])
        self._trigger_jelly(0.14)
        self._show_bubble(random.choice(self.HAT_LINES), duration=1.8)

    def _get_angry(self) -> None:
        self._bump("angry")
        self.angry_timer = 4.0
        self.happy_timer = 0.0
        self.wiggle_timer = 0.7
        self._trigger_jelly(0.26)
        self._spawn_anger_mark()
        self._become_dizzy(random.choice(self.ANGRY_LINES))
        self._add_stats(mood_delta=-6, show_popup=False)
        play_sound_if_exists("squish.wav")
        log.info("被连续狂戳，生气了")

    # --- 蹭头（鼠标在头顶来回晃） ---

    def _on_hover_move(self, pos: QPointF) -> None:
        if self.state not in (STATE_IDLE, STATE_SITTING, STATE_CORNER, STATE_WALK) or self.angry_timer > 0.0:
            self._rub_last_x = None
            return
        if self._click_zone(pos) not in ("head", "hat"):
            self._rub_last_x = None
            return
        x = pos.x()
        if self._rub_last_x is None:
            self._rub_last_x = x
            return
        dx = x - self._rub_last_x
        if abs(dx) < 5.0:
            return
        direction = 1 if dx > 0 else -1
        now = time.time()
        if self._rub_dir != 0 and direction != self._rub_dir:
            self._rub_reversals = [t for t in self._rub_reversals if now - t < 1.2] + [now]
        self._rub_dir = direction
        self._rub_last_x = x
        if len(self._rub_reversals) >= 3 or self._rubbing:
            self._rub_until = now + 0.7
            if not self._rubbing:
                self._start_rubbing(now)

    def _start_rubbing(self, now: float) -> None:
        self._rubbing = True
        self._rub_started = now
        self._bump("rubs")
        self._bump("pokes")
        self._rub_heart_cd = 0.0
        if self.state == STATE_WALK:
            self.state = STATE_IDLE
            self.tilt_angle = 0.0
        self._show_bubble(random.choice(["呼噜呼噜~好舒服♡", "嗯~再蹭蹭…", "头顶暖暖的♪"]), duration=2.4)
        if now - self._last_rub_reward_ts > 20.0:
            self._last_rub_reward_ts = now
            self._add_stats(mood_delta=6, affection_delta=2)

    # --- 每帧的互动计时 ---

    def _wiggle_angle(self) -> float:
        a = 0.0
        if self.wiggle_timer > 0.0:
            a += 9.0 * math.sin(self.breath_time * 32.0) * min(1.0, self.wiggle_timer / 0.4)
        if self.doze_timer > 0.0:
            # 打瞌睡：头一点一点往前栽
            a += 6.0 * max(0.0, math.sin(self.breath_time * 2.2))
        return a

    def _update_interaction_timers(self, dt: float) -> None:
        now = time.time()
        self.pat_timer = max(0.0, self.pat_timer - dt)
        self.wiggle_timer = max(0.0, self.wiggle_timer - dt)

        if self.doze_timer > 0.0:
            self.doze_timer = max(0.0, self.doze_timer - dt)
            if self.doze_timer == 0.0:
                self._trigger_jelly(0.22)
                self._show_bubble(f"啊！我、我没睡着！\n…{self._you()}也该去睡觉啦🌙", duration=3.2)

        if self.angry_timer > 0.0:
            self.angry_timer = max(0.0, self.angry_timer - dt)
            if self.angry_timer == 0.0:
                self._show_bubble("好啦好啦，原谅你了~ 下次轻点哦♡", duration=2.4)
                self._spawn_hearts(count=1)

        # 眨眼：正面立绘每隔几秒眨一下（偶尔连眨两下）
        if self.blink_closed > 0.0:
            self.blink_closed = max(0.0, self.blink_closed - dt)
        else:
            self.blink_timer -= dt
            if self.blink_timer <= 0.0:
                self.blink_closed = 0.13
                self.blink_timer = 0.25 if random.random() < 0.18 else random.uniform(2.5, 6.0)

        # 蹭头：鼠标停下或离开后 0.7 秒结束
        if self._rubbing:
            self.pat_timer = max(self.pat_timer, 0.3)
            self._rub_heart_cd -= dt
            if self._rub_heart_cd <= 0.0:
                self._rub_heart_cd = 0.55
                self._spawn_hearts(count=1)
            if now > self._rub_until:
                self._rubbing = False
                self._rub_reversals.clear()
                if now - self._rub_started >= 10.0:
                    self._bump("long_rubs")
                if now - self._rub_started > 1.5:
                    self._trigger_happy(duration=1.2, hops=1)
                    self._show_bubble(random.choice(["还要摸摸~", "嘿嘿，好满足♡"]), duration=2.0)

        self._update_gaze_and_follow(now, dt)

    # --- 注视 / 跟随鼠标 ---

    def _update_gaze_and_follow(self, now: float, dt: float) -> None:
        cur = QCursor.pos()
        if (cur - self._cursor_last_pos).manhattanLength() > 6:
            self._cursor_last_pos = cur
            self._cursor_still_since = now

        target = 0.0
        can_look = self.state in (STATE_IDLE, STATE_SITTING) and not self._left_pressed and self.angry_timer <= 0.0
        dx = cur.x() - self.anchor_x
        dy = cur.y() - (self.anchor_y - self.display_height * 0.6)
        dist = math.hypot(dx, dy)
        if can_look and self.display_height * 0.45 < dist < 520.0:
            # 鼠标在附近：身体微微朝鼠标那边探过去
            target = float(np.clip(dx / 520.0 * 7.0, -6.0, 6.0))
        self._lean_target = target
        self.lean_angle += (target - self.lean_angle) * min(1.0, dt * 4.0)

        # 鼠标在她旁边静静停了 4 秒：小步跟过去看看
        if (
            self.state == STATE_IDLE
            and not self.sit_mode
            and not self.corner_mode
            and self.happy_timer <= 0.0
            and self.active_prop is None
            and now - self._cursor_still_since > 4.0
            and now - self._last_follow_ts > 20.0
            and 140.0 < abs(dx) < 700.0
            and cur.y() > self.anchor_y - self.display_height * 2.5
        ):
            target_x = self._clamp_anchor_x(cur.x() - math.copysign(self.display_height * 0.45, dx))
            if abs(target_x - self.anchor_x) > 60.0:
                self._last_follow_ts = now
                self._pending_hop = None
                self.walk_target_x = target_x
                self.facing_right = target_x > self.anchor_x
                self.walk_phase = 0.0
                self.state = STATE_WALK
                if random.random() < 0.35 and self.speech_bubble is None:
                    self._show_bubble(random.choice(["你在叫我吗？", "嗯？那边有什么呀~", "等等我~"]), duration=1.8)

    # --- 把文字/文件拖给她 → 记成待办 ---

    @staticmethod
    def _todo_text_from_mime(mime) -> str:
        text = ""
        if mime.hasUrls():
            names = []
            for url in mime.urls():
                if url.isLocalFile():
                    names.append(os.path.basename(url.toLocalFile().rstrip("/\\")) or url.toLocalFile())
                else:
                    names.append(url.toString())
            if names and all(u.isLocalFile() for u in mime.urls()):
                text = "处理文件：" + "、".join(names[:3]) + ("等" if len(names) > 3 else "")
            elif names:
                text = names[0]
        if not text and mime.hasText():
            text = mime.text()
        text = " ".join(text.split())   # 合并换行和多余空格
        return text[:80]

    def dragEnterEvent(self, event) -> None:
        mime = event.mimeData()
        if self.state != STATE_LIFTED and (mime.hasText() or mime.hasUrls()):
            event.acceptProposedAction()
            self.pat_timer = 0.0
            self._trigger_jelly(0.10)
            if self.speech_bubble is None:
                self._show_bubble("嗯？要给我什么呀~", duration=1.6)
            self._set_fps_mode("fast")
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        text = self._todo_text_from_mime(event.mimeData())
        if not text:
            event.ignore()
            return
        event.acceptProposedAction()
        if self.state in (STATE_NAPPING, STATE_SLEEPING):
            self._wake_up(welcome=False)
        self._trigger_happy(duration=1.4, hops=1)
        self._spawn_hearts(count=2)
        play_sound_if_exists("poke_2.wav")
        self.open_todo_window(prefill=text)
        self._show_bubble("收到！要记成待办吗？\n我帮你填好啦，选个时间就行~", duration=3.2)
        log.info("拖入内容创建待办（已预填）")
        self._bump("drops")

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            return
        self._set_fps_mode("fast")
        step = (delta / 120.0) * 16.0
        self.target_display_height = float(
            np.clip(self.target_display_height + step, MIN_HEIGHT, MAX_HEIGHT)
        )
        event.accept()

    # -------------------------------------------------------------------------
    # 右键定制 Q 版圣诞气泡菜单与功能回调
    # -------------------------------------------------------------------------

    def _build_menu_header_action(self, menu: QMenu, summary: str) -> QWidgetAction:
        """右键菜单第一行：左边是状态摘要，右上角一个小小的圆形 ⓘ 按钮。"""
        act = QWidgetAction(menu)
        row = QWidget(menu)
        row.setObjectName("MenuHeader")
        row.setStyleSheet("""
            QWidget#MenuHeader { background: transparent; }
            QLabel#MenuSummary {
                color: #B8424F;
                font-family: "Microsoft YaHei UI", "Noto Sans CJK SC", sans-serif;
                font-size: 12px;
                font-weight: 600;
                background-color: rgba(255, 232, 235, 150);
                border-radius: 10px;
                padding: 5px 10px 6px 10px;
            }
            QPushButton#InfoBtn {
                min-width: 20px; max-width: 20px;
                min-height: 20px; max-height: 20px;
                border-radius: 10px;
                border: 1.5px solid #E25B67;
                background: #FFFFFF;
                color: #E33E4E;
                font-family: "Georgia", "Times New Roman", serif;
                font-size: 12px;
                font-weight: 700;
                font-style: italic;
                padding: 0px;
            }
            QPushButton#InfoBtn:hover {
                background: #E33E4E;
                color: #FFFFFF;
            }
        """)
        lay = QHBoxLayout(row)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(6)
        lbl = QLabel(summary)
        lbl.setObjectName("MenuSummary")
        lay.addWidget(lbl, 1)
        info = QPushButton("i")
        info.setObjectName("InfoBtn")
        info.setCursor(Qt.CursorShape.PointingHandCursor)
        info.setToolTip("她能做什么？")

        def _open_help() -> None:
            menu.close()
            QTimer.singleShot(0, self.open_help)

        info.clicked.connect(_open_help)
        lay.addWidget(info, 0, Qt.AlignmentFlag.AlignTop)
        act.setDefaultWidget(row)
        self._menu_info_button = info   # 测试用
        return act

    def open_help(self) -> None:
        """打开“她能做什么”说明卡片（内容按当前快捷键和称呼生成）。"""
        html = build_help_html(self._hotkeys_active, self.hotkey_toggle, self.hotkey_todo, self.user_name)
        if self._help_window is not None and self._help_window.isVisible():
            self._help_window.set_html(html)
            self._help_window.raise_()
            self._help_window.activateWindow()
            return
        self._help_window = HelpWindow(self.sprites[(True, "idle")].pixmap, html)
        win = self._help_window
        work = self._current_work_area()
        max_h = work.height() - 40
        win.setFixedHeight(min(max_h, 600))
        win.open_at(*self._popup_pos(win.width(), win.height()), max_h)

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = create_styled_menu(self)

        # 0. 顶部快捷养成状态摘要（右上角藏着一个小 ⓘ：点开看她能做什么）+ 详细状态卡片入口
        _, tier_title, _, _ = get_affection_tier(self.affection)
        if self.equipped_title in SHOP_BY_ID:
            tier_title = SHOP_BY_ID[self.equipped_title].name   # 商店买的称号优先显示
        menu.addAction(self._build_menu_header_action(
            menu,
            f"🎀 {tier_title}  🍙{int(round(self.hunger))}  😊{int(round(self.mood))}  💕{self.affection}  🪙{self.coins}",
        ))

        act_chat = QAction("💬 和她聊天（AI）" if self.ai_config() is not None else "💬 和她聊天（设置 AI）", menu)
        act_chat.triggered.connect(lambda _c=False: self.open_ai_chat())
        menu.addAction(act_chat)

        omi = self.omikuji_today()
        if omi is None:
            omi_text = "🎋 今日运势（今天还没抽）"
        else:
            omi_text = f"🎋 今日运势（{OMIKUJI_LEVELS[int(omi['level'])].name}{' · 已化解' if omi.get('tied') else ''}）"
        act_omi = QAction(omi_text, menu)
        act_omi.triggered.connect(lambda _c=False: self.open_omikuji())
        menu.addAction(act_omi)

        act_status = QAction("📊 查看详细状态", menu)
        act_status.triggered.connect(self._show_status_card)
        menu.addAction(act_status)

        n_on = sum(1 for a in ACHIEVEMENTS if a.id in self.achievements)
        act_ach = QAction(f"🏅 成就徽章（{n_on}/{len(ACHIEVEMENTS)}）", menu)
        act_ach.triggered.connect(lambda _c=False: self.open_achievements())
        menu.addAction(act_ach)

        act_week = QAction("📈 每周小结 · 📊 专注统计", menu)
        act_week.triggered.connect(lambda _c=False: self.open_weekly(0))
        menu.addAction(act_week)

        w_label = "🌤️ 天气"
        if self.weather_city and self.weather_fresh():
            d0 = self.weather_data["days"][0]
            w_label = f"🌤️ 天气（{weather_desc(int(d0['code']))[0]} {round(d0['min'])}~{round(d0['max'])}°C）"
        elif not self.weather_city:
            w_label = "🌤️ 天气（设置城市）"
        act_weather = QAction(w_label, menu)
        act_weather.triggered.connect(lambda _c=False: self.open_weather())
        menu.addAction(act_weather)

        act_shop = QAction(f"🛒 小卖部（🪙{self.coins}）", menu)
        act_shop.triggered.connect(lambda _c=False: self.open_shop())
        menu.addAction(act_shop)
        act_gacha = QAction("🎰 扭蛋机", menu)
        act_gacha.triggered.connect(lambda _c=False: self.open_gacha())
        menu.addAction(act_gacha)
        n_claim = self.quests_claimable()
        act_quest = QAction(f"📜 任务（{n_claim} 个奖励可领取）" if n_claim else "📜 任务", menu)
        act_quest.triggered.connect(lambda _c=False: self.open_quests())
        menu.addAction(act_quest)

        menu.addSeparator()

        # 1. 递给她 ▸ 背包里有的零食（零食要在小卖部用金币买，每天签到也会送）
        feed_menu = create_styled_menu(menu, "🎁 递给她")
        stocked = [SHOP_BY_ID[k] for k in FOOD_IDS if self.inventory.get(k, 0) > 0]
        for item in stocked:
            gain = f"饱食+{item.hunger}" if item.hunger else f"心情+{item.mood}"
            act = QAction(f"{item.icon} {item.name} ×{self.inventory[item.id]}（{gain}）", feed_menu)
            act.triggered.connect(lambda _checked=False, k=item.id: self.feed_from_bag(k))
            feed_menu.addAction(act)
        if not stocked:
            act_empty = QAction("背包里没有零食啦…", feed_menu)
            act_empty.setEnabled(False)
            feed_menu.addAction(act_empty)
        feed_menu.addSeparator()
        act_buy = QAction("🛒 去小卖部买零食…", feed_menu)
        act_buy.triggered.connect(lambda _c=False: self.open_shop("food"))
        feed_menu.addAction(act_buy)

        menu.addMenu(feed_menu)

        # 2. 陪她玩耍 ▸ 二级子菜单（多种趣味互动大幅提升心情与好感）
        play_menu = create_styled_menu(menu, "🎮 陪她玩耍")
        for label, handler in (
            ("🎵 转圈圈跳舞（心情+18）", self._play_dance),
            ("🧶 玩毛线球（心情+22）", self._play_yarn),
            ("🙈 玩躲猫猫（心情+20）", self._play_hide_seek),
            ("✨ 放圣诞烟花（心情+24）", self._play_fireworks),
            ("🫧 吹彩虹泡泡（心情+18）", self._play_bubbles),
            ("😴 小憩午睡（心情+16）", self._play_nap),
        ):
            act = QAction(label, play_menu)
            act.triggered.connect(lambda _c=False, h=handler: h())
            play_menu.addAction(act)
        toys = [SHOP_BY_ID[t] for t in ("wand", "snowman", "bigfire") if t in self.owned]
        if toys:
            play_menu.addSeparator()
            for toy in toys:
                act = QAction(f"{toy.icon} {toy.name}", play_menu)
                act.triggered.connect(lambda _c=False, k=toy.id: self._play_toy(k))
                play_menu.addAction(act)
        play_menu.addSeparator()
        act_wheel = QAction("🎡 幸运转盘（帮你做决定）", play_menu)
        act_wheel.triggered.connect(lambda _c=False: self.open_wheel())
        play_menu.addAction(act_wheel)

        menu.addMenu(play_menu)

        # 待办小本本 + 小助手（番茄钟 / 喝水久坐提醒 / 签到 / 开机自启动）
        todo_count = len(self.todo_store.items)
        act_todo = QAction(f"📝 待办事项（{todo_count}）" if todo_count else "📝 待办事项", menu)
        act_todo.triggered.connect(lambda _c=False: self.open_todo_window())
        menu.addAction(act_todo)
        menu.addMenu(self._build_assistant_menu(menu))
        menu.addSeparator()

        # 3. 换衣服 + 界面颜色 + 摘掉 / 戴上帽子（没有帽子的衣服不显示）
        menu.addMenu(self.build_outfit_menu(menu))
        menu.addMenu(self.build_ui_mode_menu(menu))
        hat_text = self.hat_menu_text()
        if hat_text:
            act_hat = QAction(hat_text, menu)
            act_hat.triggered.connect(self._toggle_hat)
            menu.addAction(act_hat)

        # 3. 报时（根据电脑系统时间播报年月日、星期与当前时刻）
        act_time = QAction("⏰ 报时", menu)
        act_time.triggered.connect(self._announce_time)
        menu.addAction(act_time)

        # 4. 下雪吧！
        act_snow = QAction("❄️ 下雪吧！", menu)
        act_snow.triggered.connect(self._start_snow)
        menu.addAction(act_snow)

        # 4. 乖乖坐好 / 自由活动
        sit_text = "🏃 自由活动" if self.sit_mode else "🪑 乖乖坐好"
        act_sit = QAction(sit_text, menu)
        act_sit.triggered.connect(self._toggle_sit_mode)
        menu.addAction(act_sit)

        if self.perch_hwnd is not None:
            act_down = QAction("⬇️ 从窗口上跳下来", menu)
            act_down.triggered.connect(self._jump_down_from_window)
            menu.addAction(act_down)

        # 5. 去墙角面壁 / 回到屏幕中央
        corner_text = "🏠 回到屏幕中央" if (self.corner_mode or self.state == STATE_WALK_TO_CORNER) else "🧱 去墙角面壁"
        act_corner = QAction(corner_text, menu)
        act_corner.triggered.connect(self._toggle_corner_mode)
        menu.addAction(act_corner)

        # 7. 滑动音量调节条（0% ~ 100% 实时调节 + 松手试听提示音）
        menu.addAction(self._create_volume_slider_action(menu))

        menu.addSeparator()
        act_name = QAction("✏️ 修改称呼和生日", menu)
        act_name.triggered.connect(lambda _c=False: self.show_welcome_dialog(first_time=False))
        menu.addAction(act_name)
        act_settings = QAction("⚙️ 设置…", menu)
        act_settings.triggered.connect(lambda _c=False: self.open_settings())
        menu.addAction(act_settings)
        act_help = QAction("ⓘ 她能做什么", menu)
        act_help.triggered.connect(lambda _c=False: self.open_help())
        menu.addAction(act_help)

        menu.addSeparator()

        # 8. 退出桌宠
        act_quit = QAction("🚪 退出桌宠", menu)
        act_quit.triggered.connect(self._quit_app)
        menu.addAction(act_quit)

        menu.exec(global_pos)

    def _give_prop(self, prop_type: str) -> None:
        """投喂小道具：掉落到面前后触发专属互动（捧杯喝热可可 / 咔嚓吃姜饼人 / 摇晃拆开礼盒弹惊喜）。"""
        self._bump("feeds", sub=prop_type)
        offset_x = self.display_height * 0.34 * (1.0 if self.facing_right else -1.0)
        self.active_prop = ActiveProp(
            prop_type=prop_type,
            x=offset_x,
            y=-self.display_height * 1.15,
            ground_x=offset_x,
            vy=40.0,
            phase="falling",
            surprise_kind=random.choice(["tree", "candycane", "bell"]),
            pixmap=self.prop_pixmaps.get(prop_type) or (
                emoji_pixmap(SHOP_BY_ID[prop_type].icon) if prop_type in EXTRA_FOOD_CFG else None),
        )
        # 若正在走路，先停下来接礼物
        if self.state == STATE_WALK:
            self.state = STATE_IDLE
            self.tilt_angle = 0.0
        self._trigger_happy(duration=2.4, hops=1)
        self._spawn_hearts(count=2)
        play_sound_if_exists("bell.wav")

    def _create_volume_slider_action(self, parent_menu: QMenu) -> QWidgetAction:
        """在右键圣诞气泡菜单内嵌一个可实时滑动的音量控制条。"""
        act = QWidgetAction(parent_menu)
        row = QWidget(parent_menu)
        row.setStyleSheet(
            """
            QWidget { background: transparent; }
            QLabel {
                color: #6B3136;
                font-family: "Microsoft YaHei UI", "Noto Sans CJK SC", sans-serif;
                font-size: 12px;
                font-weight: 700;
            }
            QSlider::groove:horizontal {
                height: 6px;
                border-radius: 3px;
                background: #FFE4E8;
                border: 1px solid rgba(226, 91, 103, 90);
            }
            QSlider::sub-page:horizontal {
                border-radius: 3px;
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF758F, stop:1 #E33E4E);
            }
            QSlider::handle:horizontal {
                width: 14px;
                height: 14px;
                margin: -5px 0;
                border-radius: 7px;
                background: #FFFFFF;
                border: 2px solid #E33E4E;
            }
            QSlider::handle:horizontal:hover {
                background: #FFF0F2;
                border-color: #C62839;
            }
            """
        )
        lay = QHBoxLayout(row)
        lay.setContentsMargins(14, 6, 14, 6)
        lay.setSpacing(8)

        cur_pct = 0 if not self.sound_enabled else int(round(self.sound_volume * 100))
        icon_lbl = QLabel("🔇" if cur_pct == 0 else "🔊")
        icon_lbl.setFixedWidth(18)

        slider = QSlider(Qt.Orientation.Horizontal, row)
        slider.setRange(0, 100)
        slider.setValue(cur_pct)
        slider.setFixedWidth(102)

        pct_lbl = QLabel(f"{cur_pct}%")
        pct_lbl.setFixedWidth(34)
        pct_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        def _on_vol_changed(val: int) -> None:
            self.sound_volume = val / 100.0
            self.sound_enabled = val > 0
            set_sound_volume(self.sound_volume, self.sound_enabled)
            icon_lbl.setText("🔇" if val == 0 else "🔊")
            pct_lbl.setText(f"{val}%")

        def _on_vol_released() -> None:
            self._save_state()
            self._rebuild_tray_menu()
            if self.sound_enabled:
                play_sound_if_exists("poke_2.wav")

        slider.valueChanged.connect(_on_vol_changed)
        slider.sliderReleased.connect(_on_vol_released)

        lay.addWidget(icon_lbl)
        lay.addWidget(slider, 1)
        lay.addWidget(pct_lbl)
        act.setDefaultWidget(row)
        return act

    def _play_dance(self) -> None:
        """转圈圈跳舞：持续播放圣诞转圈舞曲直至结束，心情 +18，好感 +4，略微消耗饱食度 -3。"""
        self._bump("plays", sub="dance")
        self.corner_mode = False
        self.active_prop = None
        self.state = STATE_DANCING
        self.dance_timer = 3.4
        self.dance_phase = 0.0
        self._show_bubble("转圈圈~啦啦啦♪", duration=3.0)
        self._spawn_music_notes(count=4)
        self._add_stats(hunger_delta=-3, mood_delta=18, affection_delta=4)
        play_sound_if_exists("dance_loop.wav")

    def _play_yarn(self) -> None:
        """玩毛线球：掉落一颗圣诞红金毛线球，落地后左右大跳并持续播放追逐音效，心情 +22，好感 +5。"""
        self._bump("plays", sub="yarn")
        self.corner_mode = False
        if self.state in (STATE_WALK, STATE_DANCING, STATE_NAPPING):
            stop_sound()
            self.state = STATE_IDLE
            self.tilt_angle = 0.0
        offset_x = self.display_height * 0.34 * (1.0 if self.facing_right else -1.0)
        self.active_prop = ActiveProp(
            prop_type="yarn",
            x=offset_x,
            y=-self.display_height * 1.15,
            ground_x=offset_x,
            vy=55.0,
            phase="falling",
        )
        self._trigger_happy(duration=2.0, hops=1)
        play_sound_if_exists("squish.wav")

    def _play_hide_seek(self) -> None:
        """玩躲猫猫：全程配音（踮脚潜行 -> 魔法闪现 -> 惊喜亮相），心情 +20，好感 +5。"""
        self._bump("plays", sub="hide_seek")
        work = self._current_work_area()
        margin = max(80.0, self.display_height * 0.5)
        min_x = work.x() + margin
        max_x = work.x() + work.width() - margin
        mid_x = work.x() + work.width() * 0.5
        if self.anchor_x >= mid_x:
            target_x = random.uniform(min_x, max(min_x, mid_x - 60.0))
        else:
            target_x = random.uniform(min(max_x, mid_x + 60.0), max_x)

        self.corner_mode = False
        self.active_prop = None
        self.perch_hwnd = None      # 躲猫猫会闪现到任务栏另一头，不再坐在窗口上
        self.perch_rect = None
        self.state = STATE_HIDE_SEEK
        self.hide_seek_stage = 0
        self.hide_seek_timer = 0.0
        self.hide_seek_target_x = float(np.clip(target_x, min_x, max_x))
        self.hide_seek_scale = 1.0
        self._show_bubble("来玩躲猫猫！我要藏起来啦🙈", duration=1.0)
        self._trigger_jelly(0.14)
        play_sound_if_exists("hideseek_loop.wav")

    def _play_fireworks(self, deluxe: bool = False) -> None:
        """放圣诞烟花：全程 3.2 秒三连发烟花声景，心情 +24，好感 +5（豪华版六连发 +32）。"""
        self._fireworks_deluxe = bool(deluxe)
        self._bump("plays", sub="bigfire" if deluxe else "fireworks")
        self.corner_mode = False
        self.active_prop = None
        self.state = STATE_FIREWORKS
        self.play_timer = 0.0
        self.play_step = 0
        self._trigger_jelly(0.14)
        play_sound_if_exists("fireworks_loop.wav")

    def _play_wand(self) -> None:
        """商店玩具·魔法棒：转圈挥棒，满天星星雨，心情 +22。"""
        self._bump("plays", sub="wand")
        self.corner_mode = False
        self.active_prop = None
        self.state = STATE_MAGIC
        self.play_timer = 0.0
        self.play_step = 0
        self._trigger_jelly(0.14)
        play_sound_if_exists("bell.wav")

    def _spawn_star_rain(self, count: int = 4) -> None:
        scale = self.display_height / 180.0
        for _ in range(count):
            self.particles.append(Particle(
                kind="emoji", x=random.uniform(-0.75, 0.75) * self.display_height,
                y=-self.display_height * random.uniform(1.05, 1.35),
                vx=random.uniform(-6.0, 6.0) * scale, vy=random.uniform(60.0, 95.0) * scale,
                size=random.uniform(10.0, 15.0) * scale, life=0.0, max_life=random.uniform(1.2, 1.7),
                phase=0.0, rotation=random.uniform(-20.0, 20.0), rot_speed=random.uniform(-60.0, 60.0),
                color=QColor("#FFD54F"), text=random.choice(["⭐", "✨", "🌟"]),
            ))

    def _play_snowman(self) -> None:
        """商店玩具·堆雪人：下起雪，身边冒出一个雪人陪她，心情 +20。"""
        self._bump("plays", sub="snowman")
        if self.snow_overlay is None:
            self._start_snow()
        scale = self.display_height / 180.0
        side = -1.0 if self.facing_right else 1.0
        self.particles = [p for p in self.particles if not (p.kind == "emoji" and p.text == "⛄")]
        self.particles.append(Particle(
            kind="emoji", x=side * self.display_height * 0.56, y=-self.display_height * 0.22,
            vx=0.0, vy=0.0, size=58.0 * scale, life=0.0, max_life=9.0,
            phase=0.0, rotation=0.0, rot_speed=0.0, color=QColor("#FFFFFF"), text="⛄",
        ))
        self.facing_right = side > 0
        self._trigger_happy(duration=2.2, hops=2)
        self._spawn_hearts(count=3)
        self._show_bubble("堆好啦！这是我们俩的雪人⛄", duration=3.0)
        self._add_stats(mood_delta=20, affection_delta=5)
        play_sound_if_exists("happy.wav")

    def _play_toy(self, toy_id: str) -> None:
        if toy_id not in self.owned:
            return
        if self.state in (STATE_LIFTED, STATE_FALLING, STATE_WINDOW_HOP):
            return
        if self.state == STATE_SLEEPING:
            self._wake_up(welcome=False)
        if toy_id == "wand":
            self._play_wand()
        elif toy_id == "snowman":
            self._play_snowman()
        elif toy_id == "bigfire":
            self._play_fireworks(deluxe=True)

    def _play_bubbles(self) -> None:
        """吹彩虹泡泡：全程 3.4 秒梦幻竖琴+连绵泡泡啵啵声，心情 +18，好感 +4。"""
        self._bump("plays", sub="bubbles")
        self.corner_mode = False
        self.active_prop = None
        self.state = STATE_BUBBLES
        self.play_timer = 0.0
        self.play_step = 0
        self._trigger_jelly(0.12)
        play_sound_if_exists("bubbles_loop.wav")

    def _toggle_sound(self) -> None:
        self.sound_enabled = not self.sound_enabled
        if self.sound_enabled and self.sound_volume <= 0.01:
            self.sound_volume = 0.75
        set_sound_volume(self.sound_volume, self.sound_enabled)
        self._save_state()
        self._rebuild_tray_menu()
        if self.sound_enabled:
            play_sound_if_exists("bell.wav")
            self._show_bubble("音效已开启♪", duration=1.8)
        else:
            self._show_bubble("已切换为静音模式🔇", duration=1.8)

    def _play_nap(self) -> None:
        """小憩午睡：闭眼盘坐伴随完整 5 秒八音盒小星星摇篮曲，醒来元气满满，心情 +16，好感 +4。"""
        self._bump("plays", sub="nap")
        self.corner_mode = False
        self.active_prop = None
        self.state = STATE_NAPPING
        self.play_timer = 0.0
        self.play_step = 0
        self._show_bubble("呼呼…小憩一会儿💤", duration=2.4)
        self._trigger_jelly(0.12)
        play_sound_if_exists("lullaby_loop.wav")

    def _announce_time(self) -> None:
        """读取电脑系统时间，在头顶弹出含年月日、星期、时刻与时段问候的可爱报时气泡。"""
        report = build_time_report()
        if is_birthday(self.birthday, datetime.date.today()):
            report = report.split("\n")[0] + f"\n🎂 今天是{self._you()}的生日，生日快乐！"
        elif self.user_name:
            date_line, greet = report.split("\n", 1)
            report = f"{date_line}\n{self._name_prefix()}{greet}"
        self._show_bubble(report, duration=5.2)
        self._trigger_happy(duration=1.8, hops=1)
        self._trigger_jelly(0.14)
        self._spawn_golden_stars(count=4)
        self._add_stats(mood_delta=2, affection_delta=1, show_popup=False)
        self.chatter_timer = random.uniform(12.0, 20.0)
        play_sound_if_exists("bell.wav")

    def _toggle_hat(self) -> None:
        if not self.current_outfit().hat_name:
            return
        self.has_hat = not self.has_hat
        self._hat_pref = self.has_hat
        self._trigger_jelly(0.14)
        self._spawn_golden_stars(count=6)
        self._add_stats(mood_delta=3, affection_delta=1, show_popup=False)
        play_sound_if_exists("bell.wav")
        self._rebuild_tray_menu()
        self.update()

    # -------------------------------------------------------------------------
    # 换衣服
    # -------------------------------------------------------------------------

    def current_outfit(self) -> Outfit:
        return OUTFIT_BY_ID.get(self.outfit, OUTFIT_BY_ID[DEFAULT_OUTFIT])

    def hat_menu_text(self) -> str:
        """戴/摘帽子的菜单文字；这套衣服没有帽子时返回空字符串（菜单里不显示）。"""
        hat = self.current_outfit().hat_name
        if not hat:
            return ""
        return f"👒 摘掉{hat}" if self.has_hat else f"🎩 戴上{hat}"

    def outfit_owned(self, oid: str) -> bool:
        o = OUTFIT_BY_ID.get(oid)
        return o is not None and (o.price <= 0 or oid in self.owned_outfits)

    def owned_outfit_count(self) -> int:
        return sum(1 for o in OUTFITS if outfit_available(o) and self.outfit_owned(o.id))

    def build_outfit_menu(self, parent: QMenu) -> QMenu:
        refresh_custom_outfits()      # 刚放进 clothes 的新衣服不用重启就能看到
        menu = QMenu(f"👗 换衣服（{self.current_outfit().name}）", parent)
        for outfit in OUTFITS:
            if not outfit_available(outfit):
                continue
            if self.outfit_owned(outfit.id):
                mark = "  ✓" if outfit.id == self.outfit else ""
                act = QAction(f"{outfit.icon} {outfit.name}{mark}", menu)
                act.triggered.connect(lambda _c=False, k=outfit.id: self.set_outfit(k))
            else:
                act = QAction(f"🔒 {outfit.icon} {outfit.name}（🪙{outfit.price}）", menu)
                act.setToolTip("去小卖部「装饰」里买下来就能穿啦")
                act.triggered.connect(lambda _c=False: self.open_shop("deco"))
            menu.addAction(act)
        menu.addSeparator()
        auto = QAction(("✅" if self.outfit_auto else "⬜") + " 按节日自动换装", menu)
        auto.setToolTip("万圣节穿魔女装、12 月穿圣诞装、平时穿私服；自己换过的衣服在这个节日里不会被换掉")
        auto.triggered.connect(lambda _c=False: self.toggle_outfit_auto())
        menu.addAction(auto)
        folder = QAction("📁 自己加衣服…", menu)
        folder.setToolTip("打开 clothes 文件夹：照着「新衣服模板」放图片就能多一套衣服")
        folder.triggered.connect(lambda _c=False: self.open_clothes_folder())
        menu.addAction(folder)
        return menu

    # ---- 界面颜色（边框跟衣服、深浅色模式）----

    def ui_is_dark(self) -> bool:
        return self.ui_mode == "dark" or (self.ui_mode == "auto" and system_prefers_dark())

    def apply_ui_theme(self) -> bool:
        changed = set_ui_theme(self.current_outfit().accent, self.ui_is_dark())
        if changed:
            self._last_ui_dark = bool(UI_THEME["dark"])
            self.update()
        return changed

    def _check_ui_mode(self) -> None:
        """跟随电脑时，每隔几秒看一眼系统是不是切了深色/浅色。"""
        if self.ui_mode != "auto":
            return
        now = time.time()
        if now - self._ui_mode_check < 5.0:
            return
        self._ui_mode_check = now
        if self.apply_ui_theme():
            log.info("跟随系统切换为%s模式", "深色" if UI_THEME["dark"] else "浅色")

    def set_ui_mode(self, mode: str) -> None:
        if mode not in dict(UI_MODES):
            return
        self.ui_mode = mode
        self.apply_ui_theme()
        self._show_bubble({"auto": "界面颜色跟着电脑走啦🌗", "light": "换成浅色界面☀️",
                           "dark": "换成深色界面🌙\n晚上看着不刺眼~"}[mode], duration=2.4)
        self._rebuild_tray_menu()
        self._save_state()

    def build_ui_mode_menu(self, parent: QMenu) -> QMenu:
        cur = dict(UI_MODES)[self.ui_mode]
        menu = QMenu(f"🎨 界面颜色（{cur.split(' ', 1)[1]}）", parent)
        for key, label in UI_MODES:
            act = QAction(label + ("  ✓" if key == self.ui_mode else ""), menu)
            act.triggered.connect(lambda _c=False, k=key: self.set_ui_mode(k))
            menu.addAction(act)
        return menu

    def open_clothes_folder(self) -> None:
        ensure_outfit_template()
        root = os.path.join(APP_DIR, CLOTHES_DIR_NAME)
        os.makedirs(root, exist_ok=True)
        try:
            if sys.platform == "win32":
                os.startfile(root)      # type: ignore[attr-defined]
            elif not open_local_folder(root):
                log.warning("没有可用的文件管理器来打开 %s", root)
        except Exception as exc:
            log.warning("打开 clothes 文件夹失败：%s", exc)
        self._show_bubble("照着「新衣服模板」放图片\n放好后右键「换衣服」里就有啦👗", duration=3.6)

    def toggle_outfit_auto(self) -> None:
        self.outfit_auto = not self.outfit_auto
        if self.outfit_auto:
            self.outfit_auto_season = ""        # 马上按今天的节日检查一次
            self._season_checked_day = ""
            self._show_bubble("好~以后过节我自己换衣服🗓️", duration=2.6)
            self._check_outfit_season()
        else:
            self._show_bubble("好的，衣服都听你的~", duration=2.2)
        self._rebuild_tray_menu()
        self._save_state()

    def _check_outfit_season(self, today: Optional[datetime.date] = None) -> None:
        """每天检查一次：进入新的节日季时自动换上那套衣服（这个季节里你自己换过就不再动）。"""
        today = today or datetime.date.today()
        if self._season_checked_day == today.isoformat():
            return
        self._season_checked_day = today.isoformat()
        target = season_outfit_for(today)
        key = f"{target}@{season_start_for(today).isoformat()}"
        if key == self.outfit_auto_season:
            return
        self.outfit_auto_season = key
        o = OUTFIT_BY_ID.get(target)
        if not self.outfit_auto or o is None or not outfit_available(o) or target == self.outfit:
            self.save_soon()
            return
        if not self.outfit_owned(target):
            self._queue_line(f"{o.name}的季节到啦{o.icon}\n小卖部里可以买到哦~")
            self.save_soon()
            return
        self.set_outfit(target, auto=True)

    def _queue_line(self, text: str) -> None:
        if self.speech_bubble is None and self._pet_can_talk_or_idle():
            self._show_bubble(text, duration=3.4)
        else:
            self._say_queue.append(text)

    def buy_outfit(self, oid: str) -> Tuple[bool, str]:
        o = OUTFIT_BY_ID.get(oid)
        if o is None or not outfit_available(o):
            return False, "没有这套衣服哦"
        if self.outfit_owned(oid):
            return False, f"{o.name}已经是你的啦"
        if self.coins < o.price:
            return False, f"金币不够呀，还差 🪙{o.price - self.coins}"
        self.coins -= o.price
        self.owned_outfits.append(oid)
        self._spawn_float_text(f"🪙-{o.price}", QColor("#9A7A50"), offset_x=0.0, delay_y=30.0)
        self._bump("purchases")
        log.info("买衣服 %s（-%d），剩 %d", oid, o.price, self.coins)
        self.set_outfit(oid, quiet=True)
        line = f"新衣服{o.icon}{o.name}！\n马上穿给你看~好看吗？"
        self._show_bubble(line, duration=3.0)
        self._check_achievements()
        self._refresh_economy_windows()
        self._save_state()
        return True, f"买下{o.name}，已经穿上啦"

    def set_outfit(self, oid: str, auto: bool = False, quiet: bool = False) -> bool:
        if oid == self.outfit or oid not in OUTFIT_BY_ID:
            return False
        new = OUTFIT_BY_ID[oid]
        if not outfit_available(new):
            self._show_bubble("这套衣服的图片找不到了…\n（要放在 clothes 文件夹里哦）", duration=3.2)
            return False
        if not self.outfit_owned(oid):
            self._show_bubble(f"{new.name}还没买呢~\n小卖部「装饰」里有哦🛒", duration=3.0)
            return False
        if self.current_outfit().hat_name:
            self._hat_pref = self.has_hat
        cold = oid not in self._outfit_cache
        if cold:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._apply_outfit_assets(oid)
        except Exception as exc:
            log.exception("换衣服失败：%s", exc)
            self._apply_outfit_assets(self.outfit)
            self._show_bubble("呜…这件衣服穿不上…", duration=2.6)
            return False
        finally:
            if cold:
                QApplication.restoreOverrideCursor()
        self.outfit = oid
        self.has_hat = self._hat_pref if new.hat_name else False
        self.apply_ui_theme()       # 边框颜色跟着衣服换
        if self._tray is not None:
            self._tray.setIcon(self._make_tray_icon())
        self._trigger_jelly(0.16)
        self._spawn_golden_stars(count=8)
        self._trigger_happy(duration=1.6, hops=1)
        play_sound_if_exists("bell.wav")
        self._bump("outfit_changes")
        if auto:
            line = {
                "christmas": "12 月啦，换上圣诞装🎄\n（不想换的话右键「换衣服」）",
                "halloween": "万圣节快到啦，变身魔女🎃\n（不想换的话右键「换衣服」）",
                "daily": "节日过完啦，换回私服👕\n（不想换的话右键「换衣服」）",
            }.get(oid, f"到{new.name}的日子啦{new.icon}\n（不想换的话右键「换衣服」）")
        else:
            line = {
                "christmas": "换回圣诞装啦！🎄\n红红的是不是很有节日气氛~",
                "halloween": "变身魔女！🎃\n不给糖就捣蛋哦~",
                "daily": "换上私服啦👕\n今天也要轻松一点哦~",
            }.get(oid, f"换上{new.name}啦！好看吗？")
        if not quiet:
            self._queue_line(line) if auto else self._show_bubble(line, duration=3.0)
        self._rebuild_tray_menu()
        self._save_state()
        self.update()
        return True

    def _start_snow(self) -> None:
        if self.snow_overlay is not None:
            self.snow_overlay.restart_duration()
            return
        geom = self._current_screen_full_geom()
        self.snow_overlay = SnowOverlay(geom, on_finished=self._on_snow_finished)
        self.snow_overlay.show()
        self._bump("snow")
        self._show_bubble("哇！下雪啦❄️好浪漫呀~", duration=2.8)
        self._trigger_happy(duration=2.0, hops=1)
        self._add_stats(mood_delta=10, affection_delta=2)
        play_sound_if_exists("bell.wav")

    def _on_snow_finished(self) -> None:
        self.snow_overlay = None

    def _toggle_sit_mode(self) -> None:
        self.sit_mode = not self.sit_mode
        if self.sit_mode:
            self.corner_mode = False
            self.state = STATE_SITTING
            self.tilt_angle = 0.0
            self._trigger_jelly(0.14)
        else:
            self.state = STATE_IDLE
            self.idle_wait_timer = random.uniform(2.5, 5.5)
            self._trigger_jelly(0.12)
        self.update()

    def _toggle_corner_mode(self) -> None:
        if self.perch_hwnd is not None:
            # 先从窗口上跳下来，落地后再走过去
            self._unperch(fall=True)
            self._after_landing = self._toggle_corner_mode
            return
        work = self._current_work_area()
        if self.corner_mode or self.state == STATE_WALK_TO_CORNER:
            # 回到屏幕中央
            self.corner_mode = False
            self.sit_mode = False
            self.walk_target_x = work.x() + work.width() * 0.5
            self.facing_right = self.walk_target_x > self.anchor_x
            self.walk_phase = 0.0
            self.state = STATE_WALK_TO_CENTER
        else:
            # 跑到右下角墙角面壁
            self.sit_mode = False
            right_margin = max(48.0, self.display_height * 0.34)
            self.walk_target_x = work.x() + work.width() - right_margin
            self.facing_right = self.walk_target_x >= self.anchor_x
            self.walk_phase = 0.0
            self.state = STATE_WALK_TO_CORNER

    def _summon_to_center(self) -> None:
        self._hidden_by_user = False
        self.perch_hwnd = None
        self.perch_rect = None
        self._thrown = False
        self.vx = 0.0
        work = self._current_work_area()
        self.corner_mode = False
        self.sit_mode = False
        self.state = STATE_IDLE
        self.anchor_x = work.x() + work.width() * 0.5
        self.anchor_y = float(work.y() + work.height())
        self.tilt_angle = 0.0
        self._cancel_fullscreen_hide()
        self._update_window_geometry()
        self.show()
        self.raise_()
        self._trigger_jelly(0.18)
        self._spawn_golden_stars(count=5)

    def _quit_app(self) -> None:
        if IS_LINUX:
            try:
                _linux.stop_hotkey_listener()
            except Exception:
                pass
        shutdown_sound_manager()
        self._save_state()
        if self._status_card is not None:
            self._status_card.close()
            self._status_card = None
        for w in (self._todo_window, self._reminder_card, self._welcome_dialog, self._settings_window,
                  self._help_window, self._ach_toast, self._ach_window, self._week_window,
                  self._shop_window, self._quest_window, self._gacha_window, self._gacha_stage,
                  self._ai_chat_window, self._alive(self._ai_settings_window), self._omikuji_window,
                  self._wheel_window, self._alive(self._todo_card)):
            if w is not None:
                w.close()
        hwnd = int(self.winId())
        for hid in (HOTKEY_ID_TOGGLE, HOTKEY_ID_TODO):
            unregister_hotkey(hwnd, hid)
        if self._hotkey_filter is not None:
            QApplication.instance().removeNativeEventFilter(self._hotkey_filter)
        if self.snow_overlay is not None:
            self.snow_overlay.close()
            self.snow_overlay = None
        if self._tray is not None:
            self._tray.hide()
        QApplication.quit()


# =============================================================================
# 程序入口
# =============================================================================

def _single_instance_key() -> str:
    """每个 Windows 用户一把锁（同一台电脑上不同账户互不影响）。"""
    import zlib

    user = os.environ.get("USERNAME") or os.environ.get("USER") or "default"
    return f"KotonePet_SingleInstance_{zlib.crc32(user.encode('utf-8')):08x}"


def notify_running_instance(key: str) -> bool:
    """若已有 Kotone 在运行，通知它出来打招呼并返回 True（本进程随后直接退出）。"""
    if not HAS_QT_NETWORK:
        return False
    sock = QLocalSocket()
    sock.connectToServer(key)
    if not sock.waitForConnected(500):
        return False
    sock.write(b"summon\n")
    sock.flush()
    sock.waitForBytesWritten(500)
    sock.disconnectFromServer()
    return True


def start_instance_server(key: str, app: QApplication):
    """
    抢占单实例锁。返回 (server, already_running)：
    already_running=True 表示同名锁已被另一个 Kotone 占用（几乎同时双击两次的情况）。
    """
    if not HAS_QT_NETWORK:
        return None, False
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if server.listen(key):
        return server, False
    if getattr(server.serverError(), "name", "") == "AddressInUseError":
        return None, True
    # 上次异常退出可能残留同名服务端（主要见于非 Windows 平台），清理后重试
    QLocalServer.removeServer(key)
    if server.listen(key):
        return server, False
    log.warning("单实例服务启动失败: %s", server.errorString())
    return None, False


def attach_instance_server(server: Optional["QLocalServer"], pet: "KotonePet") -> None:
    if server is None:
        return

    def _on_new_connection() -> None:
        while server.hasPendingConnections():
            conn = server.nextPendingConnection()
            if conn is None:
                break
            conn.disconnected.connect(conn.deleteLater)
            pet.on_another_instance_started()

    server.newConnection.connect(_on_new_connection)
    # 加载素材期间若有人重复启动，连接会排队在这里，补处理一次
    _on_new_connection()


def main() -> int:
    setup_logging()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Kotone 桌宠")

    instance_key = _single_instance_key()
    if notify_running_instance(instance_key):
        log.info("已有 Kotone 在运行，本次启动直接退出")
        return 0

    server, already_running = start_instance_server(instance_key, app)
    if already_running:
        notify_running_instance(instance_key)
        log.info("单实例锁已被占用，本次启动直接退出")
        return 0

    log.info("Kotone 启动 (frozen=%s)", IS_FROZEN)
    pet = KotonePet()
    attach_instance_server(server, pet)
    app.setWindowIcon(pet._make_tray_icon())
    pet.setWindowIcon(pet._make_tray_icon())
    pet.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
