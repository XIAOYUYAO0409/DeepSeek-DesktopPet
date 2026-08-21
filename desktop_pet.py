"""
大肥鱼桌面宠物 v0.6.1
- 无边框、透明背景
- 图片右下角贴窗口右下角，窗口贴屏幕右下角
- ⚙ 齿轮按钮在右下角（弹窗含缩放滑块 + 关闭软件按钮）
- 点击图片：以图片底部中心为原点上/下 Q 弹（手动矩阵，原点真正锁死）
- 空闲随机 3~5 秒播放一次 GIF（播完回静态）
- 缩放滑块 0.5x~1.5x：直接从原图源重缩 pixmap（清晰），窗口/图片都以右下角为锚点
- 静态图：img-Assets/大肥鱼默认静态图.png（默认状态）
- 动态图池子（空闲随机播放）：晃动待机.gif（不消耗米）+ 吃大米饭.gif（消耗米，与原"吃白饭"功能一致）
- 连续点击超过 5 下触发：生气跺脚.gif
- 素材统一放 img-Assets/（pic/ 已弃用）
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes  # 必须显式导入，否则 PyInstaller 不会打包 wintypes 模块
import hashlib
import json
import os
import random
import time
import secrets
import sys
from pathlib import Path

from PySide6.QtCore import (
    Qt, QTimer, QTime, QPoint, QPointF, QEvent, QObject, QThread, Signal, Slot,
)
from PySide6.QtGui import (
    QPixmap, QTransform, QCursor, QPainter, QImageReader,
)
from PySide6.QtWidgets import (
    QApplication, QWidget, QGraphicsView, QGraphicsScene,
    QGraphicsPixmapItem, QToolButton, QPushButton, QLabel,
    QVBoxLayout, QHBoxLayout, QFrame, QSlider, QLineEdit,
)

# -------------------------- 配置 --------------------------
def _resource_base() -> Path:
    """PyInstaller 打包后资源解包在 sys._MEIPASS，源码时用脚本目录"""
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


BASE_DIR = _resource_base()
PIC_PATH = BASE_DIR / "img-Assets" / "大肥鱼默认静态图.png"
RICE_ICON_PATH = BASE_DIR / "img-Assets" / "大米饭200px.png"
PLUS1_PATH = BASE_DIR / "img-Assets" / "+1碗.png"

# 动态图池子：空闲时随机播放其中一个
#   索引0 = 晃动待机.gif（纯待机，不消耗米）
#   索引1 = 吃大米饭.gif（消耗米，与原"吃白饭"功能一致；没米时跳过）
GIF_PATHS = [
    BASE_DIR / "img-Assets" / "晃动待机.gif",   # 索引0：纯待机，不消耗米
    BASE_DIR / "img-Assets" / "吃大米饭.gif",   # 索引1：消耗米（没米时跳过）
    BASE_DIR / "img-Assets" / "记小本本.gif",   # 索引2：空闲随机待机
    BASE_DIR / "img-Assets" / "思考疑惑.gif",   # 索引3：空闲随机待机
]

# 连续点击超过 5 下触发：生气跺脚.gif（不进随机池，单独播放）
ANGRY_PATH = BASE_DIR / "img-Assets" / "生气跺脚.gif"

# 余额变化时随机触发的情绪反应动画（被动反应，不消耗米）
EVENT_PATHS = [
    BASE_DIR / "img-Assets" / "记小本本.gif",
    BASE_DIR / "img-Assets" / "思考疑惑.gif",   # 哥哥口述"疑惑思考"，实际文件名如此
    BASE_DIR / "img-Assets" / "吃大米饭.gif",
]

# 基准高度：f=1.0 时宠物高度（与 gif 600px 源等比后的展示高度）
BASE_HEIGHT = 400

# 缩放范围（倍率）
SCALE_MIN = 0.5
SCALE_MAX = 1.5
SCALE_DEFAULT = 1.0

# 布局缓冲：水平 6%（gif/静态 1px 舍入差），垂直 25%（Q 弹最大 sy≈1.15）
PAD_X = 1.06
PAD_Y = 1.25

GEAR_SIZE = 30
GEAR_MARGIN = 10

# 大米饭图标列
RICE_MAX = 10                # 最多 10 碗
RICE_ICON_GAP = 2            # 图标之间垂直间距
RICE_COL_X_OFFSET = 8        # 图标列距图片右边缘的横向间距
RICE_COL_RIGHT_PAD = 14      # 图标列距窗口右边界的内边距
RICE_LABEL_TOP_GAP = 6       # 剩余大米 label 距宠物图片顶部的距离

POPUP_W = 270
POPUP_H = 322

ANIM_FPS = 60
ANIM_MS = 620
DRAG_THRESHOLD = 5

IDLE_MIN_MS = 3000
IDLE_MAX_MS = 5000

# -------------------------- 工具函数 --------------------------
def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def ease_out(t: float) -> float:
    return 1.0 - (1.0 - t) ** 2


def bounce_curve(t: float) -> float:
    """Q 弹 sy 曲线：压扁 → 拉高 → 回弹 → 回稳（sx 恒 1，只做上下缩放）"""
    if t < 0.10:
        return lerp(1.00, 0.82, ease_out(t / 0.10))
    if t < 0.32:
        return lerp(0.82, 1.15, ease_out((t - 0.10) / 0.22))
    if t < 0.52:
        return lerp(1.15, 1.06, ease_out((t - 0.32) / 0.20))
    if t < 0.72:
        return lerp(1.06, 0.97, ease_out((t - 0.52) / 0.20))
    if t < 0.88:
        return lerp(0.97, 1.02, (t - 0.72) / 0.16)
    return lerp(1.02, 1.00, (t - 0.88) / 0.12)


def make_origin_transform(ox: float, oy: float, sy: float) -> QTransform:
    """
    以 (ox, oy)（item 本地坐标）为不动点、sy 为垂直缩放的矩阵。
    QGraphicsItem.setTransformOriginPoint 只对 setScale/setRotation 生效，
    对 setTransform 无效（缩放仍以 item 原点即左上角为中心）——必须手动构造。
    """
    return QTransform().translate(ox, oy).scale(1.0, sy).translate(-ox, -oy)


# -------------------------- API Key 存储 + 余额请求 --------------------------
# 方案 v3：
# - API Key 本体用 DPAPI 加密（本机当前用户自动可用）→ 支持"打开软件自动请求余额"
# - 密码只做"查看明文"的权限验证：存 PBKDF2 哈希，不参与 API Key 加密
# - 余额请求：GET https://api.deepseek.com/user/balance，每 30s 轮询

import urllib.request

_PBKDF2_ITERATIONS = 200_000
_CONFIG_VERSION = 3

BALANCE_API_URL = "https://api.deepseek.com/user/balance"
BALANCE_POLL_MS = 30_000   # 每 30 秒请求一次


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi_blob(data: bytes) -> _DATA_BLOB:
    buf = ctypes.create_string_buffer(data, len(data))
    return _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))


def dpapi_protect(plain: bytes) -> bytes:
    blob_in = _dpapi_blob(plain)
    blob_out = _DATA_BLOB()
    if not ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def dpapi_unprotect(enc: bytes) -> bytes:
    blob_in = _dpapi_blob(enc)
    blob_out = _DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def _config_path() -> Path:
    """便携式配置：exe 同目录（打包后），源码时用脚本目录"""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent
    return base / "pet_config.json"


def has_saved_api_key() -> bool:
    """是否已保存过 API Key（配置存在且格式为 v3）"""
    cfg = _config_path()
    if not cfg.exists():
        return False
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
        return data.get("version") == _CONFIG_VERSION and bool(data.get("api_key"))
    except Exception:
        return False


def save_api_key(key: str, password: str) -> bool:
    """
    保存 API Key：
    - API Key 本体 DPAPI 加密（程序可自动解密用于余额请求）
    - 密码 PBKDF2 哈希（仅用于"查看明文"的权限验证）
    """
    try:
        raw_salt = os.urandom(16)
        pwd_hash = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), raw_salt, _PBKDF2_ITERATIONS)
        api_enc = dpapi_protect(key.encode("utf-8"))
        payload = {
            "version": _CONFIG_VERSION,
            "pwd_salt": base64.b64encode(raw_salt).decode("ascii"),
            "pwd_hash": base64.b64encode(pwd_hash).decode("ascii"),
            "api_key": base64.b64encode(api_enc).decode("ascii"),
        }
        _config_path().write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False


def load_api_key() -> str | None:
    """程序自动解密 API Key（DPAPI，本机当前用户可用），失败返回 None"""
    cfg = _config_path()
    if not cfg.exists():
        return None
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
        if data.get("version") != _CONFIG_VERSION:
            return None  # 旧格式不再支持
        enc = base64.b64decode(data["api_key"])
        return dpapi_unprotect(enc).decode("utf-8")
    except Exception:
        return None


def verify_password(password: str) -> bool:
    """验证"查看明文"密码（比对 PBKDF2 哈希）"""
    cfg = _config_path()
    if not cfg.exists():
        return False
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
        if data.get("version") != _CONFIG_VERSION:
            return False
        salt = base64.b64decode(data["pwd_salt"])
        stored = base64.b64decode(data["pwd_hash"])
        h = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
        return secrets.compare_digest(h, stored)
    except Exception:
        return False


def fetch_total_balance(api_key: str) -> str | None:
    """
    请求 DeepSeek 账户余额，返回 CNY 的 total_balance 字符串。
    请求失败/无有效数据返回 None。
    """
    try:
        req = urllib.request.Request(
            BALANCE_API_URL,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        infos = data.get("balance_infos") or []
        for info in infos:
            if info.get("currency") == "CNY":
                return str(info.get("total_balance", "")) or None
        if infos:
            return str(infos[0].get("total_balance", "")) or None
        return None
    except Exception:
        return None


class BalanceWorker(QObject):
    """
    常驻后台线程请求 DeepSeek 余额（避免每次新建线程的生命周期崩溃风险）。
    通过 request 信号触发 fetch，result 信号回传结果。
    """
    request = Signal()      # 主线程 → worker 线程：发起一次请求
    result = Signal(str)    # worker 线程 → 主线程：total_balance（空串 = 失败）

    def __init__(self, api_key: str = ""):
        super().__init__()
        self._api_key = api_key

    def set_key(self, api_key: str):
        self._api_key = api_key

    @Slot()
    def fetch(self):
        total = fetch_total_balance(self._api_key)
        self.result.emit(total or "")


class PetView(QGraphicsView):
    """
    宠物专用视图。
    QGraphicsView 的鼠标事件真实路径是走 viewport（内部子控件），事件会在
    view/viewport 内部消化，不会冒泡到 PetWindow——所以直接在 viewport 上
    装事件过滤器，拦截真实必经之路，保证点击一定触发 Q 弹、拖动一定移动窗口。
    """
    clicked = Signal(QPoint)      # 左键点击（未拖动），位置为 viewport 局部坐标
    drag_delta = Signal(QPoint)  # 拖动位移增量（全局坐标）

    def __init__(self, parent=None):
        super().__init__(parent)
        self._press_global: QPoint | None = None
        self._drag = False
        self.viewport().installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is self.viewport():
            et = event.type()
            if et == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                self._press_global = event.globalPosition().toPoint()
                self._drag = False
            elif et == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                if self._press_global is not None and not self._drag:
                    self.clicked.emit(event.position().toPoint())
                self._press_global = None
                self._drag = False
            elif et == QEvent.MouseMove and self._press_global is not None:
                g = event.globalPosition().toPoint()
                moved = (g - self._press_global).manhattanLength()
                if moved > DRAG_THRESHOLD:
                    self._drag = True
                if self._drag:
                    self.drag_delta.emit(g - self._press_global)
                    self._press_global = g
        return super().eventFilter(obj, event)


# -------------------------- 密码输入弹窗 --------------------------
class PasswordDialog(QWidget):
    """
    密码输入小弹窗（无边框矩形扁平）。
    - 保存 API Key 时：设置显示密码
    - 眼睛查看明文时：验证显示密码
    submit_fn(password) -> bool：返回 True 关闭弹窗，False 提示密码错误。
    """

    def __init__(self, parent: QWidget | None = None,
                 title: str = "输入密码",
                 submit_fn=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setFixedSize(270, 176)
        self._submit_fn = submit_fn

        root = QFrame(self)
        root.setObjectName("pwdRoot")
        root.setGeometry(0, 0, 270, 176)

        layout = QVBoxLayout(root)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title_label = QLabel(f"🔒  {title}")
        title_label.setObjectName("pwdTitle")
        layout.addWidget(title_label)

        self.edit_pwd = QLineEdit()
        self.edit_pwd.setObjectName("pwdEdit")
        self.edit_pwd.setEchoMode(QLineEdit.Password)
        self.edit_pwd.setPlaceholderText("输入密码…")
        self.edit_pwd.setCursor(Qt.IBeamCursor)
        self.edit_pwd.returnPressed.connect(self._try_submit)
        layout.addWidget(self.edit_pwd)

        self.lbl_err = QLabel("")
        self.lbl_err.setObjectName("pwdErr")
        layout.addWidget(self.lbl_err)

        layout.addStretch(1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.btn_ok = QPushButton("确认")
        self.btn_ok.setObjectName("btnOk")
        self.btn_ok.setCursor(Qt.PointingHandCursor)
        self.btn_ok.clicked.connect(self._try_submit)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.close)
        btn_row.addWidget(self.btn_ok, 1)
        btn_row.addWidget(self.btn_cancel, 1)
        layout.addLayout(btn_row)

        self.setStyleSheet("""
            QFrame#pwdRoot {
                background: #ffffff;
                border: 1px solid #e2e2e2;
                border-radius: 0;
            }
            QLabel#pwdTitle {
                color: #2b2b2b;
                font-size: 14px;
                font-weight: 600;
                background: transparent;
                border: none;
            }
            QLineEdit#pwdEdit {
                background: #f4f5f7;
                border: 1px solid #d8dbe3;
                border-radius: 0;
                padding: 8px 10px;
                color: #2b2b2b;
                font-size: 13px;
                selection-background-color: #3d7eff;
                selection-color: white;
            }
            QLineEdit#pwdEdit:focus {
                border: 1px solid #3d7eff;
                background: #ffffff;
            }
            QLabel#pwdErr {
                color: #e03030;
                font-size: 12px;
                background: transparent;
                border: none;
                min-height: 16px;
            }
            QPushButton#btnOk {
                background: #3d7eff;
                color: white;
                border: none;
                border-radius: 0;
                padding: 8px 0;
                font-size: 13px;
                font-weight: 500;
            }
            QPushButton#btnOk:hover { background: #2e6fe8; }
            QPushButton#btnOk:pressed { background: #255fd8; }
            QPushButton#btnOk:focus { outline: none; }
            QPushButton#btnCancel {
                background: #eceef2;
                color: #555;
                border: none;
                border-radius: 0;
                padding: 8px 0;
                font-size: 13px;
            }
            QPushButton#btnCancel:hover { background: #e0e3e9; }
            QPushButton#btnCancel:pressed { background: #d3d7de; }
            QPushButton#btnCancel:focus { outline: none; }
        """)

    def _try_submit(self):
        pwd = self.edit_pwd.text()
        if not pwd:
            self.lbl_err.setText("请输入密码")
            self.edit_pwd.setFocus()
            return
        if self._submit_fn and self._submit_fn(pwd):
            self.close()
        else:
            self.lbl_err.setText("密码错误，请重试")
            self.edit_pwd.clear()
            self.edit_pwd.setFocus()


# -------------------------- 弹窗 --------------------------
class SettingsPopup(QWidget):
    """无边框矩形扁平弹窗：缩放滑块 + API Key 输入（密码隐藏/眼睛切换/加密保存） + 关闭软件"""

    def __init__(self, parent: QWidget | None = None,
                 on_scale_changed=None,
                 api_key: str = "",
                 on_save_api_key=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setFixedSize(POPUP_W, POPUP_H)
        self._on_scale_changed = on_scale_changed
        self._on_save_api_key = on_save_api_key

        root = QFrame(self)
        root.setObjectName("popupRoot")
        root.setGeometry(0, 0, POPUP_W, POPUP_H)

        layout = QVBoxLayout(root)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(9)

        title_row = QHBoxLayout()
        title = QLabel("⚙  设置")
        title.setObjectName("popupTitle")
        title_row.addWidget(title)
        title_row.addStretch(1)
        layout.addLayout(title_row)

        # ---- 大肥鱼尺寸 ----
        scale_row = QHBoxLayout()
        scale_label = QLabel("大肥鱼尺寸")
        scale_label.setObjectName("scaleLabel")
        self.lbl_scale = QLabel("100%")
        self.lbl_scale.setObjectName("scaleValue")
        self.lbl_scale.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        scale_row.addWidget(scale_label)
        scale_row.addStretch(1)
        scale_row.addWidget(self.lbl_scale)
        layout.addLayout(scale_row)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setObjectName("scaleSlider")
        self.slider.setRange(int(SCALE_MIN * 100), int(SCALE_MAX * 100))
        self.slider.setValue(int(SCALE_DEFAULT * 100))
        self.slider.setCursor(Qt.PointingHandCursor)
        self.slider.valueChanged.connect(self._on_slider)
        layout.addWidget(self.slider)

        scale_hint = QHBoxLayout()
        h_min = QLabel("0.5x")
        h_min.setObjectName("scaleHint")
        h_max = QLabel("1.5x")
        h_max.setObjectName("scaleHint")
        h_max.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        scale_hint.addWidget(h_min)
        scale_hint.addStretch(1)
        scale_hint.addWidget(h_max)
        layout.addLayout(scale_hint)

        # ---- API Key ----
        key_row = QHBoxLayout()
        key_label = QLabel("API Key")
        key_label.setObjectName("scaleLabel")
        key_row.addWidget(key_label)
        key_row.addStretch(1)
        layout.addLayout(key_row)

        key_edit_row = QHBoxLayout()
        key_edit_row.setSpacing(6)
        self.edit_key = QLineEdit(api_key)
        self.edit_key.setObjectName("keyEdit")
        self.edit_key.setEchoMode(QLineEdit.Password)  # 默认黑点隐藏
        self.edit_key.setPlaceholderText("输入 API Key…")
        self.edit_key.setClearButtonEnabled(False)
        self.edit_key.setCursor(Qt.IBeamCursor)
        key_edit_row.addWidget(self.edit_key, 1)

        self.btn_eye = QToolButton(self)
        self.btn_eye.setObjectName("btnEye")
        self.btn_eye.setText("👁")
        self.btn_eye.setToolTip("显示/隐藏")
        self.btn_eye.setCursor(Qt.PointingHandCursor)
        self.btn_eye.setCheckable(True)
        self.btn_eye.toggled.connect(self._on_eye_toggled)
        key_edit_row.addWidget(self.btn_eye)
        layout.addLayout(key_edit_row)

        # 操作提示（保存结果 / 引导）
        self.lbl_eye_hint = QLabel("")
        self.lbl_eye_hint.setObjectName("eyeHint")
        layout.addWidget(self.lbl_eye_hint)

        # ---- 保存设置 ----
        self.btn_save = QPushButton("保存设置")
        self.btn_save.setObjectName("btnSave")
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.clicked.connect(self._on_save_clicked)
        layout.addWidget(self.btn_save)

        layout.addStretch(1)

        line = QFrame()
        line.setObjectName("popupLine")
        line.setFrameShape(QFrame.HLine)
        layout.addWidget(line)

        self.btn_close = QPushButton("关闭软件")
        self.btn_close.setObjectName("btnClose")
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.clicked.connect(self._on_close_clicked)
        layout.addWidget(self.btn_close)

        self.setStyleSheet("""
            QFrame#popupRoot {
                background: #ffffff;
                border: 1px solid #e2e2e2;
                border-radius: 0;
            }
            QLabel#popupTitle {
                color: #2b2b2b;
                font-size: 14px;
                font-weight: 600;
                background: transparent;
                border: none;
            }
            QLabel#scaleLabel, QLabel#scaleHint {
                color: #666;
                font-size: 12px;
                background: transparent;
                border: none;
            }
            QLabel#eyeHint {
                color: #2e9e4f;
                font-size: 11px;
                background: transparent;
                border: none;
                min-height: 14px;
            }
            QLabel#scaleValue {
                color: #3d7eff;
                font-size: 13px;
                font-weight: 600;
                background: transparent;
                border: none;
                min-width: 48px;
            }
            QSlider#scaleSlider::groove:horizontal {
                height: 4px;
                background: #e6e8ee;
                border-radius: 0;
            }
            QSlider#scaleSlider::sub-page:horizontal {
                background: #3d7eff;
                border-radius: 0;
            }
            QSlider#scaleSlider::handle:horizontal {
                width: 16px;
                height: 16px;
                margin: -6px 0;
                border-radius: 2px;
                background: #3d7eff;
                border: 2px solid #ffffff;
            }
            QSlider#scaleSlider::handle:horizontal:hover {
                background: #2e6fe8;
            }
            QLineEdit#keyEdit {
                background: #f4f5f7;
                border: 1px solid #d8dbe3;
                border-radius: 0;
                padding: 7px 10px;
                color: #2b2b2b;
                font-size: 13px;
                selection-background-color: #3d7eff;
                selection-color: white;
            }
            QLineEdit#keyEdit:focus {
                border: 1px solid #3d7eff;
                background: #ffffff;
            }
            QToolButton#btnEye {
                background: #f4f5f7;
                border: 1px solid #d8dbe3;
                border-radius: 0;
                color: #8a8f9a;
                font-size: 15px;
                min-width: 34px;
                min-height: 30px;
                padding: 0;
                font-family: "Segoe UI Emoji", "Segoe UI Symbol", sans-serif;
            }
            QToolButton#btnEye:hover {
                background: #eceef2;
                color: #4a4f5a;
            }
            QToolButton#btnEye:checked {
                background: #e8f0ff;
                color: #3d7eff;
                border: 1px solid #3d7eff;
            }
            QPushButton#btnSave {
                background: #3d7eff;
                color: white;
                border: none;
                border-radius: 0;
                padding: 8px 0;
                font-size: 13px;
                font-weight: 500;
            }
            QPushButton#btnSave:hover { background: #2e6fe8; }
            QPushButton#btnSave:pressed { background: #255fd8; }
            QPushButton#btnSave:focus { outline: none; }
            QFrame#popupLine {
                background: #e2e2e2;
                border: none;
                max-height: 1px;
            }
            QPushButton#btnClose {
                background: #ff5252;
                color: white;
                border: none;
                border-radius: 0;
                padding: 8px 0;
                font-size: 13px;
                font-weight: 500;
            }
            QPushButton#btnClose:hover { background: #f04040; }
            QPushButton#btnClose:pressed { background: #e03030; }
            QPushButton#btnClose:focus { outline: none; }
        """)

    def _on_slider(self, value: int):
        factor = value / 100.0
        self.lbl_scale.setText(f"{value}%")
        if self._on_scale_changed:
            self._on_scale_changed(factor)

    # ---------- API Key 密码保护流程 ----------
    def _show_password_dialog(self, title: str, submit_fn) -> PasswordDialog:
        dlg = PasswordDialog(self, title=title, submit_fn=submit_fn)
        center = self.mapToGlobal(self.rect().center())
        dlg.move(center - QPoint(dlg.width() // 2, dlg.height() // 2))
        dlg.show()
        dlg.raise_()
        dlg.edit_pwd.setFocus()
        return dlg

    def _on_eye_toggled(self, checked: bool):
        """眼睛按钮：查看明文必须输入密码验证"""
        if not checked:
            # 隐藏：直接切回密码模式
            self.edit_key.setEchoMode(QLineEdit.Password)
            self.btn_eye.setToolTip("显示")
            return
        # 想看明文
        if not has_saved_api_key():
            self.btn_eye.setChecked(False)
            self.lbl_eye_hint.setText("请先填写 API Key 并保存设置")
            return
        self._show_password_dialog("输入显示密码", self._verify_for_reveal)

    def _verify_for_reveal(self, pwd: str) -> bool:
        """密码验证成功才显示明文"""
        if not verify_password(pwd):
            return False  # 密码错误
        plain = load_api_key()
        if plain is None:
            return False
        self.edit_key.setEchoMode(QLineEdit.Normal)
        self.edit_key.setText(plain)
        self.btn_eye.setToolTip("隐藏")
        return True

    def _on_save_clicked(self):
        """保存：先设显示密码，密码确认后才加密存储"""
        key = self.edit_key.text().strip()
        if not key:
            self.lbl_eye_hint.setText("请先输入 API Key")
            self.edit_key.setFocus()
            return
        self._show_password_dialog("设置显示密码",
                                   lambda pwd: self._save_with_pwd(key, pwd))

    def _save_with_pwd(self, key: str, pwd: str) -> bool:
        if self._on_save_api_key:
            ok = self._on_save_api_key(key, pwd)
            if ok:
                self.lbl_eye_hint.setText("已保存 ✓")
                return True
        self.lbl_eye_hint.setText("保存失败")
        return False

    def _on_close_clicked(self):
        QApplication.quit()


# -------------------------- 宠物窗口 --------------------------
class PetWindow(QWidget):
    def __init__(self):
        super().__init__()

        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)

        # 静态图原图源（768×1376，缩放时直接从原图重缩，保证清晰）
        if not PIC_PATH.exists():
            raise FileNotFoundError(f"找不到图片：{PIC_PATH}")
        self._static_src = QPixmap(str(PIC_PATH))
        if self._static_src.isNull():
            raise RuntimeError(f"图片加载失败：{PIC_PATH}")

        # GIF 动态库池子：预读全部 gif 的原始帧（缩放时从原始帧重缩，保证清晰）
        self._gif_pool: list[list[QPixmap]] = []
        self._gif_pool_delays: list[int] = []
        for path in GIF_PATHS:
            frames, delay = self._load_gif_frames(path)
            self._gif_pool.append(frames)
            self._gif_pool_delays.append(delay)
        self._gif_frames = self._gif_pool[0]
        self._gif_delay_ms = self._gif_pool_delays[0]
        # 生气跺脚动画（连续点击触发，单独加载，不进随机池）
        self._angry_frames, self._angry_delay = self._load_gif_frames(ANGRY_PATH)
        # 余额变化触发池：记小本本 / 疑惑思考 / 吃大米饭（被动情绪反应，不消耗米）
        self._event_frames: list[list[QPixmap]] = []
        self._event_delays: list[int] = []
        for _p in EVENT_PATHS:
            _fr, _dl = self._load_gif_frames(_p)
            self._event_frames.append(_fr)
            self._event_delays.append(_dl)
        self._gif_timer = QTimer(self)
        self._gif_timer.timeout.connect(self._on_gif_tick)
        self._gif_idx = 0
        self._is_gif_playing = False

        # 缩放倍率 + 当前显示 pixmap（已缩放到目标尺寸）
        self._scale = SCALE_DEFAULT
        self._static_display = self._make_scaled(self._static_src, BASE_HEIGHT)
        self._cur_pix = self._static_display

        # Q 弹状态
        self._bounce_sy = 1.0

        # 初始 view 尺寸
        self._view_w = int(round(self._static_display.width() * PAD_X))
        self._view_h = int(round(self._static_display.height() * PAD_Y))
        # 窗口宽度 = 图片区 + 大米饭图标列
        self.setFixedSize(self._view_w + self._rice_col_width(), self._view_h)

        # 图形视图（PetView：view 层直接拦截点击/拖动，不依赖事件冒泡）
        self._view = PetView(self)
        self._view.setGeometry(0, 0, self._view_w, self._view_h)
        self._view.setStyleSheet("background: transparent; border: none;")
        self._view.setInteractive(False)
        self._view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._view.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self._view.setFrameShape(QFrame.NoFrame)
        self._view.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._view.clicked.connect(self._on_pet_clicked)
        self._view.drag_delta.connect(self._on_pet_dragged)

        self._scene = QGraphicsScene(self._view)
        self._scene.setSceneRect(0, 0, self._view_w, self._view_h)
        self._view.setScene(self._scene)

        # 图片 item（右下角对齐 view 右下角）
        self._item = QGraphicsPixmapItem(self._cur_pix)
        self._scene.addItem(self._item)
        self._layout_item()
        self._apply_bounce(1.0)

        # ⚙ 设置按钮：窗口右下角
        self._gear = QToolButton(self)
        self._gear.setObjectName("gearBtn")
        self._gear.setText("\u2699")
        self._gear.setFixedSize(GEAR_SIZE, GEAR_SIZE)
        self._gear.setCursor(Qt.PointingHandCursor)
        self._gear.setToolTip("设置")
        self._gear.setStyleSheet("""
            QToolButton#gearBtn {
                background: rgba(0, 0, 0, 110);
                color: white;
                border: none;
                border-radius: %dpx;
                font-family: "Segoe UI Symbol", "Microsoft YaHei", "微软雅黑", sans-serif;
                font-size: 16px;
                font-weight: bold;
            }
            QToolButton#gearBtn:hover { background: rgba(0, 0, 0, 160); }
            QToolButton#gearBtn:pressed { background: rgba(0, 0, 0, 200); }
        """ % (GEAR_SIZE // 2))
        self._gear.clicked.connect(self._open_settings)
        self._place_gear()

        # Q 弹动画状态
        self._anim_timer: QTimer | None = None
        self._anim_start = QTime()
        # 连续点击计数（>5 触发生气跺脚；间隔 >1.5s 视为非连续清零）
        self._click_count = 0
        self._last_click_ms = 0.0

        # 空闲 GIF 定时器
        self._idle_timer = QTimer(self)
        self._idle_timer.setSingleShot(True)
        self._idle_timer.timeout.connect(self._play_gif_once)

        # 弹窗引用
        self._popup: SettingsPopup | None = None
        # 已保存的 API Key（明文不预载——查看需密码验证）
        self._api_key = ""

        # 余额轮询：常驻后台线程 + 30s 定时器（仅在有 API Key 时启动）
        self._balance_timer = QTimer(self)
        self._balance_timer.setInterval(BALANCE_POLL_MS)
        self._balance_timer.timeout.connect(self._refresh_balance)
        self._fetch_busy = False
        self._balance_ready = False
        self._last_balance = None  # 上一次成功获取的余额（用于检测"变化"）
        self._balance_worker = BalanceWorker()
        self._balance_thread = QThread(self)
        self._balance_worker.moveToThread(self._balance_thread)
        self._balance_worker.request.connect(self._balance_worker.fetch)  # 跨线程 queued
        self._balance_worker.result.connect(self._on_balance_result)      # 回主线程
        self._balance_thread.start()

        # 大米饭图标列
        self._rice = RICE_MAX
        self._rice_src = self._load_rice_icon()
        self._rice_pix = self._rice_src
        self._plus1_pix = self._load_plus1()
        self._rice_labels: list[QLabel] = []
        self._lbl_rice_count: QLabel | None = None
        self._build_rice_column()

        # 有保存的 API Key → 自动开始余额请求（窗口显示后启动，避免初始化期线程竞争）
        if has_saved_api_key():
            saved_key = load_api_key()
            if saved_key:
                self._api_key = saved_key
                QTimer.singleShot(500, self._start_balance_poll)

        self._snap_to_bottom_right()
        self._schedule_idle()

    def _start_balance_poll(self):
        """启动余额轮询：立即请求一次 + 每 30s 轮询"""
        self._refresh_balance()
        self._balance_timer.start()

    def shutdown(self):
        """退出前干净停止后台线程（避免 QThread 析构崩溃）"""
        if self._balance_thread is not None and self._balance_thread.isRunning():
            self._balance_timer.stop()
            self._balance_thread.quit()
            self._balance_thread.wait(2000)

    # ---------- 资源 ----------
    @staticmethod
    def _load_gif_frames(path: Path) -> tuple[list[QPixmap], int]:
        """预读单个 GIF 全部帧（跳过空帧），保持原始帧率。返回 (frames, delay_ms)"""
        reader = QImageReader(str(path))
        if not reader.canRead():
            raise RuntimeError(f"GIF 加载失败：{path}")
        frames: list[QPixmap] = []
        delay = 30
        while True:
            img = reader.read()
            if img.isNull():
                break
            if img.width() <= 0 or img.height() <= 0:
                continue  # 跳过空帧
            pm = QPixmap.fromImage(img)
            if not pm.isNull():
                frames.append(pm)
            d = reader.nextImageDelay()
            if d > 0:
                delay = d
        if not frames:
            raise RuntimeError(f"GIF 加载失败：{path}")
        return frames, delay

    def _make_scaled(self, src: QPixmap, target_h: int) -> QPixmap:
        """从源图等比缩放到目标高度（SmoothTransformation，保证清晰）"""
        if src.height() == target_h:
            return src
        target_w = max(1, int(round(src.width() * target_h / src.height())))
        return src.scaled(target_w, target_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    def _target_height(self) -> int:
        return max(1, int(round(BASE_HEIGHT * self._scale)))

    # ---------- 大米饭图标列 ----------
    def _rice_icon_size(self) -> int:
        """图标高度 = 宠物显示高度 ÷ 10（含间距），保证一列高度 = 宠物高度，缩放跟随"""
        pet_h = self._target_height()
        size = (pet_h - (RICE_MAX - 1) * RICE_ICON_GAP) // RICE_MAX
        return max(8, size)

    def _rice_col_width(self) -> int:
        return self._rice_icon_size() + RICE_COL_X_OFFSET + RICE_COL_RIGHT_PAD

    def _load_rice_icon(self) -> QPixmap:
        src = QPixmap(str(RICE_ICON_PATH))
        if src.isNull():
            raise FileNotFoundError(f"找不到大米饭图片：{RICE_ICON_PATH}")
        return src

    def _load_plus1(self) -> QPixmap:
        src = QPixmap(str(PLUS1_PATH))
        if src.isNull():
            raise FileNotFoundError(f"找不到 +1碗 图片：{PLUS1_PATH}")
        return src

    def _build_rice_column(self):
        """构建 10 个图标 label + 剩余大米 label"""
        for _ in range(RICE_MAX):
            lbl = QLabel(self)
            lbl.setStyleSheet("background: transparent;")
            self._rice_labels.append(lbl)

        # 剩余大米 label（只显示余额；未请求到前显示占位）
        self._lbl_rice_count = QLabel(self)
        self._lbl_rice_count.setObjectName("riceCount")
        self._lbl_rice_count.setText("剩余大米：--吨")
        self._lbl_rice_count.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._lbl_rice_count.setStyleSheet("""
            QLabel#riceCount {
                color: #4a3a2a;
                font-size: 12px;
                font-weight: 600;
                background: rgba(255, 255, 255, 215);
                border: 1px solid rgba(0, 0, 0, 26);
                border-radius: 8px;
                padding: 3px 9px;
            }
        """)
        self._layout_rice_column()

    def _layout_rice_column(self):
        """图标大小 = 宠物高÷10（缩放跟随）；剩余大米 label 放宠物图片上方居中"""
        pet_h = self._target_height()
        pet_top = self._view_h - pet_h
        icon_size = self._rice_icon_size()
        self._rice_pix = self._rice_src.scaled(
            icon_size, icon_size, Qt.KeepAspectRatio, Qt.SmoothTransformation)

        col_x = self._view_w + RICE_COL_X_OFFSET
        y = pet_top
        for lbl in self._rice_labels:
            lbl.setPixmap(self._rice_pix)
            lbl.setFixedSize(icon_size, icon_size)
            lbl.move(col_x, y)
            y += icon_size + RICE_ICON_GAP

        # 剩余大米：宠物图片上方，水平居中于图片
        if self._lbl_rice_count is not None:
            self._lbl_rice_count.adjustSize()
            lx = max(4, self._view_w // 2 - self._lbl_rice_count.width() // 2)
            ly = pet_top - self._lbl_rice_count.height() - RICE_LABEL_TOP_GAP
            self._lbl_rice_count.move(lx, max(2, ly))
            self._lbl_rice_count.raise_()

    def _update_rice_ui(self):
        """根据当前 _rice 更新图标可见性（剩余大米 label 只显示余额，不在此处改）"""
        for i, lbl in enumerate(self._rice_labels):
            lbl.setVisible(i >= RICE_MAX - self._rice)

    def _consume_rice(self, n: int = 1):
        """吃白饭扣米（不会变负）"""
        self._rice = max(0, self._rice - n)
        self._update_rice_ui()

    def _add_rice(self, n: int = 1) -> int:
        """点击加米，上限 RICE_MAX。返回实际加的数量（满碗时为 0）"""
        add = min(n, RICE_MAX - self._rice)
        if add <= 0:
            return 0
        self._rice += add
        self._update_rice_ui()
        return add

    def _show_rice_feedback(self, local_pos: QPoint, n: int = 1):
        """在点击位置上方显示 '+1碗' 图片（上升 + 渐隐）"""
        from PySide6.QtCore import QPropertyAnimation, QEasingCurve
        from PySide6.QtWidgets import QGraphicsOpacityEffect

        lbl = QLabel(self)
        lbl.setPixmap(self._plus1_pix)
        lbl.setFixedSize(self._plus1_pix.width(), self._plus1_pix.height())
        lbl.setStyleSheet("background: transparent;")
        # 放在点击位置正上方
        lbl.move(local_pos.x() - lbl.width() // 2,
                 local_pos.y() - lbl.height() - 10)
        lbl.show()
        lbl.raise_()

        # 上升动画
        anim_pos = QPropertyAnimation(lbl, b"pos")
        anim_pos.setStartValue(lbl.pos())
        anim_pos.setEndValue(lbl.pos() + QPoint(0, -36))
        anim_pos.setDuration(850)
        anim_pos.setEasingCurve(QEasingCurve.OutCubic)

        # 渐隐动画
        op = QGraphicsOpacityEffect(lbl)
        lbl.setGraphicsEffect(op)
        anim_op = QPropertyAnimation(op, b"opacity")
        anim_op.setStartValue(1.0)
        anim_op.setEndValue(0.0)
        anim_op.setDuration(850)

        holder = {"lbl": lbl, "pos": anim_pos, "op": anim_op}
        anim_op.finished.connect(lbl.deleteLater)
        if not hasattr(self, "_rice_fx"):
            self._rice_fx = []
        self._rice_fx.append(holder)
        anim_op.finished.connect(lambda h=holder: self._rice_fx.remove(h) if h in self._rice_fx else None)

        anim_pos.start()
        anim_op.start()

    # ---------- 布局 ----------
    def _layout_item(self):
        """图片右下角贴 view 右下角"""
        p = self._item.pixmap()
        self._item.setPos(self._view_w - p.width(), self._view_h - p.height())

    def _apply_bounce(self, sy: float):
        """Q 弹：围绕图片底部中心垂直缩放（sx 恒 1），原点用手动矩阵锁死"""
        p = self._item.pixmap()
        ox = p.width() / 2.0
        oy = float(p.height())
        self._item.setTransform(make_origin_transform(ox, oy, sy))

    def _place_gear(self):
        self._gear.move(
            self._view_w - GEAR_SIZE - GEAR_MARGIN,
            self._view_h - GEAR_SIZE - GEAR_MARGIN,
        )

    def _snap_to_bottom_right(self):
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        margin = 24
        self.move(avail.right() - self.width() + 1 - margin,
                  avail.bottom() - self.height() + 1 - margin)

    # ---------- 缩放（以右下角为锚点） ----------
    def set_scale(self, factor: float):
        f = max(SCALE_MIN, min(SCALE_MAX, factor))
        if abs(f - self._scale) < 0.001:
            return
        self._scale = f

        old_w, old_h = self.width(), self.height()

        # 从原图源重缩静态图（清晰）
        self._static_display = self._make_scaled(self._static_src, self._target_height())
        # 重新计算 view 尺寸
        self._view_w = int(round(self._static_display.width() * PAD_X))
        self._view_h = int(round(self._static_display.height() * PAD_Y))

        # 当前显示内容：静态图直接换图；gif 播放中则下一帧自动按新尺寸重缩
        if not self._is_gif_playing:
            self._cur_pix = self._static_display
            self._item.setPixmap(self._cur_pix)

        new_w = self._view_w + self._rice_col_width()
        self.setFixedSize(new_w, self._view_h)
        self._view.setGeometry(0, 0, self._view_w, self._view_h)
        self._scene.setSceneRect(0, 0, self._view_w, self._view_h)
        self._layout_item()
        self._apply_bounce(1.0)
        self._place_gear()
        self._layout_rice_column()  # 大米列位置随窗口更新

        # 窗口以右下角为锚点：右下角保持不动（向左上扩展/收缩）
        self.move(self.pos().x() + (old_w - new_w),
                  self.pos().y() + (old_h - self._view_h))

    # ---------- GIF ----------
    def _schedule_idle(self):
        self._idle_timer.stop()
        self._idle_timer.start(random.randint(IDLE_MIN_MS, IDLE_MAX_MS))

    def _play_gif_once(self):
        if self._is_gif_playing or not self._gif_pool:
            return
        # 从动态库池子中随机选一个 gif 播放
        # 没米了就不再播放吃白饭（吃白饭 = 索引1，唯一消耗米的动画）
        candidates = self._gif_pool
        if self._rice <= 0 and len(self._gif_pool) > 1:
            candidates = [self._gif_pool[0]] + self._gif_pool[2:]
        gi = random.randrange(len(candidates))
        self._gif_frames = candidates[gi]
        # 找回原始池子中的真实索引，取对应 delay / 判断是否耗米
        real_idx = self._gif_pool.index(self._gif_frames)
        self._gif_delay_ms = self._gif_pool_delays[real_idx]
        if real_idx == 1:  # 吃大米饭
            self._consume_rice(1)  # 开始吃白饭 → 少一碗
        self._is_gif_playing = True
        self._gif_idx = 0
        self._show_gif_frame(self._gif_frames[0])
        self._gif_timer.start(self._gif_delay_ms)

    def _show_gif_frame(self, frame: QPixmap):
        # 从原始帧按当前缩放重缩（30ms 帧间隔内完成，开销 < 2ms）
        scaled = self._make_scaled(frame, self._target_height())
        self._cur_pix = scaled
        self._item.setPixmap(scaled)
        self._layout_item()
        self._apply_bounce(self._bounce_sy)

    def _on_gif_tick(self):
        self._gif_idx += 1
        if self._gif_idx >= len(self._gif_frames):
            self._gif_timer.stop()
            self._is_gif_playing = False
            self._cur_pix = self._static_display
            self._item.setPixmap(self._cur_pix)
            self._layout_item()
            self._apply_bounce(self._bounce_sy)
            self._schedule_idle()
            return
        self._show_gif_frame(self._gif_frames[self._gif_idx])

    def _play_angry(self):
        """连续点击触发的生气跺脚动画（可打断当前播放的 idle gif，不消耗米）"""
        if not self._angry_frames:
            return
        # 打断当前可能存在的播放（狂点时确保生气一定能出来）
        self._gif_timer.stop()
        self._is_gif_playing = False
        self._gif_frames = self._angry_frames
        self._gif_delay_ms = self._angry_delay
        self._is_gif_playing = True
        self._gif_idx = 0
        self._show_gif_frame(self._angry_frames[0])
        self._gif_timer.start(self._gif_delay_ms)
        self._idle_timer.stop()

    def _play_event(self):
        """余额变化时随机触发的情绪反应动画（记小本本/疑惑思考/吃大米饭之一，被动反应不消耗米）"""
        if not self._event_frames:
            return
        # 打断当前可能存在的播放
        self._gif_timer.stop()
        self._is_gif_playing = False
        i = random.randrange(len(self._event_frames))
        self._gif_frames = self._event_frames[i]
        self._gif_delay_ms = self._event_delays[i]
        self._is_gif_playing = True
        self._gif_idx = 0
        self._show_gif_frame(self._gif_frames[0])
        self._gif_timer.start(self._gif_delay_ms)
        self._idle_timer.stop()

    # ---------- Q 弹 ----------
    def start_bounce(self):
        if self._anim_timer is not None and self._anim_timer.isActive():
            return
        self._anim_start = QTime.currentTime()
        self._anim_timer = QTimer(self)
        self._anim_timer.setTimerType(Qt.PreciseTimer)
        self._anim_timer.timeout.connect(self._tick_bounce)
        self._anim_timer.start(max(1, 1000 // ANIM_FPS))

    def _tick_bounce(self):
        elapsed = self._anim_start.msecsTo(QTime.currentTime())
        t = min(1.0, elapsed / ANIM_MS)
        self._bounce_sy = bounce_curve(t)
        self._apply_bounce(self._bounce_sy)
        if t >= 1.0:
            assert self._anim_timer is not None
            self._anim_timer.stop()
            self._bounce_sy = 1.0
            self._apply_bounce(1.0)

    # ---------- 弹窗 ----------
    def _open_settings(self):
        if self._popup is not None and self._popup.isVisible():
            self._popup.close()
        self._popup = SettingsPopup(
            self,
            on_scale_changed=self.set_scale,
            api_key=self._api_key,
            on_save_api_key=self._save_api_key,
        )
        popup_x = self.x() - POPUP_W - 8
        popup_y = self.y() + 12
        self._popup.move(popup_x, popup_y)
        self._popup.show()

    def _save_api_key(self, key: str, password: str) -> bool:
        """保存 API Key（DPAPI 加密 + 密码哈希），成功返回 True；保存后立即请求余额"""
        ok = save_api_key(key, password)
        if ok:
            self._api_key = key
            self._refresh_balance()      # 立即请求一次
            self._balance_timer.start()  # 每 30s 轮询
        return ok

    # ---------- 余额请求（DeepSeek /user/balance，每 30s） ----------
    def _refresh_balance(self):
        if not self._api_key or self._fetch_busy:
            return  # 上一轮还没结束，跳过
        self._fetch_busy = True
        self._balance_worker.set_key(self._api_key)
        self._balance_worker.request.emit()  # queued 到后台线程执行

    def _on_balance_result(self, total: str):
        self._fetch_busy = False
        if total:
            self._balance_ready = True
            # 余额变化检测：首次成功不算"变化"；之后与上次不同则随机触发情绪反应
            if getattr(self, "_last_balance", None) is not None and total != self._last_balance:
                self._play_event()
            self._last_balance = total
            if self._lbl_rice_count is not None:
                self._lbl_rice_count.setText(f"剩余大米：{total}吨")
                self._lbl_rice_count.adjustSize()
                self._layout_rice_column()
        elif not getattr(self, "_balance_ready", False):
            # 首次请求失败：显示占位
            if self._lbl_rice_count is not None:
                self._lbl_rice_count.setText("剩余大米：--吨")
                self._lbl_rice_count.adjustSize()
                self._layout_rice_column()

    # ---------- 点击 / 拖动（由 PetView 信号驱动） ----------
    def _on_pet_clicked(self, viewport_pos: QPoint):
        """点击宠物：连续点击 >5 下触发生气跺脚；否则 Q 弹 + 加一碗米 + 重置空闲 GIF 计时"""
        # 连续点击判定：两次点击间隔超过 1.5s 视为非连续，计数清零
        now = time.monotonic()
        if now - self._last_click_ms > 1.5:
            self._click_count = 0
        self._last_click_ms = now
        self._click_count += 1
        if self._click_count > 5:
            self._play_angry()
            self._click_count = 0
            return
        # 正常点击：Q 弹 + 加一碗米 + 重置空闲
        self.start_bounce()
        self._schedule_idle()
        # 视口坐标 → 窗口坐标（view 在窗口内的偏移为 0）
        local_pos = viewport_pos
        added = self._add_rice(1)
        if added > 0:
            self._show_rice_feedback(local_pos, added)

    def _on_pet_dragged(self, delta: QPoint):
        self.move(self.pos() + delta)


# -------------------------- 入口 --------------------------
def main():
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    app.setApplicationName("大肥鱼桌面宠物")

    pet = PetWindow()
    pet.show()
    app.aboutToQuit.connect(pet.shutdown)  # 退出前停止后台线程，防止崩溃
    QTimer.singleShot(300, pet.start_bounce)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
