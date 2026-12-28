# PyInstaller spec for the Undercurrent desktop backend (one-folder build).
# Build:  python -m PyInstaller desktop/backend/undercurrent-backend.spec --noconfirm --distpath desktop/dist-backend --workpath desktop/build-backend
# -*- mode: python ; coding: utf-8 -*-
import os
import sys

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

here = os.path.abspath(SPECPATH)  # noqa: F821 - provided by PyInstaller
backend_src = os.path.normpath(os.path.join(here, "..", "..", "backend"))

hidden = (
    collect_submodules("undercurrent")
    + collect_submodules("uvicorn")
    + collect_submodules("sqlalchemy.dialects.sqlite")
    + ["multipart", "python_multipart", "rapidfuzz.fuzz", "rapidfuzz.process", "sklearn.utils._typedefs",
       "sklearn.neighbors._partition_nodes", "scipy.special._cdflib", "openpyxl"]
)

a = Analysis(  # noqa: F821
    [os.path.join(here, "entry.py")],
    pathex=[backend_src],
    binaries=collect_dynamic_libs("lightgbm"),
    # recorded public-contract readings and the SEC snapshot, shown when the app has no network connection
    datas=[(os.path.join(backend_src, "undercurrent", "onchain", "snapshots"), os.path.join("undercurrent", "onchain", "snapshots")),
           (os.path.join(backend_src, "undercurrent", "real", "bundled"), os.path.join("undercurrent", "real", "bundled"))],
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    # Cloud AI SDKs, notebooks, plotting and test tooling are not part of the desktop app
    excludes=["tkinter", "matplotlib", "IPython", "jupyter", "notebook", "pytest", "anthropic", "PyInstaller"],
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
