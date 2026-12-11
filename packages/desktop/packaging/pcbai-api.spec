# PyInstaller specification for the PCBai localhost API sidecar.
# Build from the repository root with:
#   pyinstaller --clean --noconfirm packages/desktop/packaging/pcbai-api.spec

from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[2]
CORE = ROOT / "packages" / "core" / "pcbai_core"

datas = [
    (str(CORE / "gen" / "data"), "pcbai_core/gen/data"),
    (str(CORE / "kicad" / "templates"), "pcbai_core/kicad/templates"),
]

a = Analysis(
    [str(ROOT / "packages" / "desktop" / "packaging" / "sidecar_entry.py")],
    pathex=[str(ROOT / "packages" / "core"), str(ROOT / "packages" / "api")],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "pcbai_api.app",
        "pcbai_api.sidecar",
        "uvicorn.lifespan.on",
        "uvicorn.protocols.http.h11_impl",
        "uvicorn.protocols.websockets.wsproto_impl",
        "uvicorn.protocols.websockets.websockets_impl",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "IPython",
        "ipykernel",
        "jupyter_client",
        "jupyter_core",
        "keyring",
        "matplotlib",
        "matplotlib_inline",
        "notebook",
        "numpy",
        "pandas",
        "PIL",
        "scipy",
        "zmq",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="pcbai-api",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
