# PyInstaller spec for PDFMaker.exe — equivalent to the CLI build in
# .github/workflows/build-exe.yml, plus: UPX disabled (UPX-packed
# executables trigger many antivirus false positives) and the Windows
# version-info resource embedded. Build with:  pyinstaller pdfmaker.spec
import os

from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = collect_all("webview")
for _pkg in ("PIL", "reportlab", "pythonnet", "clr_loader"):
    _d, _b, _h = collect_all(_pkg)
    datas += _d; binaries += _b; hiddenimports += _h

a = Analysis(
    ["pdfmaker.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PDFMaker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # never UPX-pack: major antivirus false-positive trigger
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # windowed app, no console
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,  # unsigned (no code-signing certificate)
    entitlements_file=None,
    icon="icon.ico" if os.path.exists("icon.ico") else None,
    version="version_info.txt",
)
