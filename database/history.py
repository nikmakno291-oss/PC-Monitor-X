import os
import sqlite3
import sys
from pathlib import Path
from datetime import datetime

if getattr(sys, "frozen", False):
    # Keep user data outside the temporary PyInstaller extraction directory.
    data_root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    DB_PATH = data_root / "PC Monitor X" / "monitor_history.db"
else:
    DB_PATH = Path(__file__).resolve().parent / "monitor_history.db"


def initialize():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recorded_at TEXT NOT NULL,
                cpu REAL NOT NULL,
                ram REAL NOT NULL,
                disk REAL NOT NULL
            )
        """)
        connection.commit()


def save_metrics(cpu, ram, disk):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            "INSERT INTO metrics (recorded_at, cpu, ram, disk) VALUES (?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), float(cpu), float(ram), float(disk))
        )
        connection.commit()


def get_recent_metrics(limit=120):
    with sqlite3.connect(DB_PATH) as connection:
        rows = connection.execute(
            "SELECT recorded_at, cpu, ram, disk FROM metrics ORDER BY id DESC LIMIT ?",
            (int(limit),)
        ).fetchall()
    return list(reversed(rows))
