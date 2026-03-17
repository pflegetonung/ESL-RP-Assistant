# Grammar backends: CoEdIT, mT5, T5-base; correct_fn and benchmark
"""Load and run grammar correction models; pipeline and benchmark."""
import os
import json
import time
import threading
import warnings
import logging

warnings.filterwarnings("ignore", message=".*pin_memory.*", category=UserWarning)
logging.getLogger("transformers").setLevel(logging.WARNING)

from grammar.constants import (
    COEDIT_VARIANTS,
    COEDIT_MODEL_IDS,
    MT5_MODEL_ID,
    T5_BASE_GRAMMAR_MODEL_ID,
    T5_BASE_GRAMMAR_PREFIX,
    GRAMMAR_INSTRUCTION,
    DOWNLOAD_MODEL_IDS,
)
from grammar.download import is_model_downloaded

_coedit_models = {}
_coedit_errors = {}
_coedit_init_lock = threading.Lock()
_mt5_models = {}
_mt5_errors = {}
_mt5_lock = threading.Lock()
_t5base_models = {}
_t5base_errors = {}
_t5base_lock = threading.Lock()


def _cuda_available():
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:
        return False


def get_coedit_errors():
    return _coedit_errors


def get_mt5_error():
    return _mt5_errors


def get_t5base_error():
    return _t5base_errors


def _load_model_kwargs(use_max_speed, quantization):
    """Return kwargs for from_pretrained: torch_dtype and optionally load_in_8bit/load_in_4bit."""
    use_8bit = quantization == "8bit"
    use_4bit = quantization == "4bit"
    if (use_8bit or use_4bit) and _cuda_available():
        try:
            import torch
            if use_8bit:
                return {"load_in_8bit": True}
            if use_4bit:
                return {"load_in_4bit": True}
        except Exception:
            pass
    import torch
    dtype = torch.float16 if (use_max_speed and _cuda_available()) else None
    return {"torch_dtype": dtype} if dtype is not None else {}


def get_grammar_coedit(variant="large", use_max_speed=False, quantization="none"):
    global _coedit_models, _coedit_errors
    if variant not in COEDIT_VARIANTS:
        variant = "large"
    model_id = COEDIT_MODEL_IDS[variant]
    if not is_model_downloaded(model_id):
        return None
    cache_key = (variant, bool(use_max_speed), quantization)
    if cache_key in _coedit_models:
        return _coedit_models[cache_key]
    if cache_key in _coedit_errors:
        return None
    with _coedit_init_lock:
        if cache_key in _coedit_models:
            return _coedit_models[cache_key]
        if cache_key in _coedit_errors:
            return None
        try:
            import torch
            from transformers import AutoTokenizer, T5ForConditionalGeneration
            tokenizer = AutoTokenizer.from_pretrained(model_id)
            kwargs = _load_model_kwargs(use_max_speed, quantization)
            model = T5ForConditionalGeneration.from_pretrained(model_id, **kwargs)
            if _cuda_available() and not (kwargs.get("load_in_8bit") or kwargs.get("load_in_4bit")):
                model = model.cuda()
                try:
                    torch.backends.cuda.matmul.allow_tf32 = True
                    torch.backends.cudnn.allow_tf32 = True
                except Exception:
                    pass
            if _cuda_available() and hasattr(torch, "compile") and not (kwargs.get("load_in_8bit") or kwargs.get("load_in_4bit")):
                try:
                    model = torch.compile(model, mode="max-autotune" if use_max_speed else "reduce-overhead")
                except Exception:
                    pass
            def correct_fn(text, fast=False, stream_callback=None):
                if not (text and text.strip()):
                    return text
                raw = text.strip()
                inp = GRAMMAR_INSTRUCTION + raw
                try:
                    input_ids = tokenizer(inp, return_tensors="pt", truncation=True, max_length=512)
                    if _cuda_available():
                        input_ids = {k: v.cuda() for k, v in input_ids.items()}
                    gen_max = 128 if fast else 256
                    infer = getattr(torch, "inference_mode", torch.no_grad)
                    if stream_callback is not None:
                        try:
                            from transformers import TextIteratorStreamer
                        except ImportError:
                            from transformers.generation.streamers import TextIteratorStreamer
                        streamer = TextIteratorStreamer(tokenizer, skip_special_tokens=True, skip_prompt=True)
                        inp_ids = input_ids["input_ids"]
                        def gen_thread():
                            with infer():
                                model.generate(inp_ids, max_length=gen_max, num_beams=1, streamer=streamer)
                        t = threading.Thread(target=gen_thread)
                        t.start()
                        accumulated = ""
                        for chunk in streamer:
                            accumulated += chunk
                            stream_callback(accumulated.strip())
                            time.sleep(0.02)  # yield so main thread can process UI updates
                        t.join()
                        edited = (accumulated or "").strip()
                    else:
                        with infer():
                            outputs = model.generate(input_ids["input_ids"], max_length=gen_max, num_beams=1)
                        edited = tokenizer.decode(outputs[0], skip_special_tokens=True)
                        edited = (edited or "").strip()
                    if edited.startswith(GRAMMAR_INSTRUCTION):
                        edited = edited[len(GRAMMAR_INSTRUCTION):].strip()
                    return edited or raw
                except Exception:
                    return text
            _coedit_models[cache_key] = correct_fn
            if _cuda_available() and not (kwargs.get("load_in_8bit") or kwargs.get("load_in_4bit")):
                try:
                    correct_fn("he go to school")
                except Exception:
                    pass
            return _coedit_models[cache_key]
        except Exception as e:
            _coedit_errors[cache_key] = str(e)
            return None


