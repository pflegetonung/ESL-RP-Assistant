# Global Ctrl+T hotkey and insert language prefix (Windows)
"""Register Ctrl+T globally; after 100ms insert selected language text (clipboard + Ctrl+V)."""
import sys
import queue

if sys.platform != "win32":
    def setup_ctrl_t_hotkey(root):
        pass
    def stop_ctrl_t_hotkey():
        pass
    def insert_language_now(root):
        pass
else:
    import ctypes

    _hotkey_queue = queue.Queue()
    _root_ref = []  # [root] so callback can get current root
    _poll_id = None
    _keyboard_hook = None

    user32 = ctypes.windll.user32

    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class INPUT_UNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [
            ("type", ctypes.c_ulong),
            ("union", INPUT_UNION),
        ]

    def _get_clipboard():
        try:
            import pyperclip
            return pyperclip.paste()
        except Exception:
            pass
        root = _root_ref[0] if _root_ref else None
        if root and root.winfo_exists():
            try:
                return root.clipboard_get()
            except Exception:
                pass
        return None

    def _set_clipboard(text):
        try:
            import pyperclip
            pyperclip.copy(text)
            return
        except Exception:
            pass
        root = _root_ref[0] if _root_ref else None
        if root and root.winfo_exists():
            try:
                root.clipboard_clear()
                root.clipboard_append(text)
                root.update()
            except Exception:
                pass

    def _insert_text_via_clipboard(text, root):
        if not text:
            return
        try:
            saved = _get_clipboard()
            _set_clipboard(text)
            if root and root.winfo_exists():
                root.after(80, lambda: _send_ctrl_v_and_restore(root, saved))
            else:
                _send_ctrl_v_and_restore(None, None)
        except Exception:
            pass

    def _send_ctrl_v_and_restore(root, saved):
        try:
            VK_CONTROL = 0x11
            VK_V = 0x56
            extra = ctypes.pointer(ctypes.c_ulong(0))
            for key, up in [(VK_CONTROL, False), (VK_V, False), (VK_V, True), (VK_CONTROL, True)]:
                inp = INPUT()
                inp.type = INPUT_KEYBOARD
                inp.union.ki = KEYBDINPUT(key, 0, KEYEVENTF_KEYUP if up else 0, 0, extra)
                user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
            if root and root.winfo_exists() and saved is not None:
                root.after(30, lambda s=saved: _restore_clipboard(None, s))
        except Exception:
            pass

    def _restore_clipboard(root, saved):
        try:
            if saved is not None:
                _set_clipboard(saved)
        except Exception:
            pass

    def _on_hotkey():
        try:
            _hotkey_queue.put_nowait(1)
        except Exception:
            pass

    def _poll_and_schedule():
        root = _root_ref[0] if _root_ref else None
        if not root or not root.winfo_exists():
            _schedule_poll()
            return
        try:
            _hotkey_queue.get_nowait()
            text = (getattr(root, "rp_language_var", None) and root.rp_language_var.get()) or "(Russian): "
            if not text.endswith(" "):
                text = text.rstrip() + " "
            root.after(100, lambda t=text, r=root: _insert_text_via_clipboard(t, r))
        except queue.Empty:
            pass
        except Exception:
            pass
        _schedule_poll()

    def _schedule_poll():
        global _poll_id
        root = _root_ref[0] if _root_ref else None
        if root and root.winfo_exists():
            _poll_id = root.after(50, _poll_and_schedule)

    def setup_ctrl_t_hotkey(root):
        global _keyboard_hook, _poll_id
        _root_ref.clear()
        _root_ref.append(root)
        try:
            import keyboard
            # keyboard callback runs in its thread; we only push to queue
            keyboard.add_hotkey("ctrl+t", _on_hotkey, suppress=False)
            keyboard.add_hotkey("ctrl+shift+t", _on_hotkey, suppress=False)
            _keyboard_hook = True
        except Exception:
            _keyboard_hook = False
        _poll_id = root.after(50, _poll_and_schedule)

    def stop_ctrl_t_hotkey():
        global _keyboard_hook, _poll_id
        try:
            if _keyboard_hook:
                import keyboard
                keyboard.unhook_all_hotkeys()
        except Exception:
            pass
        _keyboard_hook = None
        _poll_id = None
        _root_ref.clear()

    def insert_language_now(root):
        """Call from UI (e.g. button): insert current language prefix into focused window after 100ms."""
        text = (getattr(root, "rp_language_var", None) and root.rp_language_var.get()) or "(Russian): "
        if not text.endswith(" "):
            text = text.rstrip() + " "
        root.after(100, lambda t=text, r=root: _insert_text_via_clipboard(t, r))
