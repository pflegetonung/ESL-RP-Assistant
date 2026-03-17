# Diff building: original vs corrected text → display string + tags
"""Build display string and tag ranges from diff (remove/add highlighting)."""
import difflib
import re

# Chunk text for streaming display (sentence-boundary split, merge into ~max_chars chunks)
def split_text_for_streaming(text, max_chunk_chars=280):
    """Split text into chunks for incremental processing. Uses sentence boundaries, merges small sentences up to max_chunk_chars. Returns list of strings that concatenate with spaces to form the original (minus trailing/leading space)."""
    if not text or not text.strip():
        return []
    text = text.strip()
    parts = re.split(r"(?<=[.!?])\s+", text)
    parts = [p.strip() for p in parts if p.strip()]
    if not parts:
        return [text]
    if len(parts) == 1:
        return [text]
    chunks = []
    current = ""
    for i, p in enumerate(parts):
        add = " " + p if current else p
        if current and len(current) + len(add) > max_chunk_chars:
            chunks.append(current)
            current = p
        else:
            current = (current + " " + p).strip() if current else p
    if current:
        chunks.append(current)
    return chunks if len(chunks) > 1 else [text]

# Optional: semantic alignment via string2string (Stanford NLP)
_S2S_ALIGNER = None
_S2S_EMBEDDINGS = None


def _word_tokenize(text):
    """Split text into words (preserving order)."""
    if not text or not text.strip():
        return []
    return re.findall(r"[a-zA-Z0-9']+", text)


def _semantic_diff_string2string(original, corrected):
    """Use string2string (Hirschberg + word embeddings) for semantic word alignment. Returns (display_str, tags) or None."""
    global _S2S_ALIGNER, _S2S_EMBEDDINGS
    words_orig = _word_tokenize(original)
    words_corr = _word_tokenize(corrected)
    if not words_orig and not words_corr:
        return ("", []) if not original and not corrected else None
    if not words_orig or not words_corr:
        return None
    try:
        from string2string.alignment import Hirschberg
        from string2string.similarity import CosineSimilarity
        import numpy as np
    except ImportError:
        return None
    try:
        if _S2S_EMBEDDINGS is None:
            from string2string.misc.word_embeddings import GloVeEmbeddings
            _S2S_EMBEDDINGS = GloVeEmbeddings(model="glove.6B.200d", dim=200)
        emb = _S2S_EMBEDDINGS
        cos = CosineSimilarity()
    except Exception:
        return None
    try:
        all_words = list(dict.fromkeys(words_orig + words_corr))
        words_in_vocab = [w for w in all_words if w in getattr(emb, "vocabulary_dict", {})]
        if not words_in_vocab:
            return None
        vecs = emb.get_embedding(words_in_vocab)
        if vecs is None or hasattr(vecs, "shape") and 0 in vecs.shape:
            return None
        if hasattr(vecs, "numpy"):
            vecs = vecs.numpy()
        elif hasattr(vecs, "cpu"):
            vecs = vecs.cpu().numpy()
        word_to_idx = {w: i for i, w in enumerate(words_in_vocab)}
        if vecs.ndim == 1:
            vecs = vecs.reshape(1, -1)
        match_dict = {}
        for w1 in words_orig:
            if w1 not in match_dict:
                match_dict[w1] = {}
            idx1 = word_to_idx.get(w1)
            for w2 in words_corr:
                if w1 == w2:
                    match_dict[w1][w2] = 2.0
                    continue
                if idx1 is None:
                    continue
                idx2 = word_to_idx.get(w2)
                if idx2 is None:
                    continue
                v1 = vecs[idx1] if vecs.ndim == 2 else vecs
                v2 = vecs[idx2] if vecs.ndim == 2 else vecs
                sim = float(cos.compute(v1.reshape(1, -1), v2.reshape(1, -1), dim=1).squeeze())
                if sim > 0.6:
                    match_dict[w1][w2] = 1.0 + sim
    except Exception:
        return None
    try:
        if _S2S_ALIGNER is None:
            _S2S_ALIGNER = Hirschberg(
                match_weight=2.0,
                mismatch_weight=-1.0,
                gap_weight=-1.0,
                gap_char="-",
                match_dict=match_dict,
            )
        else:
            _S2S_ALIGNER.match_dict = match_dict
        a1, a2 = _S2S_ALIGNER.get_alignment(words_orig, words_corr)
    except Exception:
        return None
    if not a1 or not a2 or len(a1) != len(a2):
        return None
    gap = "-"
    segments = []
    for i in range(len(a1)):
        x, y = a1[i], a2[i]
        if x != gap and y != gap:
            if x == y or (match_dict.get(x) and y in match_dict.get(x, {})):
                segments.append((x, "normal"))
            else:
                segments.append((x, "error"))
                segments.append((y, "suggestion"))
        elif x != gap:
            segments.append((x, "error"))
        else:
            segments.append((y, "suggestion"))
    full = " ".join(s for s, _ in segments)
    tags = []
    pos = 0
    for i, (s, tag) in enumerate(segments):
        if s and tag != "normal":
            tags.append((pos, pos + len(s), tag))
        pos += len(s)
        if i < len(segments) - 1:
            pos += 1
    return (full, tags)


