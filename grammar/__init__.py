# Grammar: backends, diff, download, benchmark
from grammar.constants import (
    COEDIT_VARIANTS,
    COEDIT_MODEL_IDS,
    DOWNLOAD_MODEL_IDS,
    MT5_MODEL_ID,
    T5_BASE_GRAMMAR_MODEL_ID,
    GRAMMAR_UNAVAILABLE,
    T5_CORRECTED,
    PIPELINE_BACKEND_CHOICES,
)
from grammar.diff import build_t5_diff_annotated, build_grammar_annotated, split_text_for_streaming
from grammar import download as _download
from grammar import backends as _backends

is_model_downloaded = _download.is_model_downloaded
start_model_download = _download.start_model_download
get_required_download_variants = _download.get_required_download_variants
get_download_state = _download.get_download_state
get_correct_fn_for_backend = _backends.get_correct_fn_for_backend
run_benchmark = _backends.run_benchmark
get_grammar_coedit = _backends.get_grammar_coedit
get_grammar_mt5 = _backends.get_grammar_mt5
get_grammar_t5base = _backends.get_grammar_t5base
get_coedit_errors = _backends.get_coedit_errors
get_mt5_error = _backends.get_mt5_error
get_t5base_error = _backends.get_t5base_error

__all__ = [
    "COEDIT_VARIANTS",
    "COEDIT_MODEL_IDS",
    "DOWNLOAD_MODEL_IDS",
    "MT5_MODEL_ID",
    "T5_BASE_GRAMMAR_MODEL_ID",
    "GRAMMAR_UNAVAILABLE",
    "T5_CORRECTED",
    "PIPELINE_BACKEND_CHOICES",
    "build_t5_diff_annotated",
    "build_grammar_annotated",
    "split_text_for_streaming",
    "is_model_downloaded",
    "start_model_download",
    "get_required_download_variants",
    "get_download_state",
    "get_correct_fn_for_backend",
    "run_benchmark",
    "get_grammar_coedit",
    "get_grammar_mt5",
    "get_grammar_t5base",
    "get_coedit_errors",
    "get_mt5_error",
    "get_t5base_error",
]
