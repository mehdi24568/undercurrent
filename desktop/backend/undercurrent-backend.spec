# PyInstaller spec for the Undercurrent desktop backend (one-folder build).
# Build:  python -m PyInstaller desktop/backend/undercurrent-backend.spec --noconfirm --distpath desktop/dist-backend --workpath desktop/build-backend
# -*- mode: python ; coding: utf-8 -*-
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

here = os.path.abspath(SPECPATH)  # noqa: F821 - provided by PyInstaller
backend_src = os.path.normpath(os.path.join(here, "..", "..", "backend"))

hidden = (
    collect_submodules("undercurrent")
    + collect_submodules("uvicorn")
    + collect_submodules("sqlalchemy.dialects.sqlite")
    + ["multipart", "python_multipart", "openpyxl", "xlrd", "tzdata"]
)

a = Analysis(  # noqa: F821
    [os.path.join(here, "entry.py")],
    pathex=[backend_src],
    # SEC records and a reading of public token contracts, which work without a network connection
    datas=[(os.path.join(backend_src, "undercurrent", "chain", "snapshots"), os.path.join("undercurrent", "chain", "snapshots")),
           (os.path.join(backend_src, "undercurrent", "credit", "bundled"), os.path.join("undercurrent", "credit", "bundled")),
           *collect_data_files("tzdata")],  # Windows has no time zones of its own
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    # Installed next to the application on some build machines, used by none of its parts
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "PyInstaller", "numpy", "pandas", "scipy", "sklearn", "lightgbm", "PIL", "lxml"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz, a.scripts, [], exclude_binaries=True, name="undercurrent-backend", debug=False, strip=False, upx=False,
    console=True,  # the desktop shell hides the window (windowsHide) and captures stdout/stderr to the log folder
    # Windows only: the backend runs hidden, and on macOS a .ico would need Pillow to convert
    icon=os.path.join(here, "..", "build", "icon.ico") if sys.platform == "win32" else None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="undercurrent-backend")  # noqa: F821