def _word_level_diff(original, corrected):
    """Word-level diff using difflib on tokenized words. Returns (display_str, tags) so overlay shows 'I went go to school' instead of 'wentgo'. No string2string required."""
    words_orig = _word_tokenize(original)
    words_corr = _word_tokenize(corrected)
    if not words_orig and not words_corr:
        return ("", []) if not original and not corrected else None
    if not words_orig or not words_corr:
        return None
    matcher = difflib.SequenceMatcher(None, words_orig, words_corr)
    segments = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for k in range(i1, i2):
                segments.append((words_orig[k], "normal"))
        elif tag == "replace":
            for k in range(i1, i2):
                segments.append((words_orig[k], "error"))
            for k in range(j1, j2):
                segments.append((words_corr[k], "suggestion"))
        elif tag == "delete":
            for k in range(i1, i2):
                segments.append((words_orig[k], "error"))
        elif tag == "insert":
            for k in range(j1, j2):
                segments.append((words_corr[k], "suggestion"))
    full = " ".join(s for s, _ in segments)
    tags = []
    pos = 0
    for i, (s, tag) in enumerate(segments):
        if s and tag != "normal":
            tags.append((pos, pos + len(s), tag))
        pos += len(s)
        if i < len(segments) - 1:
            pos += 1
    return (full, tags)


def _is_punctuation_only(s):
    if not s or not s.strip():
        return False
    import string
    return all(c in string.punctuation or c.isspace() for c in s)


def _expand_to_word_bounds(s, start, end):
    if start >= end or not s:
        return start, end
    word_pattern = re.compile(r"[a-zA-Z0-9']+")
    new_start, new_end = start, end
    for m in word_pattern.finditer(s):
        if m.end() <= start or m.start() >= end:
            continue
        new_start = min(new_start, m.start())
        new_end = max(new_end, m.end())
    return new_start, new_end


def _subtract_ranges(a, b, exclude):
    if not exclude:
        return [(a, b)] if a < b else []
    merged = []
    for x, y in sorted(exclude):
        if merged and x <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], y))
        else:
            merged.append((x, y))
    out = []
    cur = a
    for x, y in merged:
        if x >= b or y <= a:
            continue
        x, y = max(x, a), min(y, b)
        if cur < x:
            out.append((cur, x))
        cur = max(cur, y)
    if cur < b:
        out.append((cur, b))
    return out


