# Overlay window: floating text block with drag/resize and lock
"""Create and manage the floating overlay window for corrected text."""
import sys
import tkinter as tk

from ui.window_utils import set_click_through, remove_overlay_border
from grammar.constants import GRAMMAR_UNAVAILABLE, T5_CORRECTED
from grammar.diff import build_grammar_annotated


def create_text_overlay(parent, start_x=200, start_y=200, width=380, height=140):
    win = tk.Toplevel(parent)
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    win.configure(bg="#1a1a1a", highlightthickness=0)
    win.geometry(f"{width}x{height}+{start_x}+{start_y}")
    win.withdraw()
    win.after(50, lambda: remove_overlay_border(win))

    resize_zone = 24
    state = {"drag_start": None, "resize_start": None, "wx": start_x, "wy": start_y, "ww": width, "wh": height, "locked": False}
    win._reader_state = state

    def in_resize_zone(x, y):
        w, h = win.winfo_width(), win.winfo_height()
        return (w - resize_zone <= x <= w and h - resize_zone <= y <= h)

    def on_press(e):
        if state.get("locked"):
            return
        x, y = e.x, e.y
        if in_resize_zone(x, y):
            state["resize_start"] = (e.x_root, e.y_root, state["ww"], state["wh"])
        else:
            state["drag_start"] = (e.x_root - state["wx"], e.y_root - state["wy"])

    def on_move(e):
        if state.get("locked"):
            return
        if state["drag_start"] is not None:
            nx = e.x_root - state["drag_start"][0]
            ny = e.y_root - state["drag_start"][1]
            state["wx"], state["wy"] = nx, ny
            win.geometry(f"+{nx}+{ny}")
        elif state["resize_start"] is not None:
            _, _, w0, h0 = state["resize_start"]
            dw = e.x_root - (state["wx"] + w0)
            dh = e.y_root - (state["wy"] + h0)
            nw = max(120, w0 + dw)
            nh = max(60, h0 + dh)
            state["ww"], state["wh"] = nw, nh
            win.geometry(f"{nw}x{nh}+{state['wx']}+{state['wy']}")

    def on_release(e):
        state["drag_start"] = None
        state["resize_start"] = None

    def on_motion_cursor(e):
        if state.get("locked"):
            win.config(cursor="")
            return
        win.config(cursor="sizing" if in_resize_zone(e.x, e.y) else "fleur")

    def bind_events():
        win.bind("<ButtonPress-1>", on_press)
        win.bind("<B1-Motion>", on_move)
        win.bind("<ButtonRelease-1>", on_release)
        win.bind("<Motion>", on_motion_cursor)

    def unbind_events():
        win.unbind("<ButtonPress-1>")
        win.unbind("<B1-Motion>")
        win.unbind("<ButtonRelease-1>")
        win.unbind("<Motion>")
        win.config(cursor="")

    def lock():
        state["locked"] = True
        state["drag_start"] = None
        state["resize_start"] = None
        unbind_events()
        set_click_through(win, True)

    def unlock():
        state["locked"] = False
        bind_events()
        set_click_through(win, False)

    bind_events()
    if sys.platform == "win32":
        set_click_through(win, False)

    TEXT_FONT = ("Segoe UI", 13, "bold")
    text_widget = tk.Text(
        win,
        wrap=tk.WORD,
        font=TEXT_FONT,
        bg="#1a1a1a",
        fg="white",
        insertwidth=0,
        highlightthickness=0,
        padx=8,
        pady=8,
        state=tk.NORMAL,
    )
    text_widget.pack(fill=tk.BOTH, expand=True)
    status_frame = tk.Frame(win, bg="#1a1a1a", height=18)
    status_frame.pack(side=tk.BOTTOM, fill=tk.X)
    status_frame.pack_propagate(False)
    backend_status_label = tk.Label(
        status_frame,
        text="",
        font=("Segoe UI", 9),
        fg="#666666",
        bg="#1a1a1a",
    )
    backend_status_label.pack(side=tk.RIGHT, padx=6, pady=2)
    win._backend_status_label = backend_status_label
    OVERLAY_HIDE_AFTER_MS = 15000

    def _schedule_auto_hide():
        prev = getattr(win, "_hide_after_id", None)
        if prev is not None:
            try:
                win.after_cancel(prev)
            except tk.TclError:
                pass
        def _do_hide():
            try:
                if win.winfo_exists():
                    win.withdraw()
            except tk.TclError:
                pass
            win._hide_after_id = None
        win._hide_after_id = win.after(OVERLAY_HIDE_AFTER_MS, _do_hide)

    text_widget.tag_config("normal", foreground="white")
    text_widget.tag_config("error", foreground="#e74c3c", background="#3d1a1a")
    text_widget.tag_config("suggestion", foreground="#2ecc71", background="#1a2e1a")
    text_widget.tag_config("suggestion_punct", foreground="#2ecc71", background="#1a2e1a")

    def set_text_content(s, matches=None, meta=None):
        if s:
            win.deiconify()
            _schedule_auto_hide()
        text_widget.config(state=tk.NORMAL)
        text_widget.delete("1.0", tk.END)
        status_lbl = getattr(win, "_backend_status_label", None)
        if status_lbl:
            if meta is not None:
                model_name = meta.get("model", "")
                fast = meta.get("fast", False)
                mode_str = "Fast" if fast else "Normal"
                status_lbl.config(text="%s  •  %s" % (model_name, mode_str))
            else:
                status_lbl.config(text="")
        if not s:
            text_widget.config(state=tk.DISABLED)
            return
        text_widget.config(fg="#a855f7" if (meta and meta.get("is_me")) else "white")
        if matches is GRAMMAR_UNAVAILABLE:
            hint = "[CoEdIT unavailable — install dependencies or see console]"
            text_widget.insert(tk.END, s + "\n\n" + hint)
        elif matches is T5_CORRECTED:
            text_widget.insert(tk.END, s)
        elif isinstance(matches, tuple) and len(matches) == 2 and matches[0] == "tags":
            _, tag_ranges = matches
            text_widget.insert(tk.END, s)
            for start, end, tag in tag_ranges:
                if start < end and end <= len(s):
                    text_widget.tag_add(tag, "1.0+%dc" % start, "1.0+%dc" % end)
            text_widget.see(tk.END)
        elif matches is not None and len(matches) > 0:
            try:
                display_str, tag_ranges = build_grammar_annotated(s, matches)
                text_widget.insert(tk.END, display_str)
                for start, end, tag in tag_ranges:
                    if start < end and end <= len(display_str):
                        text_widget.tag_add(tag, "1.0+%dc" % start, "1.0+%dc" % end)
                text_widget.see(tk.END)
            except Exception:
                import traceback
                traceback.print_exc()
                text_widget.insert(tk.END, s)
        else:
            text_widget.insert(tk.END, s)
        text_widget.config(state=tk.DISABLED)
        try:
            win.update_idletasks()
        except tk.TclError:
            pass

    win._text_widget = text_widget
    win._set_text = set_text_content
    win._text_overlay = win
    win._reader_lock = lock
    win._reader_unlock = unlock
    win._reader_is_locked = lambda: state.get("locked", False)

    win._streaming_pending = [None]
    win._streaming_status = [""]
    win._streaming_is_me = [False]

    def _streaming_poll():
        try:
            if not win.winfo_exists():
                return
            p = win._streaming_pending[0]
            if p is not None:
                win._streaming_pending[0] = None
                status = win._streaming_status[0] or "Generating…"
                is_me = win._streaming_is_me[0]
                set_text_content(p, T5_CORRECTED, meta={"model": status, "fast": False, "is_me": is_me})
        except (tk.TclError, Exception):
            pass
        if win.winfo_exists():
            win.after(50, _streaming_poll)

    win.after(50, _streaming_poll)

    return win
