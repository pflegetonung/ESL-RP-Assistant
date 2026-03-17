# Config / settings (Model layer)
"""Application config: load and save grammar_overlay_config.json."""
import os
import json

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "grammar_overlay_config.json")


def load_config():
    """Load saved window positions, sizes, and settings. Returns dict with defaults for missing keys."""
    defaults = {
        "main_x": 100, "main_y": 100, "main_w": 320, "main_h": 220,
        "overlay_x": 250, "overlay_y": 200, "overlay_w": 380, "overlay_h": 140,
        "backend": "CoEdIT-large", "fast_mode": False, "max_speed": False,
        "block_locked": True,
        "pipeline_second_backend": "t5-base-grammar",
        "pipeline_third_backend": "",
        "save_history": False,
        "quantization": "none",
        "restrict_to_gta5_window": True,
        "rp_language": "(Russian): ",
    }
    try:
        if os.path.isfile(CONFIG_PATH):
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            defaults.update(data)
    except Exception:
        pass
    for k in ("main_w", "main_h", "overlay_w", "overlay_h"):
        if defaults.get(k, 0) < 100:
            defaults[k] = {"main_w": 320, "main_h": 220, "overlay_w": 380, "overlay_h": 140}[k]
    if defaults.get("backend") not in ("CoEdIT-large", "CoEdIT-xl", "CoEdIT-xxl", "mT5-grammar", "t5-base-grammar"):
        defaults["backend"] = "CoEdIT-large"
    if defaults.get("pipeline_second_backend") not in ("", "CoEdIT-large", "CoEdIT-xl", "CoEdIT-xxl", "mT5-grammar", "t5-base-grammar"):
        defaults["pipeline_second_backend"] = "t5-base-grammar"
    if defaults.get("pipeline_third_backend") not in ("", "CoEdIT-large", "CoEdIT-xl", "CoEdIT-xxl", "mT5-grammar", "t5-base-grammar"):
        defaults["pipeline_third_backend"] = ""
    if defaults.get("quantization") not in ("none", "8bit", "4bit"):
        defaults["quantization"] = "none"
    if defaults.get("rp_language", "").strip() == "":
        defaults["rp_language"] = "(Russian): "
    return defaults


def save_config(root):
    """Save main window and overlay position/size, and selected settings."""
    try:
        data = {
            "main_x": root.winfo_x(),
            "main_y": root.winfo_y(),
            "main_w": root.winfo_width(),
            "main_h": root.winfo_height(),
            "backend": root.grammar_backend.get() if hasattr(root, "grammar_backend") else "CoEdIT-large",
            "fast_mode": root.fast_mode.get() if hasattr(root, "fast_mode") else False,
            "max_speed": root.max_speed_var.get() if hasattr(root, "max_speed_var") else False,
            "block_locked": getattr(root, "_reader_locked", True),
            "pipeline_second_backend": root.pipeline_second_var.get() if getattr(root, "pipeline_second_var", None) else "",
            "pipeline_third_backend": root.pipeline_third_var.get() if getattr(root, "pipeline_third_var", None) else "",
            "save_history": root.save_history_var.get() if getattr(root, "save_history_var", None) else False,
            "quantization": root.quantization_var.get() if getattr(root, "quantization_var", None) else "none",
            "restrict_to_gta5_window": root.restrict_to_gta5_var.get() if getattr(root, "restrict_to_gta5_var", None) else True,
            "rp_language": root.rp_language_var.get() if getattr(root, "rp_language_var", None) else "(Russian): ",
        }
        overlay = getattr(root, "_reader_overlay", None)
        if overlay and hasattr(overlay, "winfo_exists") and overlay.winfo_exists():
            state = getattr(overlay, "_reader_state", None)
            if state is not None:
                data["overlay_x"] = state.get("wx", 250)
                data["overlay_y"] = state.get("wy", 200)
                data["overlay_w"] = state.get("ww", 380)
                data["overlay_h"] = state.get("wh", 140)
        else:
            data["overlay_x"] = data.get("overlay_x", 250)
            data["overlay_y"] = data.get("overlay_y", 200)
            data["overlay_w"] = data.get("overlay_w", 380)
            data["overlay_h"] = data.get("overlay_h", 140)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass
