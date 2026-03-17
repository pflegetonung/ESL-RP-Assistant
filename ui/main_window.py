# Main window UI: frame, lock button, history row, validation, experimental settings
"""Build the main Grammar Overlay window and all its widgets/callbacks."""
import tkinter as tk
from tkinter import ttk, messagebox
import threading
import os
import sys

from config import load_config, save_config
from history import HISTORY_DIR
from grammar import (
    COEDIT_MODEL_IDS,
    COEDIT_VARIANTS,
    DOWNLOAD_MODEL_IDS,
    MT5_MODEL_ID,
    T5_BASE_GRAMMAR_MODEL_ID,
    is_model_downloaded,
    start_model_download,
    get_required_download_variants,
    get_download_state,
    run_benchmark,
)
from ui.overlay import create_text_overlay
from ui.window_utils import get_reader_state, set_reader_state, get_foreground_process_name
from app.clipboard_controller import clipboard_poll_and_show
from ui.hotkey_insert import setup_ctrl_t_hotkey, insert_language_now


def toggle_text_overlay(root, label_status):
    """Toggle block lock: when locked, clicks pass through; when unlocked, block can be moved/resized."""
    if getattr(root, "_reader_creating", False):
        return
    overlay, locked = get_reader_state(root)
    if overlay is None or not (hasattr(overlay, "winfo_exists") and overlay.winfo_exists()):
        root._reader_creating = True
        try:
            overlay = create_text_overlay(root, start_x=250, start_y=200, width=380, height=140)
            overlay._reader_lock()
            set_reader_state(root, overlay=overlay, locked=True)
            label_status.config(text="Block locked — clicks pass through.")
            clipboard_poll_and_show(root)
        finally:
            root._reader_creating = False
        return
    if locked:
        overlay._reader_unlock()
        set_reader_state(root, locked=False)
        label_status.config(text="Block unlocked — you can move and resize it.")
    else:
        overlay._reader_lock()
        set_reader_state(root, locked=True)
        label_status.config(text="Block locked — clicks pass through.")


