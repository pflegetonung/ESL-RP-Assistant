# History logging (Model layer)
"""Append clipboard input to daily log files in history/."""
import os
import time

HISTORY_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "history")


def _get_history_file_path():
    """Path to today's log file: history/MMDDYYYY.txt"""
    return os.path.join(HISTORY_DIR, time.strftime("%m%d%Y") + ".txt")


def append_to_history(text, save_enabled):
    """Append clipboard text to today's history file if save_enabled. Creates history dir and file as needed."""
    if not save_enabled or not (text and text.strip()):
        return
    path = _get_history_file_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write("[%s]\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
            f.write(text.strip())
            f.write("\n---\n")
    except Exception:
        pass
