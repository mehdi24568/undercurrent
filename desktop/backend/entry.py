"""Entry point for the packaged desktop backend (PyInstaller)."""

import multiprocessing
import os
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()  # joblib / scikit-learn may start worker processes
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:  # windowed launch without inherited handles
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115
    from undercurrent.cli import main
    sys.exit(main(sys.argv[1:]))
