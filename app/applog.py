"""Logging bootstrap: one rotating UTF-8 file (dibur.log) + console echo."""
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_PATH = Path(__file__).resolve().parent.parent / "dibur.log"
_FORMAT = "%(asctime)s %(levelname).1s [%(name)s] %(message)s"


def setup(level=logging.INFO):
    root = logging.getLogger()
    if root.handlers:
        return  # configured once per process
    root.setLevel(level)
    formatter = logging.Formatter(_FORMAT, "%Y-%m-%d %H:%M:%S")
    try:
        file_handler = RotatingFileHandler(
            LOG_PATH, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
    except OSError:
        pass
    if sys.stdout:
        console = logging.StreamHandler(sys.stdout)
        console.setFormatter(formatter)
        root.addHandler(console)
