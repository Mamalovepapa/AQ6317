# PyInstaller build of the AQ6317 program: one folder, dist/AQ6317/AQ6317.exe (PLAN step 7).
#
# Build on Windows with 64-bit Python 3.12 (see README "Build the .exe"):
#     pyinstaller aq6317.spec
# The PC that runs it needs no Python. GPIB mode needs a VISA driver (NI-VISA or Keysight IO
# Libraries); demo mode needs nothing.

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

datas = [
    ("aq6317/ui/style.qss", "aq6317/ui"),          # app.py reads these next to its own files
    ("aq6317/ui/icons", "aq6317/ui/icons"),
]
datas += copy_metadata("pyvisa")                    # PyVISA reads its own version

# PyVISA loads its VISA wrapper by name (pyvisa.ctwrapper for NI / Keysight VISA).
hiddenimports = collect_submodules("pyvisa", filter=lambda name: ".testsuite" not in name)

# Not used by the program: leaving them out keeps the folder smaller. (pydoc and unittest stay:
# pyqtgraph imports pydoc.) pyqtgraph.opengl needs PyOpenGL, which the program does not use.
excludes = [
    "tkinter", "pytest", "IPython", "matplotlib", "scipy", "PIL", "pyqtgraph.opengl",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel", "PySide6.QtWebSockets", "PySide6.QtQml", "PySide6.QtQuick",
    "PySide6.QtQuickWidgets", "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtGraphs", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtBluetooth",
    "PySide6.QtPositioning", "PySide6.QtLocation", "PySide6.QtSensors", "PySide6.QtSerialPort",
    "PySide6.QtNetworkAuth", "PySide6.QtRemoteObjects", "PySide6.QtScxml", "PySide6.QtSql",
    "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtSpatialAudio",
    "PySide6.QtTextToSpeech", "PySide6.QtHttpServer",
]

a = Analysis(
    ["run_aq6317.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AQ6317",
    console=False,          # a window program; errors go to its Log panel (app.ErrorRelay)
    upx=False,              # UPX can damage Qt DLLs and makes virus scanners suspicious
    debug=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    upx=False,
    name="AQ6317",
)