def build_main_window(root, cfg):
    """Build all main window UI: frame, Lock/Unlock, label_status, history row, validation, experimental."""
    root.title("Grammar Overlay")
    root.geometry("%dx%d+%d+%d" % (cfg["main_w"], cfg["main_h"], cfg["main_x"], cfg["main_y"]))
    root.resizable(True, True)

    frame = ttk.Frame(root, padding=12)
    frame.pack(fill=tk.BOTH, expand=True)

    block_locked = cfg["block_locked"]
    label_status = ttk.Label(
        frame,
        text="Block locked — clicks pass through." if block_locked else "Block unlocked — you can move and resize it.",
        foreground="gray",
    )
    label_status.pack(pady=(0, 4))
    _debug_foreground_label = None
    if os.environ.get("GRAMMAR_OVERLAY_DEBUG_FOREGROUND") == "1":
        _debug_foreground_label = ttk.Label(frame, text="Foreground: —", font=("Segoe UI", 8), foreground="gray")
        _debug_foreground_label.pack(pady=(0, 2))

        def _update_debug_foreground():
            if _debug_foreground_label and _debug_foreground_label.winfo_exists():
                name = get_foreground_process_name()
                _debug_foreground_label.config(text="Foreground: %s" % (name or "(none)"))
            root.after(1000, _update_debug_foreground)
        root.after(500, _update_debug_foreground)
    btn_lock = ttk.Button(
        frame,
        text="Lock / Unlock block",
        command=lambda: toggle_text_overlay(root, label_status),
    )
    btn_lock.pack(pady=(0, 8))
    root._lock_btn = btn_lock

    root.restrict_to_gta5_var = tk.BooleanVar(value=cfg.get("restrict_to_gta5_window", True))
    ttk.Checkbutton(
        frame,
        text="Only when GTA5 / RageMP window is visible",
        variable=root.restrict_to_gta5_var,
    ).pack(anchor=tk.W, pady=(0, 2))

    RP_LANGUAGE_OPTIONS = ("(Russian): ",)
    row_lang = ttk.Frame(frame)
    row_lang.pack(fill=tk.X, pady=(0, 4))
    ttk.Label(row_lang, text="Language (Ctrl+T or Ctrl+Shift+T):").pack(side=tk.LEFT, padx=(0, 6))
    root.rp_language_var = tk.StringVar(value=cfg.get("rp_language", "(Russian): "))
    lang_combo = ttk.Combobox(row_lang, values=RP_LANGUAGE_OPTIONS, state="readonly", width=18)
    lang_combo.pack(side=tk.LEFT)
    current_lang = root.rp_language_var.get()
    lang_combo.set(current_lang if current_lang in RP_LANGUAGE_OPTIONS else RP_LANGUAGE_OPTIONS[0])
    root.rp_language_var.set(lang_combo.get())

    def _on_lang_select(event):
        root.rp_language_var.set(lang_combo.get())
    lang_combo.bind("<<ComboboxSelected>>", _on_lang_select)
    ttk.Button(row_lang, text="Insert now", width=10, command=lambda: insert_language_now(root)).pack(side=tk.LEFT, padx=(8, 0))

    row_history = ttk.Frame(frame)
    row_history.pack(fill=tk.X, pady=(0, 4))
    root.save_history_var = tk.BooleanVar(value=cfg.get("save_history", False))
    ttk.Checkbutton(row_history, text="Save history", variable=root.save_history_var).pack(side=tk.LEFT)

    def open_history_folder():
        try:
            os.makedirs(HISTORY_DIR, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(HISTORY_DIR)
            else:
                import subprocess
                subprocess.run(
                    ["xdg-open", HISTORY_DIR] if sys.platform != "darwin" else ["open", HISTORY_DIR],
                    check=False,
                )
        except Exception:
            pass

    ttk.Button(row_history, text="Open folder", command=open_history_folder).pack(side=tk.LEFT, padx=(12, 0))

    validation_frame = ttk.Frame(frame)
    validation_label = ttk.Label(validation_frame, text="", font=("Segoe UI", 9), foreground="gray")
    validation_label.pack(anchor=tk.W)
    validation_progress = ttk.Progressbar(validation_frame, length=280, mode="indeterminate")
    validation_progress.pack(fill=tk.X, pady=(2, 4))
    root._validation_frame = validation_frame
    root._validation_label = validation_label
    root._validation_progress = validation_progress

    root._exp_visible = False
    exp_btn = ttk.Button(frame, text="Experimental settings \u25B6", width=24)
    exp_btn.pack(pady=(4, 2))
    exp_frame = ttk.Frame(frame)
    root._exp_frame = exp_frame
    root._exp_btn = exp_btn

    def toggle_exp():
        root._exp_visible = not root._exp_visible
        if root._exp_visible:
            exp_frame.pack(fill=tk.X, pady=(0, 8))
            exp_btn.config(text="Experimental settings \u25BC")
        else:
            exp_frame.pack_forget()
            exp_btn.config(text="Experimental settings \u25B6")

    exp_btn.config(command=toggle_exp)

    root.grammar_backend = tk.StringVar(value=cfg["backend"])
    coedit_frame = ttk.LabelFrame(exp_frame, text="CoEdIT", padding=6)
    coedit_frame.pack(fill=tk.X, pady=(0, 6))

    MODEL_LABELS = [
        ("large", "CoEdIT-large (770M, 3Gb)", "CoEdIT-large"),
        ("xl", "CoEdIT-xl (3B, 11Gb)", "CoEdIT-xl"),
        ("xxl", "CoEdIT-xxl (11B, 45Gb)", "CoEdIT-xxl"),
    ]
    root._backend_radios = {}
    root._backend_download_btns = {}

    def refresh_backend_ui():
        for variant, _label, value in MODEL_LABELS:
            model_id = COEDIT_MODEL_IDS[variant]
            downloaded = is_model_downloaded(model_id)
            root._backend_radios[variant].config(state=tk.NORMAL if downloaded else tk.DISABLED)
            if downloaded:
                root._backend_download_btns[variant].config(state=tk.DISABLED, text="Downloaded")
            else:
                root._backend_download_btns[variant].config(state=tk.NORMAL, text="Download")
        mt5_downloaded = is_model_downloaded(MT5_MODEL_ID)
        root._backend_radios["mt5"].config(state=tk.NORMAL if mt5_downloaded else tk.DISABLED)
        if mt5_downloaded:
            root._backend_download_btns["mt5"].config(state=tk.DISABLED, text="Downloaded")
        else:
            root._backend_download_btns["mt5"].config(state=tk.NORMAL, text="Download")
        t5base_downloaded = is_model_downloaded(T5_BASE_GRAMMAR_MODEL_ID)
        root._backend_radios["t5base"].config(state=tk.NORMAL if t5base_downloaded else tk.DISABLED)
        if t5base_downloaded:
            root._backend_download_btns["t5base"].config(state=tk.DISABLED, text="Downloaded")
        else:
            root._backend_download_btns["t5base"].config(state=tk.NORMAL, text="Download")
        current = root.grammar_backend.get()
        cur_variant = current.replace("CoEdIT-", "") if current.startswith("CoEdIT-") else "large"
        if cur_variant in COEDIT_VARIANTS and not is_model_downloaded(COEDIT_MODEL_IDS[cur_variant]):
            for v, _, val in MODEL_LABELS:
                if is_model_downloaded(COEDIT_MODEL_IDS[v]):
                    root.grammar_backend.set(val)
                    break
            else:
                if is_model_downloaded(MT5_MODEL_ID):
                    root.grammar_backend.set("mT5-grammar")
                elif t5base_downloaded:
                    root.grammar_backend.set("t5-base-grammar")
        elif current == "mT5-grammar" and not mt5_downloaded:
            for v, _, val in MODEL_LABELS:
                if is_model_downloaded(COEDIT_MODEL_IDS[v]):
                    root.grammar_backend.set(val)
                    break
            else:
                if t5base_downloaded:
                    root.grammar_backend.set("t5-base-grammar")
        elif current == "t5-base-grammar" and not t5base_downloaded:
            for v, _, val in MODEL_LABELS:
                if is_model_downloaded(COEDIT_MODEL_IDS[v]):
                    root.grammar_backend.set(val)
                    break
            else:
                if is_model_downloaded(MT5_MODEL_ID):
                    root.grammar_backend.set("mT5-grammar")

    def try_validation_and_create_overlay():
        """If required models are downloaded, create overlay and enable app; else start next download."""
        if getattr(root, "_validation_passed", False):
            return
        backend = (root.grammar_backend.get() or "CoEdIT-large").strip()
        pipeline_second = (root.pipeline_second_var.get() or "").strip()
        pipeline_third = (getattr(root, "pipeline_third_var", None) and root.pipeline_third_var.get() or "").strip()
        if pipeline_second == backend:
            pipeline_second = ""
        required = get_required_download_variants(backend, pipeline_second, pipeline_third)
        missing = [v for v in required if not is_model_downloaded(DOWNLOAD_MODEL_IDS[v])]
        download_state = get_download_state()
        if missing:
            root._validation_label.config(
                text="Downloading required: %s..." % DOWNLOAD_MODEL_IDS.get(missing[0], missing[0])
            )
            if not download_state.get("thread") or not download_state["thread"].is_alive():
                start_model_download(missing[0])
                root._validation_progress.start(8)
            root.after(300, poll_validation_download)
            return
        root._validation_passed = True
        root._validation_progress.stop()
        root._validation_frame.pack_forget()
        root._lock_btn.config(state=tk.NORMAL)
        cfg = getattr(root, "_cfg", {})
        block_locked = cfg.get("block_locked", True)
        root._reader_creating = True
        try:
            overlay = create_text_overlay(
                root,
                start_x=cfg.get("overlay_x", 250),
                start_y=cfg.get("overlay_y", 200),
                width=cfg.get("overlay_w", 380),
                height=cfg.get("overlay_h", 140),
            )
            if block_locked:
                overlay._reader_lock()
                set_reader_state(root, overlay=overlay, locked=True)
                label_status.config(text="Block locked — clicks pass through.")
            else:
                set_reader_state(root, overlay=overlay, locked=False)
                label_status.config(text="Block unlocked — you can move and resize it.")
            clipboard_poll_and_show(root)
        finally:
            root._reader_creating = False

    def poll_validation_download():
        """When validation download completes, re-check and maybe create overlay or start next download."""
        if getattr(root, "_validation_passed", False):
            return
        download_state = get_download_state()
        if download_state.get("thread") is None:
            try_validation_and_create_overlay()
            return
        if not download_state["thread"].is_alive():
            download_state["variant"] = None
            download_state["thread"] = None
            if download_state.get("error"):
                root._validation_label.config(text="Error: %s" % (download_state["error"][:50]))
            refresh_backend_ui()
            try_validation_and_create_overlay()
            return
        progress_msg = download_state.get("progress") or "Downloading..."
        root._validation_label.config(text=progress_msg)
        root.after(300, poll_validation_download)

    def poll_download_progress():
        download_state = get_download_state()
        variant = download_state.get("variant")
        if variant is None or download_state.get("thread") is None:
            return
        if not download_state["thread"].is_alive():
            progress_bar.stop()
            download_state["variant"] = None
            download_state["thread"] = None
            progress_frame.pack_forget()
            refresh_backend_ui()
            if download_state.get("error"):
                progress_label.config(text="Error: %s" % (download_state["error"][:60]))
                root.after(3000, lambda: progress_label.config(text=""))
            if not getattr(root, "_validation_passed", True):
                try_validation_and_create_overlay()
            return
        progress_msg = download_state.get("progress") or "Downloading..."
        progress_label.config(text=progress_msg)
        root.after(300, poll_download_progress)

    def on_download_click(variant):
        if not start_model_download(variant):
            return
        progress_label.config(text="Downloading...")
        progress_frame.pack(fill=tk.X, pady=(4, 0))
        progress_bar.start(8)
        for v in root._backend_download_btns:
            root._backend_download_btns[v].config(state=tk.DISABLED)
        root.after(300, poll_download_progress)

    for variant, label_text, value in MODEL_LABELS:
        row = ttk.Frame(coedit_frame)
        row.pack(fill=tk.X)
        rb = ttk.Radiobutton(row, text=label_text, variable=root.grammar_backend, value=value)
        rb.pack(side=tk.LEFT)
        root._backend_radios[variant] = rb
        btn = ttk.Button(row, text="Download", width=10, command=lambda v=variant: on_download_click(v))
        btn.pack(side=tk.RIGHT)
        root._backend_download_btns[variant] = btn

    mt5_frame = ttk.LabelFrame(exp_frame, text="FLAN-T5-large grammar synthesis", padding=6)
    mt5_frame.pack(fill=tk.X, pady=(0, 8))
    row_mt5 = ttk.Frame(mt5_frame)
    row_mt5.pack(fill=tk.X)
    rb_mt5 = ttk.Radiobutton(
        row_mt5,
        text="FLAN-T5-large grammar (~0.8B, EN)",
        variable=root.grammar_backend,
        value="mT5-grammar",
    )
    rb_mt5.pack(side=tk.LEFT)
    root._backend_radios["mt5"] = rb_mt5
    btn_mt5 = ttk.Button(row_mt5, text="Download", width=10, command=lambda: on_download_click("mt5"))
    btn_mt5.pack(side=tk.RIGHT)
    root._backend_download_btns["mt5"] = btn_mt5

    t5base_frame = ttk.LabelFrame(exp_frame, text="T5 Base Grammar Correction", padding=6)
    t5base_frame.pack(fill=tk.X, pady=(0, 8))
    row_t5base = ttk.Frame(t5base_frame)
    row_t5base.pack(fill=tk.X)
    rb_t5base = ttk.Radiobutton(
        row_t5base,
        text="T5-base (250M, ~1 Gb, EN)",
        variable=root.grammar_backend,
        value="t5-base-grammar",
    )
    rb_t5base.pack(side=tk.LEFT)
    root._backend_radios["t5base"] = rb_t5base
    btn_t5base = ttk.Button(row_t5base, text="Download", width=10, command=lambda: on_download_click("t5base"))
    btn_t5base.pack(side=tk.RIGHT)
    root._backend_download_btns["t5base"] = btn_t5base

    progress_frame = ttk.Frame(exp_frame)
    progress_bar = ttk.Progressbar(progress_frame, length=200, mode="indeterminate")
    progress_bar.pack(fill=tk.X, pady=(2, 0))
    progress_label = ttk.Label(progress_frame, text="", font=("Segoe UI", 9), foreground="gray")
    progress_label.pack(anchor=tk.W)
    refresh_backend_ui()

    root.fast_mode = tk.BooleanVar(value=cfg["fast_mode"])
    ttk.Checkbutton(
        exp_frame,
        text="Fast mode — faster, lower quality (shorter output)",
        variable=root.fast_mode,
    ).pack(anchor=tk.W, pady=(0, 2))
    root.max_speed_var = tk.BooleanVar(value=cfg.get("max_speed", False))
    ttk.Checkbutton(
        exp_frame,
        text="Max speed — no quality loss, full GPU power (fp16 + compile)",
        variable=root.max_speed_var,
    ).pack(anchor=tk.W, pady=(0, 2))
    row_quant = ttk.Frame(exp_frame)
    row_quant.pack(fill=tk.X, pady=(0, 6))
    ttk.Label(row_quant, text="Quantization:").pack(side=tk.LEFT, padx=(0, 6))
    root.quantization_var = tk.StringVar(value=cfg.get("quantization", "none"))
    quant_combo = ttk.Combobox(row_quant, values=("none", "8bit", "4bit"), state="readonly", width=10)
    quant_combo.pack(side=tk.LEFT)
    quant_combo.set(root.quantization_var.get())

    def _on_quant_select(event):
        root.quantization_var.set(quant_combo.get())

    quant_combo.bind("<<ComboboxSelected>>", _on_quant_select)
    ttk.Label(row_quant, text="(8/4-bit: less VRAM, CUDA only)", font=("Segoe UI", 8), foreground="gray").pack(side=tk.LEFT, padx=(8, 0))

    ttk.Separator(exp_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(6, 6))
    ttk.Label(exp_frame, text="Pipeline (first → second → third):", font=("Segoe UI", 9, "bold")).pack(anchor=tk.W)
    _pipeline_display = ("—", "CoEdIT-large", "CoEdIT-xl", "CoEdIT-xxl", "FLAN-T5 grammar", "t5-base-grammar")
    _pipeline_display_to_backend = {"—": "", "CoEdIT-large": "CoEdIT-large", "CoEdIT-xl": "CoEdIT-xl", "CoEdIT-xxl": "CoEdIT-xxl", "FLAN-T5 grammar": "mT5-grammar", "t5-base-grammar": "t5-base-grammar"}
    _pipeline_backend_to_display = {"": "—", "CoEdIT-large": "CoEdIT-large", "CoEdIT-xl": "CoEdIT-xl", "CoEdIT-xxl": "CoEdIT-xxl", "mT5-grammar": "FLAN-T5 grammar", "t5-base-grammar": "t5-base-grammar"}
    row_pipeline2 = ttk.Frame(exp_frame)
    row_pipeline2.pack(fill=tk.X, pady=(0, 2))
    ttk.Label(row_pipeline2, text="Second:").pack(side=tk.LEFT, padx=(0, 6))
    root.pipeline_second_var = tk.StringVar(value=cfg.get("pipeline_second_backend", ""))
    pipeline_combo = ttk.Combobox(row_pipeline2, values=_pipeline_display, state="readonly", width=24)
    pipeline_combo.pack(side=tk.LEFT)
    pipeline_combo.set(_pipeline_backend_to_display.get(root.pipeline_second_var.get(), root.pipeline_second_var.get() or "—"))

    def _on_pipeline_second_select(event):
        sel = pipeline_combo.get()
        root.pipeline_second_var.set(_pipeline_display_to_backend.get(sel, sel))

    pipeline_combo.bind("<<ComboboxSelected>>", _on_pipeline_second_select)
    row_pipeline3 = ttk.Frame(exp_frame)
    row_pipeline3.pack(fill=tk.X, pady=(0, 4))
    ttk.Label(row_pipeline3, text="Third:").pack(side=tk.LEFT, padx=(0, 6))
    root.pipeline_third_var = tk.StringVar(value=cfg.get("pipeline_third_backend", ""))
    pipeline_third_combo = ttk.Combobox(row_pipeline3, values=_pipeline_display, state="readonly", width=24)
    pipeline_third_combo.pack(side=tk.LEFT)
    pipeline_third_combo.set(_pipeline_backend_to_display.get(root.pipeline_third_var.get(), root.pipeline_third_var.get() or "—"))

    def _on_pipeline_third_select(event):
        sel = pipeline_third_combo.get()
        root.pipeline_third_var.set(_pipeline_display_to_backend.get(sel, sel))

    pipeline_third_combo.bind("<<ComboboxSelected>>", _on_pipeline_third_select)
    ttk.Label(
        exp_frame,
        text="(optional: text → model 1 → model 2 → model 3 → diff vs input)",
        font=("Segoe UI", 8),
        foreground="gray",
    ).pack(anchor=tk.W, pady=(0, 6))

    def run_benchmark_click():
        backend = (root.grammar_backend.get() or "CoEdIT-large").strip()
        pipeline_second = (root.pipeline_second_var.get() or "").strip()
        pipeline_third = (getattr(root, "pipeline_third_var", None) and root.pipeline_third_var.get() or "").strip()
        if pipeline_second == backend:
            pipeline_second = ""
        fast_mode = root.fast_mode.get() if getattr(root, "fast_mode", None) else False
        use_max_speed = root.max_speed_var.get() if getattr(root, "max_speed_var", None) else False
        quantization = (getattr(root, "quantization_var", None) and root.quantization_var.get()) or "none"
        btn_bench = getattr(root, "_benchmark_btn", None)
        if btn_bench:
            btn_bench.config(state=tk.DISABLED)

        def work():
            path, err = run_benchmark(backend, pipeline_second, pipeline_third, fast_mode, use_max_speed, quantization=quantization)

            def done():
                if btn_bench:
                    btn_bench.config(state=tk.NORMAL)
                if err:
                    messagebox.showerror("Benchmark", err)
                else:
                    messagebox.showinfo("Benchmark", "Saved to:\n%s" % path)

            root.after_idle(done)

        threading.Thread(target=work, daemon=True).start()

    root._benchmark_btn = ttk.Button(exp_frame, text="Benchmark", command=run_benchmark_click)
    root._benchmark_btn.pack(pady=8)

    def on_closing():
        save_config(root)
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_closing)
    root._cfg = cfg

    if sys.platform == "win32":
        setup_ctrl_t_hotkey(root)

    # Validation: required models (backend + pipeline_second + pipeline_third) must be downloaded before overlay appears
    backend = (root.grammar_backend.get() or "CoEdIT-large").strip()
    pipeline_second = (root.pipeline_second_var.get() or "").strip()
    pipeline_third = (cfg.get("pipeline_third_backend") or "").strip()
    if pipeline_second == backend:
        pipeline_second = ""
    required = get_required_download_variants(backend, pipeline_second, pipeline_third)
    missing = [v for v in required if not is_model_downloaded(DOWNLOAD_MODEL_IDS[v])]
    if not missing:
        root._validation_passed = True
        root._reader_creating = True
        try:
            overlay = create_text_overlay(
                root,
                start_x=cfg["overlay_x"],
                start_y=cfg["overlay_y"],
                width=cfg["overlay_w"],
                height=cfg["overlay_h"],
            )
            if block_locked:
                overlay._reader_lock()
                set_reader_state(root, overlay=overlay, locked=True)
            else:
                set_reader_state(root, overlay=overlay, locked=False)
            clipboard_poll_and_show(root)
        finally:
            root._reader_creating = False
    else:
        root._validation_passed = False
        root._lock_btn.config(state=tk.DISABLED)
        root._validation_label.config(
            text="Downloading required: %s..." % DOWNLOAD_MODEL_IDS.get(missing[0], missing[0])
        )
        root._validation_frame.pack(fill=tk.X, pady=(0, 8))
        start_model_download(missing[0])
        root._validation_progress.start(8)
        root.after(300, poll_validation_download)
