# Model download: Hugging Face snapshot_download, validation helpers
"""Download models by variant; check required variants for backend + pipeline."""
import os
import threading

from grammar.constants import DOWNLOAD_MODEL_IDS


def _make_progress_tqdm_class(progress_callback):
    """Build a tqdm subclass that reports progress to a shared callback (thread-safe string setter)."""
    try:
        from tqdm.auto import tqdm as base_tqdm
    except ImportError:
        base_tqdm = None

    if base_tqdm is None:
        return None

    class _ProgressTqdm(base_tqdm):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._progress_callback = progress_callback

        def update(self, n=1):
            ret = super().update(n)
            if not self._progress_callback:
                return ret
            desc = (self.desc or "Downloading").strip()
            if self.total is not None and self.total > 0:
                pct = min(100, int(100 * self.n / self.total))
                self._progress_callback("%s %d%%" % (desc, pct))
            else:
                self._progress_callback("%s (%s)" % (desc, self.n))
            return ret

    return _ProgressTqdm


def _hf_cache_dir():
    try:
        from huggingface_hub import constants
        return os.path.expanduser(getattr(constants, "HF_HUB_CACHE", os.environ.get("HF_HUB_CACHE", "~/.cache/huggingface/hub")))
    except Exception:
        return os.path.expanduser(os.environ.get("HF_HUB_CACHE", "~/.cache/huggingface/hub"))


def _repo_cache_path(model_id):
    cache = _hf_cache_dir()
    parts = model_id.split("/")
    name = parts[-1] if parts else model_id
    org = parts[0] if len(parts) > 1 else ""
    folder = "models--%s--%s" % (org, name) if org else "models--%s" % name
    return os.path.join(cache, folder)


def _cache_folder_size(path):
    if not path or not os.path.isdir(path):
        return 0
    total = 0
    try:
        for entry in os.scandir(path):
            if entry.is_file(follow_symlink=False):
                total += entry.stat().st_size
            elif entry.is_dir(follow_symlink=False):
                total += _cache_folder_size(entry.path)
    except OSError:
        pass
    return total


def is_model_downloaded(model_id):
    try:
        from transformers import AutoTokenizer
        AutoTokenizer.from_pretrained(model_id, local_files_only=True)
        return True
    except Exception:
        return False


_download_state = {"variant": None, "thread": None, "done": False, "error": None, "progress": None}


def get_download_state():
    return _download_state


def _download_model_thread(variant):
    model_id = DOWNLOAD_MODEL_IDS.get(variant)
    if not model_id:
        _download_state["error"] = "Unknown variant"
        _download_state["done"] = True
        return
    _download_state["progress"] = "Preparing..."
    try:
        from huggingface_hub import snapshot_download

        def set_progress(msg):
            _download_state["progress"] = msg

        tqdm_class = _make_progress_tqdm_class(set_progress)
        kwargs = {"repo_id": model_id}
        if tqdm_class is not None:
            kwargs["tqdm_class"] = tqdm_class
        snapshot_download(**kwargs)
        _download_state["error"] = None
    except Exception as e:
        _download_state["error"] = str(e)
    finally:
        _download_state["progress"] = None
        _download_state["done"] = True


def start_model_download(variant):
    if _download_state["thread"] is not None and _download_state["thread"].is_alive():
        return False
    _download_state["variant"] = variant
    _download_state["done"] = False
    _download_state["error"] = None
    _download_state["progress"] = None
    _download_state["thread"] = threading.Thread(target=_download_model_thread, args=(variant,), daemon=True)
    _download_state["thread"].start()
    return True


def _backend_to_download_variant(backend):
    if backend == "CoEdIT-large":
        return "large"
    if backend == "CoEdIT-xl":
        return "xl"
    if backend == "CoEdIT-xxl":
        return "xxl"
    if backend == "mT5-grammar":
        return "mt5"
    if backend == "t5-base-grammar":
        return "t5base"
    return None


def get_required_download_variants(backend, pipeline_second, pipeline_third=None):
    out = []
    v1 = _backend_to_download_variant(backend)
    if v1 is not None and v1 not in out:
        out.append(v1)
    if pipeline_second and pipeline_second != backend:
        v2 = _backend_to_download_variant(pipeline_second)
        if v2 is not None and v2 not in out:
            out.append(v2)
    if pipeline_third and pipeline_third != backend and pipeline_third != pipeline_second:
        v3 = _backend_to_download_variant(pipeline_third)
        if v3 is not None and v3 not in out:
            out.append(v3)
    return out
