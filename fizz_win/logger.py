import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_INITIALIZED = False


def get_log_path() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "fizz-rgb" / "fizz.log"
    return Path.home() / ".config" / "fizz-rgb" / "fizz.log"


def get_logger(name: str = "fizz") -> logging.Logger:
    global _INITIALIZED
    root = logging.getLogger("fizz")
    if not _INITIALIZED:
        _INITIALIZED = True
        root.setLevel(logging.INFO)
        root.propagate = False
        try:
            log_path = get_log_path()
            log_path.parent.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(
                log_path,
                maxBytes=256 * 1024,
                backupCount=2,
                encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
            root.addHandler(handler)
        except Exception:
            root.addHandler(logging.NullHandler())
    if name == "fizz" or name.startswith("fizz."):
        return logging.getLogger(name)
    return root.getChild(name)