def get_grammar_mt5(use_max_speed=False, quantization="none"):
    global _mt5_models, _mt5_errors
    if not is_model_downloaded(MT5_MODEL_ID):
        return None
    cache_key = (bool(use_max_speed), quantization)
    if cache_key in _mt5_models:
        return _mt5_models[cache_key]
    if cache_key in _mt5_errors:
        return None
    with _mt5_lock:
        if cache_key in _mt5_models:
            return _mt5_models[cache_key]
        if cache_key in _mt5_errors:
            return None
        try:
            import torch
            from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
            tokenizer = AutoTokenizer.from_pretrained(MT5_MODEL_ID)
            kwargs = _load_model_kwargs(use_max_speed, quantization)
            model = AutoModelForSeq2SeqLM.from_pretrained(MT5_MODEL_ID, **kwargs)
            if _cuda_available() and not (kwargs.get("load_in_8bit") or kwargs.get("load_in_4bit")):
                model = model.cuda()
            def correct_fn(text, fast=False, stream_callback=None):
                if not (text and text.strip()):
                    return text
                raw = text.strip()
                try:
                    inputs = tokenizer(raw, return_tensors="pt", truncation=True, max_length=512)
                    if _cuda_available():
                        inputs = {k: v.cuda() for k, v in inputs.items()}
                    max_new = 64 if fast else 128
                    infer = getattr(torch, "inference_mode", torch.no_grad)
                    if stream_callback is not None:
                        try:
                            from transformers import TextIteratorStreamer
                        except ImportError:
                            from transformers.generation.streamers import TextIteratorStreamer
                        streamer = TextIteratorStreamer(tokenizer, skip_special_tokens=True, skip_prompt=True)
                        inputs["streamer"] = streamer
                        inputs["max_new_tokens"] = max_new
                        def gen_thread():
                            with infer():
                                model.generate(**inputs)
                        t = threading.Thread(target=gen_thread)
                        t.start()
                        accumulated = ""
                        for chunk in streamer:
                            accumulated += chunk
                            stream_callback(accumulated.strip())
                            time.sleep(0.02)  # yield so main thread can process UI updates
                        t.join()
                        corrected = (accumulated or raw).strip()
                    else:
                        with infer():
                            output = model.generate(**inputs, max_new_tokens=max_new)
                        corrected = tokenizer.decode(output[0], skip_special_tokens=True)
                        corrected = (corrected or raw).strip()
                    return corrected
                except Exception:
                    return text
            _mt5_models[cache_key] = correct_fn
            return _mt5_models[cache_key]
        except Exception as e:
            _mt5_errors[cache_key] = str(e)
            return None


