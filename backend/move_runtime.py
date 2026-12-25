"""Offline migration for the default SQLite installation. Run from the project root."""
from pathlib import Path
import os
import sqlite3
from dotenv import dotenv_values
from backend.app.core.runtime import private_home


def move_runtime(root, home):
    if home.resolve().is_relative_to(root.resolve()):
        raise ValueError("Select a private folder outside the checkout.")
    config = dotenv_values(root / ".env")
    if (config.get("DATABASE_URL") != "sqlite:///tasks_fallback.db"
            or config.get("CREDENTIALS_FILE", "credentials.json") != "credentials.json"):
        raise ValueError("Only the default SQLite and OAuth filenames are supported.")
    files = [root / name for name in ("tasks_fallback.db", "credentials.json", ".env")]
    if any(p.is_symlink() or not p.is_file() for p in files):
        raise ValueError("Expected three regular runtime files.")
    if list(root.glob("tasks_fallback.db-*")):
        raise RuntimeError("Close SQLite and checkpoint journal files before moving.")
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    if any((home / p.name).exists() for p in files) or list(home.glob("tasks_fallback.db-*")):
        raise FileExistsError("Destination already contains runtime data.")
    if home.stat().st_dev != root.stat().st_dev:
        raise ValueError("Use a destination on the same volume.")
    db = sqlite3.connect(files[0].as_uri() + "?mode=rw", uri=True, timeout=0)
    try:
        db.execute("BEGIN EXCLUSIVE")
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise RuntimeError("Database integrity check failed.")
    finally:
        db.close()
    moved = []
    try:
        for src in files:
            dest = home / src.name
            src.rename(dest)
            moved.append((src, dest))
            if os.name != "nt":
                dest.chmod(0o600)
    except Exception:
        for src, dest in reversed(moved):
            dest.rename(src)
        raise


if __name__ == "__main__":
    if input("Stop all SendyBuddy processes and back up first. Type MOVE to proceed: ") == "MOVE":
        move_runtime(Path(__file__).resolve().parents[1], private_home())
        print("Runtime files moved. Restart the backend and sign in.")
