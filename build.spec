# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec - one-file, windowed, dependency-pruned build

EXCLUDES = [
    # unused Qt modules (all pulled in by PySide6 hook otherwise)
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.QtQuickWidgets",
    "PySide6.QtQuickControls2", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick", "PySide6.QtWebChannel", "PySide6.QtWebSockets",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtSpatialAudio",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DInput", "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation", "PySide6.Qt3DExtras", "PySide6.QtCharts",
    "PySide6.QtDataVisualization", "PySide6.QtGraphs", "PySide6.QtGraphsWidgets",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtBluetooth", "PySide6.QtNfc",
    "PySide6.QtPositioning", "PySide6.QtLocation", "PySide6.QtSerialPort",
    "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtUiTools",
    "PySide6.QtHelp", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtSvg",
    "PySide6.QtSvgWidgets", "PySide6.QtNetworkAuth", "PySide6.QtRemoteObjects",
    "PySide6.QtScxml", "PySide6.QtStateMachine", "PySide6.QtTextToSpeech",
    "PySide6.QtHttpServer", "PySide6.QtConcurrent",
    # heavy stdlib / third-party never imported by this app
    "tkinter", "matplotlib", "scipy", "pandas", "IPython", "jupyter", "notebook",
    "pytest", "setuptools", "pip", "wheel", "pydoc_data", "lib2to3",
    "google", "googleapiclient", "google_auth_httplib2", "protobuf",
]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[
        "undetected_chromedriver",
        "selenium.webdriver.chrome.service",
        "selenium.webdriver.common.by",
        "selenium.webdriver.common.keys",
        "PIL.Image",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)
DROP_BINARIES = (
    "cv2\\opencv_videoio_ffmpeg490",
    "selenium\\webdriver\\common\\macos\\",
    "selenium\\webdriver\\common\\linux\\",
    "PySide6\\Qt6Quick",
    "PySide6\\Qt6Qml",
    "PySide6\\Qt6Pdf",
    "PySide6\\opengl32sw",
    "PIL\\_avif",
)
a.binaries = [b for b in a.binaries if not any(k.lower() in b[0].lower() for k in DROP_BINARIES)]
a.datas = [d for d in a.datas if "translations" not in str(d[0]).lower()]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="TikTokAutoScheduler",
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
)