def get_grammar_t5base(use_max_speed=False, quantization="none"):
    global _t5base_models, _t5base_errors
    if not is_model_downloaded(T5_BASE_GRAMMAR_MODEL_ID):
        return None
    cache_key = (bool(use_max_speed), quantization)
    if cache_key in _t5base_models:
        return _t5base_models[cache_key]
    if cache_key in _t5base_errors:
        return None
    with _t5base_lock:
        if cache_key in _t5base_models:
            return _t5base_models[cache_key]
        if cache_key in _t5base_errors:
            return None
        try:
            import torch
            from transformers import AutoTokenizer, T5ForConditionalGeneration
            tokenizer = AutoTokenizer.from_pretrained(T5_BASE_GRAMMAR_MODEL_ID)
            kwargs = _load_model_kwargs(use_max_speed, quantization)
            model = T5ForConditionalGeneration.from_pretrained(T5_BASE_GRAMMAR_MODEL_ID, **kwargs)
            if _cuda_available() and not (kwargs.get("load_in_8bit") or kwargs.get("load_in_4bit")):
                model = model.cuda()
            def correct_fn(text, fast=False, stream_callback=None):
                if not (text and text.strip()):
                    return text
                raw = text.strip()
                inp = T5_BASE_GRAMMAR_PREFIX + raw
                try:
                    input_ids = tokenizer(inp, return_tensors="pt", truncation=True, max_length=512)
                    if _cuda_available():
                        input_ids = {k: v.cuda() for k, v in input_ids.items()}
                    max_new = 64 if fast else 128
                    infer = getattr(torch, "inference_mode", torch.no_grad)
                    if stream_callback is not None:
                        try:
                            from transformers import TextIteratorStreamer
                        except ImportError:
                            from transformers.generation.streamers import TextIteratorStreamer
                        streamer = TextIteratorStreamer(tokenizer, skip_special_tokens=True, skip_prompt=True)
                        inp_ids = input_ids["input_ids"]
                        def gen_thread():
                            with infer():
                                model.generate(inp_ids, max_new_tokens=max_new, streamer=streamer)
                        t = threading.Thread(target=gen_thread)
                        t.start()
                        accumulated = ""
                        for chunk in streamer:
                            accumulated += chunk
                            stream_callback(accumulated.strip())
                            time.sleep(0.02)  # yield so main thread can process UI updates
                        t.join()
                        corrected = (accumulated or raw).strip()
                    else:
                        with infer():
                            output = model.generate(input_ids["input_ids"], max_new_tokens=max_new)
                        corrected = tokenizer.decode(output[0], skip_special_tokens=True)
                        corrected = (corrected or raw).strip()
                    return corrected
                except Exception:
                    return text
            _t5base_models[cache_key] = correct_fn
            return _t5base_models[cache_key]
        except Exception as e:
            _t5base_errors[cache_key] = str(e)
            return None


def get_correct_fn_for_backend(backend, use_max_speed, quantization="none"):
    if not backend:
        return None, None
    if backend == "t5-base-grammar":
        fn = get_grammar_t5base(use_max_speed=use_max_speed, quantization=quantization)
        return fn, "T5 Base Grammar"
    if backend == "mT5-grammar":
        fn = get_grammar_mt5(use_max_speed=use_max_speed, quantization=quantization)
        return fn, "FLAN-T5 Grammar"
    if backend.startswith("CoEdIT-"):
        v = backend.replace("CoEdIT-", "")
        if v in COEDIT_VARIANTS:
            fn = get_grammar_coedit(v, use_max_speed=use_max_speed, quantization=quantization)
            return fn, "CoEdIT-%s" % v
    return None, None


BENCHMARK_SENTENCES = [
    "I was driving to work this morning when suddenly my car start making strange noise and I don't know what it mean.",
    "After we finish the meeting, my manager tell that we should reconsider the whole project because results was not satisfying enough.",
    "I thought that he already send the documents yesterday, but later I realize he completely forget about it.",
    "While I was waiting in the line at the store, a man behind me start complaining that cashier working too slowly.",
    "She said she will call me back after she arrive home, but until now I didn't received any message from her.",
    "Even though I try to explain the situation several times, they still don't understand why this decision was necessary.",
    "When we was younger, we spend almost every weekend outside, but now everyone busy with their own problems.",
    "I didn't expected that moving to another city would be so stressful and require so much time to adapt.",
    "He was looking at me like he know something important that nobody else in the room was aware about.",
    "If I would knew how complicated this task will become, I probably never agree to take responsibility for it.",
    "We planned to leave early in the morning, but because nobody set the alarm properly we waking up too late.",
    "The movie was much more longer than I thought, and by the time it finished I already feeling exhausted.",
    "She was trying to convince me that everything under control, although it was obvious that situation getting worse.",
    "I don't remember exactly where I put my wallet, but I sure that I had it with me earlier today.",
    "After he explain the rules again, I finally begin understanding what I was supposed to do from the start.",
    "They told that the system will automatically update itself, but instead it stop working completely after restart.",
    "I was thinking about changing my job for long time, yet every time I try make decision something stopping me.",
    "When the rain started suddenly, people run inside the building even if some of them didn't finished their conversations.",
    "She ask me whether I ever been in another country before, and I answered that I never travel abroad.",
    "Yesterday when I was going to meet my friend which I didn’t saw for long time, I suddenly realize that I forget bring the documents what he ask me prepare earlier, and while I trying to explain him situation he become angry because he thinking that I don’t taking this seriously even though I already told that I was working on it since few days and almost finish everything before something unexpected was happened.",
    "/me looks around the street carefully as if he tries understand why everything suddenly becomes so quiet around him",
    "/me takes notebook from his bag and starts writing something quickly like he afraid he will forget important detail",
    "/me scratches his chin while thinking about what you just said but still don’t fully understand the situation",
    "/me leans closer to you and lowers his voice because he doesn’t wants other people hearing this conversation",
    "/me checks his phone again hoping message finally arrives but screen still shows nothing new which makes him annoyed",
    "/me sighs deeply and explains the story again even though he already tell it several times before",
    "/me looks toward the building entrance like he expecting someone appear any moment now",
    "/me adjusts backpack on shoulder and waits silently while trying not looking suspicious to people nearby",
    "/me folds arms and watches the argument carefully as if he tries decide whose side he should support",
    "/me glances at the sky noticing clouds getting darker and wondering if rain will starts soon",
    "/me steps aside giving you more space while he continues observing everything happening around carefully",
    "/me takes small step forward and begins explaining plan although he not completely sure it will work",
    "/me looks surprised for a second before realizing he misunderstand what you actually meant earlier",
    "/me runs hand through his hair trying calm himself after situation becomes more stressful than expected",
    "/me checks the door handle again making sure it locked properly because he don’t trust the mechanism",
    "/me listens carefully to your words but still feels like something important is missing from explanation",
    "/me nods slowly pretending he understands while actually trying figure out what he should say next",
    "/me looks back over shoulder making sure nobody follows him before continuing walking forward",
    "/me stops near the corner and waits patiently hoping you will arrive before things gets worse",
    "/me exhales quietly and relaxes little after realizing problem was not as serious as he first thought"
]


