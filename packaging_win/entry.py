"""Amorçage PyInstaller sans console."""

import multiprocessing
import os
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    for channel in ("stdout", "stderr"):
        if getattr(sys, channel) is None:
            setattr(sys, channel, open(os.devnull, "w", encoding="utf-8"))
    from astra.startup import main

    raise SystemExit(main())
