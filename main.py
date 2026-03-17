# Grammar Overlay — entry point (MVP-style: config + view + presenter)
"""Application entry point: load config, build main window (view), run validation and mainloop."""
import tkinter as tk

from config import load_config
from ui.main_window import build_main_window


def main():
    cfg = load_config()
    root = tk.Tk()
    build_main_window(root, cfg)
    root.mainloop()


if __name__ == "__main__":
    main()