def run_benchmark(backend, pipeline_second, pipeline_third=None, fast_mode=None, use_max_speed=None, quantization="none"):
    if fast_mode is None:
        fast_mode = False
    if use_max_speed is None:
        use_max_speed = False
    if pipeline_third is None:
        pipeline_third = ""
    fn1, _ = get_correct_fn_for_backend(backend, use_max_speed, quantization=quantization)
    if fn1 is None:
        return None, "First model unavailable"
    fn2 = None
    if pipeline_second and pipeline_second != backend:
        fn2, _ = get_correct_fn_for_backend(pipeline_second, use_max_speed, quantization=quantization)
        if fn2 is None:
            return None, "Second model unavailable"
    fn3 = None
    if pipeline_third:
        if pipeline_third == backend:
            fn3 = fn1
        elif pipeline_second and pipeline_third == pipeline_second:
            fn3 = fn2
        else:
            fn3, _ = get_correct_fn_for_backend(pipeline_third, use_max_speed, quantization=quantization)
        if fn3 is None:
            return None, "Third model unavailable"
    lines = []
    for i, sentence in enumerate(BENCHMARK_SENTENCES):
        num = i + 1
        a0 = sentence.strip()
        if a0.lower().startswith("/me"):
            text_to_process = a0[3:].strip() or a0
        else:
            text_to_process = a0
        try:
            t0 = time.perf_counter()
            a1 = (fn1(text_to_process, fast=fast_mode) or "").strip()
            t1 = time.perf_counter() - t0
        except Exception as e:
            a1 = "[error: %s]" % str(e)[:80]
            t1 = 0.0
        lines.append("%dA: %s" % (num, a0))
        lines.append("%dB: %s  [%.3fs]" % (num, a1, t1))
        a_prev = a1
        if fn2 is not None:
            try:
                t2_start = time.perf_counter()
                a2 = (fn2(a_prev, fast=fast_mode) or "").strip()
                t2 = time.perf_counter() - t2_start
            except Exception as e:
                a2 = "[error: %s]" % str(e)[:80]
                t2 = 0.0
            lines.append("%dC: %s  [%.3fs]" % (num, a2, t2))
            a_prev = a2
        if fn3 is not None:
            try:
                t3_start = time.perf_counter()
                a3 = (fn3(a_prev, fast=fast_mode) or "").strip()
                t3 = time.perf_counter() - t3_start
            except Exception as e:
                a3 = "[error: %s]" % str(e)[:80]
                t3 = 0.0
            lines.append("%dD: %s  [%.3fs]" % (num, a3, t3))
        lines.append("")
    out_dir = os.path.dirname(os.path.abspath(__file__))
    if out_dir.endswith("grammar"):
        out_dir = os.path.dirname(out_dir)
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    path = os.path.join(out_dir, "grammar_benchmark_%s.txt" % timestamp)
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        return path, None
    except Exception as e:
        return None, str(e)