def build_t5_diff_annotated(original, corrected):
    """Build display string and tags from diff. Order: string2string (semantic) → word-level diff → character-level difflib."""
    if not original and not corrected:
        return "", []
    if not corrected or original == corrected:
        return original or corrected, []
    semantic = _semantic_diff_string2string(original, corrected)
    if semantic is not None:
        return semantic
    word_level = _word_level_diff(original, corrected)
    if word_level is not None:
        return word_level
    matcher = difflib.SequenceMatcher(None, original, corrected)
    error_ranges = []
    expanded_opcodes = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "replace":
            i1w, i2w = _expand_to_word_bounds(original, i1, i2)
            j1w, j2w = _expand_to_word_bounds(corrected, j1, j2)
            error_ranges.append((i1w, i2w))
            expanded_opcodes.append((tag, i1, i2, j1, j2, i1w, i2w, j1w, j2w))
        elif tag == "delete":
            i1w, i2w = _expand_to_word_bounds(original, i1, i2)
            error_ranges.append((i1w, i2w))
            expanded_opcodes.append((tag, i1, i2, j1, j2, i1w, i2w, None, None))
        elif tag == "insert":
            j1w, j2w = _expand_to_word_bounds(corrected, j1, j2)
            expanded_opcodes.append((tag, i1, i2, j1, j2, None, None, j1w, j2w))
        else:
            expanded_opcodes.append((tag, i1, i2, j1, j2, None, None, None, None))
    segments = []
    for item in expanded_opcodes:
        n = len(item)
        tag = item[0] if n > 0 else "equal"
        i1 = item[1] if n > 1 else 0
        i2 = item[2] if n > 2 else 0
        j1 = item[3] if n > 3 else 0
        j2 = item[4] if n > 4 else 0
        i1w = item[5] if n > 5 else None
        i2w = item[6] if n > 6 else None
        j1w = item[7] if n > 7 else None
        j2w = item[8] if n > 8 else None
        if tag == "equal":
            for seg_start, seg_end in _subtract_ranges(i1, i2, error_ranges):
                if seg_start < seg_end:
                    segments.append((original[seg_start:seg_end], "normal"))
        elif tag == "replace":
            old_part = original[i1w:i2w] if (i1w is not None and i2w is not None and i1w < i2w) else ""
            new_part = corrected[j1w:j2w] if (j1w is not None and j2w is not None and j1w < j2w) else ""
            if old_part:
                segments.append((old_part, "error"))
            if new_part:
                segments.append((new_part, "suggestion"))
        elif tag == "delete":
            if i1w is not None and i2w is not None and i1w < i2w:
                segments.append((original[i1w:i2w], "error"))
        elif tag == "insert":
            if j1w is not None and j2w is not None and j1w < j2w:
                segments.append((corrected[j1w:j2w], "suggestion"))
    full = "".join(s for s, _ in segments)
    tags = []
    i = 0
    for s, tag in segments:
        if s and tag != "normal":
            tags.append((i, i + len(s), tag))
        i += len(s)
    return full, tags


def build_grammar_annotated(text, matches):
    """Build string and list (start, end, tag): errors red (whole words), additions green/blue."""
    if not text or not matches:
        return text or "", []
    sorted_matches = sorted(matches, key=lambda m: m.offset)
    segments = []
    pos = 0
    for m in sorted_matches:
        err_len = getattr(m, "error_length", None)
        if err_len is None:
            err_len = getattr(m, "errorLength", 0)
        err_end_raw = min(m.offset + err_len, len(text))
        err_start, err_end = _expand_to_word_bounds(text, m.offset, err_end_raw)
        if err_end <= pos:
            continue
        err_start = max(err_start, pos)
        if err_start > pos:
            segments.append((text[pos:err_start], "normal"))
        if err_start < err_end:
            segments.append((text[err_start:err_end], "error"))
        repl_list = getattr(m, "replacements", None) or []
        repl = (repl_list[0] if repl_list else "")
        if isinstance(repl, dict):
            repl = repl.get("value", "")
        repl = str(repl).strip()
        if repl:
            segments.append((" ", "normal"))
            sug_tag = "suggestion_punct" if _is_punctuation_only(repl) else "suggestion"
            segments.append((repl, sug_tag))
        pos = err_end
    if pos < len(text):
        segments.append((text[pos:], "normal"))
    full = "".join(s for s, _ in segments)
    tags = []
    i = 0
    for s, tag in segments:
        if s and tag != "normal":
            tags.append((i, i + len(s), tag))
        i += len(s)
    return full, tags
