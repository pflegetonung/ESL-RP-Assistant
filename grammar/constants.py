# Grammar backends: model IDs and sentinel constants
"""Model IDs, variants, and sentinel values for grammar overlay."""

COEDIT_VARIANTS = ("large", "xl", "xxl")
COEDIT_MODEL_IDS = {
    "large": "grammarly/coedit-large",
    "xl": "grammarly/coedit-xl",
    "xxl": "grammarly/coedit-xxl",
}
COEDIT_EXPECTED_BYTES = {
    "large": 3 * (1024 ** 3),
    "xl": 11 * (1024 ** 3),
    "xxl": 45 * (1024 ** 3),
}
GRAMMAR_INSTRUCTION = "Fix the grammar: "

MT5_MODEL_ID = "pszemraj/flan-t5-large-grammar-synthesis"
T5_BASE_GRAMMAR_MODEL_ID = "vennify/t5-base-grammar-correction"
T5_BASE_GRAMMAR_PREFIX = "grammar: "

DOWNLOAD_MODEL_IDS = {
    **COEDIT_MODEL_IDS,
    "mt5": MT5_MODEL_ID,
    "t5base": T5_BASE_GRAMMAR_MODEL_ID,
}

PIPELINE_BACKEND_CHOICES = ("", "CoEdIT-large", "CoEdIT-xl", "CoEdIT-xxl", "mT5-grammar", "t5-base-grammar")

# Sentinels for overlay display
GRAMMAR_UNAVAILABLE = object()
T5_CORRECTED = object()
