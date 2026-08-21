# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['desktop_pet.py'],
    pathex=[],
    binaries=[],
    datas=[
        # 素材统一放 img-Assets/（干净素材库，整目录收集；勿放 psd/超大源文件）
        ('img-Assets', 'img-Assets'),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # ---- PySide6 子模块：宠物只用 Core/Gui/Widgets，其余全剔除（零功能损失）----
        'PySide6.Qt3DAnimation', 'PySide6.Qt3DRender', 'PySide6.Qt3DInput', 'PySide6.Qt3DCore',
        'PySide6.Qt3DExtras', 'PySide6.Qt3DLogic', 'PySide6.QtConcurrent', 'PySide6.QtDBus',
        'PySide6.QtDesigner', 'PySide6.QtHelp', 'PySide6.QtNetwork', 'PySide6.QtNetworkAuth',
        'PySide6.QtOpenGL', 'PySide6.QtOpenGLWidgets', 'PySide6.QtPrintSupport', 'PySide6.QtQml',
        'PySide6.QtQuick', 'PySide6.QtQuickControls2', 'PySide6.QtQuickTest', 'PySide6.QtQuickWidgets',
        'PySide6.QtSql', 'PySide6.QtSvg', 'PySide6.QtSvgWidgets', 'PySide6.QtTest', 'PySide6.QtUiTools',
        'PySide6.QtXml', 'PySide6.QtXmlPatterns', 'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets',
        'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtWebEngineQuick',
        'PySide6.QtWebView', 'PySide6.QtLocation', 'PySide6.QtPositioning', 'PySide6.QtBluetooth',
        'PySide6.QtNfc', 'PySide6.QtRemoteObjects', 'PySide6.QtSerialPort', 'PySide6.QtScxml',
        'PySide6.QtSensors', 'PySide6.QtStateMachine', 'PySide6.QtCharts', 'PySide6.QtDataVisualization',
        'PySide6.QtGraphs', 'PySide6.QtTextToSpeech', 'PySide6.QtLabs', 'PySide6.QtPdf', 'PySide6.QtPdfWidgets',
        # ---- 标准库冗余（宠物运行用不到）----
        'tkinter', 'unittest', 'pydoc', 'doctest', 'lib2to3', 'ensurepip', 'pip', 'setuptools', 'curses',
    ],
    noarchive=False,
    optimize=1,
)

# ---- 瘦身核心：按真实命名(带 PySide6\ 前缀)剔除宠物用不到的二进制 ----
# 实测 a.binaries 里 Qt 库形如 'PySide6\Qt6Core.dll'；宠物只用 Core/Gui/Widgets，
# 其余（Network/Svg、各 imageformat/platform/icon 插件、软件 OpenGL 渲染器）均可剔除。
import os as _os
def _norm(name):
    return name.lower().replace('\\', '/')
def _base(name):
    return _norm(name).rsplit('/', 1)[-1]
def _should_drop(name):
    n = _norm(name)
    b = _base(name)
    # 核心三件套保留；其余 PySide6\Qt6*.dll 全部剔除
    if n.startswith('pyside6/qt6'):
        return b not in ('qt6core.dll', 'qt6gui.dll', 'qt6widgets.dll')
    # imageformats：仅保留 gif(动图) 与 ico(图标)，其余格式插件剔除
    if 'plugins/imageformats/' in n:
        return b not in ('qgif.dll', 'qico.dll')
    # platforms：仅保留 qwindows（桌面窗口），其余平台插件剔除
    if 'plugins/platforms/' in n:
        return b != 'qwindows.dll'
    # iconengines / generic 插件用不到
    if 'plugins/iconengines/' in n or 'plugins/generic/' in n:
        return True
    # 软件 OpenGL 渲染器（约 15MB），2D 宠物不需要
    if b == 'opengl32sw.dll':
        return True
    return False
_dropped_mb = 0.0
_kept = []
for b in a.binaries:
    if _should_drop(b[0]):
        try:
            _dropped_mb += _os.path.getsize(b[1]) / 1048576.0
        except Exception:
            pass
    else:
        _kept.append(b)
print(f"[slim] 剔除二进制体积约: {_dropped_mb:.1f} MB，剩余 {len(_kept)} 个")
with open('build_bak/kept_binaries.txt', 'w', encoding='utf-8') as _kf:
    for b in sorted(_kept, key=lambda x: x[0].lower()):
        _kf.write(b[0] + "\n")
a.binaries = _kept
# 同步剔除 qml / QtQml 等大体积资源目录
a.datas = [d for d in a.datas if not (_norm(d[0]).startswith('qml') or _norm(d[0]).startswith('qtqml'))]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='大肥鱼桌面宠物0.6.1',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['大肥鱼_icon.ico'],
)
