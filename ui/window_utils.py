# Window helpers: reader state, click-through, GTA5 overlay toggle (Windows)
"""State and platform helpers for overlay window."""
import sys
import os
import ctypes

if sys.platform == "win32":
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    GWL_EXSTYLE = -20
    GWL_STYLE = -16
    WS_EX_TRANSPARENT = 0x00000020
    WS_BORDER = 0x00800000
    WS_DLGFRAME = 0x00400000
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
else:
    user32 = kernel32 = None
    GWL_EXSTYLE = GWL_STYLE = WS_EX_TRANSPARENT = WS_BORDER = WS_DLGFRAME = PROCESS_QUERY_LIMITED_INFORMATION = None

# GTA5 (RageMP): accept process whose exe name is GTA5 / GTA5 Enhanced or RageMP client (e.g. ragemp_v.exe)
def _is_gta5_process_name(name):
    if not name or not isinstance(name, str):
        return False
    n = name.lower()
    if not n.endswith(".exe"):
        return False
    return "gta5" in n or "ragemp" in n


def get_foreground_process_name():
    """Public for debug: returns foreground window process exe name, or None."""
    return _get_foreground_process_name()


def _get_process_name_by_pid(pid):
    """Return exe basename for process ID, or None."""
    if sys.platform != "win32" or not pid:
        return None
    try:
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return None
        buf = ctypes.create_unicode_buffer(512)
        size = ctypes.c_dword(512)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            kernel32.CloseHandle(handle)
            return None
        kernel32.CloseHandle(handle)
        return os.path.basename(buf.value)
    except Exception:
        return None


def _get_foreground_process_name():
    if sys.platform != "win32":
        return None
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return _get_process_name_by_pid(pid.value)
    except Exception:
        return None


def _has_visible_gta5_window():
    """True if any top-level window belonging to GTA5/RageMP is visible and not minimized. Works with borderless fullscreen (does not rely on GetForegroundWindow)."""
    if sys.platform != "win32" or not user32 or not kernel32:
        return False
    found = []

    def enum_cb(hwnd, _lParam):
        if not hwnd:
            return True
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return True
        if not user32.IsWindowVisible(hwnd):
            return True
        if user32.IsIconic(hwnd):
            return True
        name = _get_process_name_by_pid(pid.value)
        if _is_gta5_process_name(name):
            found.append(True)
            return False
        return True

    try:
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
        return bool(found)
    except Exception:
        return False


def is_overlay_target_foreground(restrict=True):
    """True if overlay should show. When restrict=False always True; else True if a visible GTA5 (RageMP) window exists."""
    if not restrict:
        return True
    return _has_visible_gta5_window()


def is_overlay_target_foreground_for_clipboard(restrict=True):
    """True if clipboard pipeline should run. When restrict=False always True; else True if a visible GTA5 (RageMP) window exists."""
    if not restrict:
        return True
    return _has_visible_gta5_window()


def check_gta5_and_toggle_overlay(root):
    if sys.platform != "win32":
        return
    prev_id = getattr(root, "_gta5_check_after_id", None)
    if prev_id is not None:
        try:
            root.after_cancel(prev_id)
        except Exception:
            pass
        root._gta5_check_after_id = None
    overlay = getattr(root, "_reader_overlay", None)
    if overlay is None or not overlay.winfo_exists():
        return
    restrict = getattr(root, "restrict_to_gta5_var", None)
    restrict = restrict.get() if restrict is not None else True
    try:
        import tkinter as tk
        if is_overlay_target_foreground(restrict=restrict):
            overlay.deiconify()
        else:
            overlay.withdraw()
    except tk.TclError:
        pass
    root._gta5_check_after_id = root.after(450, check_gta5_and_toggle_overlay, root)


def get_reader_state(root):
    if not hasattr(root, "_reader_overlay"):
        root._reader_overlay = None
    if not hasattr(root, "_reader_locked"):
        root._reader_locked = False
    return root._reader_overlay, root._reader_locked


def set_reader_state(root, overlay=None, locked=None):
    if overlay is not None:
        root._reader_overlay = overlay
    if locked is not None:
        root._reader_locked = locked


def set_click_through(win, through):
    if sys.platform != "win32":
        return
    try:
        hwnd = user32.GetParent(win.winfo_id())
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if through:
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_TRANSPARENT)
        else:
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style & ~WS_EX_TRANSPARENT)
    except Exception:
        pass


def remove_overlay_border(win):
    if sys.platform != "win32" or user32 is None:
        return
    try:
        win.update_idletasks()
        hwnd = user32.GetParent(win.winfo_id())
        style = user32.GetWindowLongW(hwnd, GWL_STYLE)
        user32.SetWindowLongW(hwnd, GWL_STYLE, style & ~(WS_BORDER | WS_DLGFRAME))
    except Exception:
        pass
