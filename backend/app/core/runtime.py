"""Keep private installation files outside the source checkout."""
import os
from pathlib import Path


def private_home():
    base = Path(os.getenv("LOCALAPPDATA") or os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share")
    return Path(os.getenv("SENDYBUDDY_HOME") or base / "SendyBuddy").expanduser().resolve()


def runtime_home(root):
    home = private_home()
    if os.getenv("SENDYBUDDY_HOME"):
        return home
    if (root / ".env").exists():
        if (home / ".env").exists():
            raise RuntimeError("Two configurations found. Set SENDYBUDDY_HOME explicitly.")
        return root
    return home
