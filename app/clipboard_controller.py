# Clipboard presenter: poll clipboard, run grammar pipeline, update overlay
"""Orchestrates clipboard polling and grammar correction; updates overlay (View) from backends (Model).

Streaming flow (single model): backend runs model.generate(..., streamer=streamer) in a thread; the streamer
yields decoded chunks to our worker thread; the worker sets overlay._streaming_pending[0] = accumulated_text.
The main (Tk) thread does not run our code until an event occurs, so the overlay runs a 50ms timer that polls
_streaming_pending and updates the text widget. We never clear _streaming_pending in the worker (generation
can finish before the next poll), only in the final "Done" callback.
"""
import threading

from grammar import (
    COEDIT_VARIANTS,
    T5_CORRECTED,
    build_t5_diff_annotated,
    get_correct_fn_for_backend,
    get_coedit_errors,
    get_mt5_error,
    get_t5base_error,
    get_grammar_coedit,
    get_grammar_mt5,
    get_grammar_t5base,
    split_text_for_streaming,
)
from history import append_to_history


def get_clipboard_text(root):
    try:
        s = root.clipboard_get()
        return (s or "").strip()
    except Exception:
        return ""


def clipboard_poll_and_show(root):
    overlay = getattr(root, "_reader_overlay", None)
    if overlay is None or not overlay.winfo_exists():
        if getattr(root, "_capture_after_id", None):
            try:
                root.after_cancel(root._capture_after_id)
            except Exception:
                pass
        root._capture_after_id = None
        return
    text_win = getattr(overlay, "_text_overlay", None)
    if not text_win or not text_win.winfo_exists():
        root._capture_after_id = root.after(500, clipboard_poll_and_show, root)
        return
    clipboard_text = get_clipboard_text(root)
    last = getattr(root, "_last_clipboard_text", None)
    if clipboard_text == last:
        root._capture_after_id = root.after(500, clipboard_poll_and_show, root)
        return
    root._last_clipboard_text = clipboard_text

    if not clipboard_text:
        set_text = getattr(text_win, "_set_text", None)
        if set_text:
            set_text("(Copy text with Ctrl+C — block will update automatically)", None)
        root._capture_after_id = root.after(500, clipboard_poll_and_show, root)
        return

    stripped = clipboard_text.strip()
    is_me = stripped.lower().startswith("/me")
    if is_me:
        text_to_process = stripped[3:].strip()
        if not text_to_process:
            text_to_process = clipboard_text
            is_me = False
    else:
        text_to_process = clipboard_text

    capture_gen = getattr(root, "_capture_gen", 0) + 1
    root._capture_gen = capture_gen
    backend_var = getattr(root, "grammar_backend", None)
    backend = (backend_var.get() if hasattr(backend_var, "get") else None) or "CoEdIT-large"
    coedit_variant = "large"
    if backend and backend.startswith("CoEdIT-") and backend.replace("CoEdIT-", "") in COEDIT_VARIANTS:
        coedit_variant = backend.replace("CoEdIT-", "")
    use_mt5 = backend == "mT5-grammar"
    use_t5base = backend == "t5-base-grammar"
    fast_var = getattr(root, "fast_mode", None)
    fast_mode = fast_var.get() if (fast_var and hasattr(fast_var, "get")) else False
    use_max_speed = getattr(root, "max_speed_var", None) and getattr(root.max_speed_var, "get", None) and root.max_speed_var.get()
    quantization = (getattr(root, "quantization_var", None) and getattr(root.quantization_var, "get", lambda: "none")()) or "none"
    pipeline_second = (getattr(root, "pipeline_second_var", None) and root.pipeline_second_var.get() or "").strip()
    pipeline_third = (getattr(root, "pipeline_third_var", None) and root.pipeline_third_var.get() or "").strip()
    if pipeline_second == backend:
        pipeline_second = ""
    use_save_history = getattr(root, "save_history_var", None) and getattr(root.save_history_var, "get", lambda: False)()
    status_first = "T5 Base Grammar" if use_t5base else ("FLAN-T5 Grammar" if use_mt5 else "CoEdIT-%s" % coedit_variant)

    def show_original():
        set_text_fn = getattr(text_win, "_set_text", None) if text_win and text_win.winfo_exists() else None
        if set_text_fn:
            set_text_fn(text_to_process, T5_CORRECTED, meta={"model": "Copied — checking grammar: %s" % status_first, "fast": fast_mode, "is_me": is_me})

    root.after_idle(show_original)

    def worker():
        my_gen = capture_gen
        text = text_to_process
        append_to_history(text, use_save_history)
        matches = None
        backend_name = "T5 Base Grammar" if use_t5base else ("FLAN-T5 Grammar" if use_mt5 else "CoEdIT-%s" % coedit_variant)
        set_text = getattr(text_win, "_set_text", None)
        _coedit_errors = get_coedit_errors()
        _mt5_error = get_mt5_error()
        _t5base_error = get_t5base_error()

        def on_main(display_text, display_matches, meta_name):
            if my_gen < getattr(root, "_capture_gen", 0):
                return
            if not overlay.winfo_exists() or not text_win.winfo_exists():
                return
            if set_text:
                set_text(display_text or "(empty)", display_matches, meta={"model": meta_name, "fast": fast_mode, "is_me": is_me})
            root._capture_last_shown_gen = my_gen

        chunks = split_text_for_streaming(text)
        if len(chunks) > 1:
            fn1, name1 = get_correct_fn_for_backend(backend, use_max_speed, quantization=quantization)
            fn2 = name2 = None
            if pipeline_second:
                fn2, name2 = get_correct_fn_for_backend(pipeline_second, use_max_speed, quantization=quantization)
            fn3 = name3 = None
            if pipeline_second and pipeline_third:
                if pipeline_third == backend:
                    fn3, name3 = fn1, name1
                elif pipeline_third == pipeline_second:
                    fn3, name3 = fn2, name2
                else:
                    fn3, name3 = get_correct_fn_for_backend(pipeline_third, use_max_speed, quantization=quantization)
            if fn1 is None:
                text = text + "\n\n[First model unavailable]"
                root.after_idle(lambda: on_main(text, T5_CORRECTED, backend_name))
                return

            def run_chunk(chunk):
                try:
                    if fn3 is not None:
                        a1 = (fn1(chunk, fast=fast_mode) or "").strip()
                        a2 = (fn2(a1, fast=fast_mode) or "").strip()
                        return (fn3(a2, fast=fast_mode) or "").strip()
                    if fn2 is not None:
                        a1 = (fn1(chunk, fast=fast_mode) or "").strip()
                        return (fn2(a1, fast=fast_mode) or "").strip()
                    return (fn1(chunk, fast=fast_mode) or "").strip()
                except Exception:
                    return chunk

            acc_orig = ""
            acc_corr = ""
            total = len(chunks)
            for i, chunk in enumerate(chunks):
                if my_gen < getattr(root, "_capture_gen", 0):
                    return
                corrected = run_chunk(chunk)
                acc_orig = (acc_orig + " " + chunk).strip() if acc_orig else chunk
                acc_corr = (acc_corr + " " + corrected).strip() if acc_corr else corrected
                disp, tag_ranges = build_t5_diff_annotated(acc_orig, acc_corr)
                n = i + 1
                status = "Checking grammar: part %d/%d" % (n, total)
                root.after_idle(lambda d=disp, t=tag_ranges, st=status: on_main(d, ("tags", t) if t else T5_CORRECTED, st))
            done_status = "Done: %s" % backend_name
            if pipeline_second and name2:
                done_status = "Done: %s → %s" % (name1, name2)
            if fn3 and name3:
                done_status = "Done: %s → %s → %s" % (name1, name2, name3)
            root.after_idle(lambda: on_main(acc_corr, T5_CORRECTED, done_status))
            return

        try:
            if pipeline_second and pipeline_third:
                fn1, name1 = get_correct_fn_for_backend(backend, use_max_speed, quantization=quantization)
                fn2, name2 = get_correct_fn_for_backend(pipeline_second, use_max_speed, quantization=quantization)
                if pipeline_third == backend:
                    fn3, name3 = fn1, name1
                elif pipeline_third == pipeline_second:
                    fn3, name3 = fn2, name2
                else:
                    fn3, name3 = get_correct_fn_for_backend(pipeline_third, use_max_speed, quantization=quantization)
                if fn1 is None:
                    text = text + "\n\n[Pipeline: first model (%s) unavailable]" % (backend_name or backend)
                    matches = T5_CORRECTED
                    root.after_idle(lambda: on_main(text, matches, backend_name))
                    return
                if fn2 is None:
                    text = text + "\n\n[Pipeline: second model (%s) unavailable]" % (name2 or pipeline_second)
                    matches = T5_CORRECTED
                    root.after_idle(lambda: on_main(text, matches, backend_name))
                    return
                if fn3 is None:
                    text = text + "\n\n[Pipeline: third model (%s) unavailable]" % (name3 or pipeline_third)
                    matches = T5_CORRECTED
                    root.after_idle(lambda: on_main(text, matches, backend_name))
                    return
                original_text = text
                try:
                    a1 = (fn1(original_text, fast=fast_mode) or "").strip()
                except Exception:
                    text = text + "\n\n[Pipeline: error in first model — see console]"
                    matches = T5_CORRECTED
                    root.after_idle(lambda: on_main(text, matches, backend_name))
                    return
                disp1, tags1 = build_t5_diff_annotated(original_text, a1)
                root.after_idle(lambda: on_main(disp1 or a1, ("tags", tags1) if tags1 else T5_CORRECTED, "After %s → checking %s" % (name1, name2)))
                try:
                    a2 = (fn2(a1, fast=fast_mode) or "").strip()
                except Exception:
                    text = text + "\n\n[Pipeline: error in second model — see console]"
                    matches = T5_CORRECTED
                    root.after_idle(lambda: on_main(text, matches, backend_name))
                    return
                disp2, tags2 = build_t5_diff_annotated(original_text, a2)
                if tags2:
                    root.after_idle(lambda: on_main(disp2 or a2, ("tags", tags2), "After %s → %s → checking %s" % (name1, name2, name3)))
                else:
                    root.after_idle(lambda: on_main(a2, T5_CORRECTED, "After %s → %s (no changes) → checking %s" % (name1, name2, name3)))
                try:
                    final = (fn3(a2, fast=fast_mode) or "").strip()
                except Exception:
                    text = text + "\n\n[Pipeline: error in third model — see console]"
                    matches = T5_CORRECTED
                    root.after_idle(lambda: on_main(text, matches, backend_name))
                    return
                display_str, tag_ranges = build_t5_diff_annotated(original_text, final)
                has_changes = bool(tag_ranges)
                if has_changes:
                    text = display_str
                    matches = ("tags", tag_ranges)
                else:
                    matches = T5_CORRECTED
                    text = (final or original_text) + "\n\n[Pipeline: no changes]"
                root.after_idle(lambda: on_main(text, matches, "Done: %s → %s → %s" % (name1, name2, name3)))
                return
            if pipeline_second:
                fn1, name1 = get_correct_fn_for_backend(backend, use_max_speed, quantization=quantization)
                fn2, name2 = get_correct_fn_for_backend(pipeline_second, use_max_speed, quantization=quantization)
                if fn1 is None:
                    text = text + "\n\n[Pipeline: first model (%s) unavailable]" % (backend_name or backend)
                    matches = T5_CORRECTED
                    root.after_idle(lambda: on_main(text, matches, backend_name))
                    return
                if fn2 is None:
                    n2 = get_correct_fn_for_backend(pipeline_second, use_max_speed, quantization=quantization)[1] or pipeline_second
                    text = text + "\n\n[Pipeline: second model (%s) unavailable]" % n2
                    matches = T5_CORRECTED
                    root.after_idle(lambda: on_main(text, matches, backend_name))
                    return
                original_text = text
                try:
                    intermediate = fn1(original_text, fast=fast_mode)
                    intermediate = (intermediate or "").strip()
                except Exception:
                    text = text + "\n\n[Pipeline: error in first model — see console]"
                    matches = T5_CORRECTED
                    root.after_idle(lambda: on_main(text, matches, backend_name))
                    return
                disp_mid, tags_mid = build_t5_diff_annotated(original_text, intermediate)
                root.after_idle(lambda: on_main(disp_mid or intermediate, ("tags", tags_mid) if tags_mid else T5_CORRECTED, "After %s → checking %s" % (name1, name2)))
                try:
                    final = fn2(intermediate, fast=fast_mode)
                    final = (final or "").strip()
                except Exception:
                    text = text + "\n\n[Pipeline: error in second model — see console]"
                    matches = T5_CORRECTED
                    root.after_idle(lambda: on_main(text, matches, backend_name))
                    return
                display_str, tag_ranges = build_t5_diff_annotated(original_text, final)
                has_changes = bool(tag_ranges)
                if has_changes:
                    text = display_str
                    matches = ("tags", tag_ranges)
                else:
                    matches = T5_CORRECTED
                    text = (final or original_text) + "\n\n[Pipeline: no changes]"
                root.after_idle(lambda: on_main(text, matches, "Done: %s → %s" % (name1, name2)))
                return
            # Single model
            correct_fn = get_grammar_t5base(use_max_speed=use_max_speed, quantization=quantization) if use_t5base else (
                get_grammar_mt5(use_max_speed=use_max_speed, quantization=quantization) if use_mt5 else get_grammar_coedit(coedit_variant, use_max_speed=use_max_speed, quantization=quantization)
            )
            if correct_fn is not None:
                try:
                    original_text = text
                    overlay._streaming_status[0] = "%s (generating…)" % backend_name
                    overlay._streaming_is_me[0] = is_me
                    def stream_cb(acc):
                        if getattr(overlay, "_streaming_pending", None) is not None:
                            overlay._streaming_pending[0] = acc
                    corrected = correct_fn(text, fast=fast_mode, stream_callback=stream_cb)
                    # Don't clear _streaming_pending here: main thread polls every 50ms and may not have read the last value yet
                    corrected = (corrected or "").strip()
                    has_changes = bool(corrected and original_text.strip() != corrected.strip())
                    if has_changes:
                        display_str, tag_ranges = build_t5_diff_annotated(original_text, corrected)
                        text = display_str
                        matches = ("tags", tag_ranges)
                    else:
                        matches = T5_CORRECTED
                        no_changes_msg = "[T5 Base: no changes]" if use_t5base else ("[FLAN-T5: no changes]" if use_mt5 else "[CoEdIT: no changes]")
                        text = (corrected or original_text) + ("\n\n%s" % no_changes_msg if not has_changes else "")
                except Exception:
                    text = text + "\n\n[%s: error during check — see console]" % backend_name
                    matches = T5_CORRECTED
            else:
                if use_t5base:
                    err = _t5base_error.get((use_max_speed, quantization)) if isinstance(_t5base_error, dict) else _t5base_error
                    err = err or "pip install transformers torch"
                    text = text + "\n\n[T5 Base Grammar unavailable: %s]" % (err[:70] if err else "install dependencies")
                elif use_mt5:
                    err = _mt5_error.get((use_max_speed, quantization)) if isinstance(_mt5_error, dict) else _mt5_error
                    err = err or "pip install transformers torch"
                    text = text + "\n\n[FLAN-T5 Grammar unavailable: %s]" % (err[:70] if err else "install dependencies")
                else:
                    err = _coedit_errors.get((coedit_variant, use_max_speed, quantization)) or _coedit_errors.get((coedit_variant, use_max_speed)) or _coedit_errors.get(coedit_variant) or "pip install transformers torch"
                    text = text + "\n\n[CoEdIT-%s unavailable: %s]" % (coedit_variant, err[:70] if err else "install dependencies")
                matches = T5_CORRECTED
        except Exception:
            import traceback
            traceback.print_exc()
        def _final_update():
            on_main(text, matches, "Done: %s" % backend_name)
            if getattr(overlay, "_streaming_pending", None) is not None:
                overlay._streaming_pending[0] = None
        root.after_idle(_final_update)

    threading.Thread(target=worker, daemon=True).start()
    root._capture_after_id = root.after(500, clipboard_poll_and_show, root)
