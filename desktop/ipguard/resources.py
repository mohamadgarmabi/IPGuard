import os
import sys


def base_dir() -> str:
    """Folder that holds linux/ and assets/ (source tree or PyInstaller bundle)."""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource(*parts: str) -> str:
    return os.path.join(base_dir(), *parts)
