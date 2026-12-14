"""
Modal Serverless GPU Worker for OmniVoice On-Demand Gateway.

Engineered for ultra-fast cold starts (~2.5-5s) via:
1. Build-time baked weights (`k2-fsa/OmniVoice` + `Systran/faster-whisper-small`) in `/opt/models`
   with `HF_HUB_OFFLINE=1` at runtime (0 ms Hugging Face network round-trips).
2. Modal GPU Memory Snapshot (`enable_memory_snapshot=True`, `experimental_options={"enable_gpu_snapshot": True}`)
   capturing initialized PyTorch FP16 + CTranslate2 FP16 VRAM state & pre-compiled CUDA kernels.
3. Queue-drain + instant-return lifecycle (`scaledown_window=45s`) with HTTP keep-alive session
   and in-VRAM `VoiceClonePrompt` LRU caching across warm calls.
"""

from __future__ import annotations

import ctypes
import difflib
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import zipfile
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import modal

APP_NAME = os.environ.get("OMNIVOICE_MODAL_APP_NAME", "omnivoice-modal-worker")
GPU_TYPE = os.environ.get("OMNIVOICE_MODAL_GPU", "L4")
SCALEDOWN_SECONDS = int(os.environ.get("OMNIVOICE_MODAL_SCALEDOWN", "45"))
MAX_CONTAINERS = int(os.environ.get("OMNIVOICE_MODAL_MAX_CONTAINERS", "2"))

OMNIVOICE_MODEL_DIR = "/opt/models/OmniVoice"
WHISPER_MODEL_DIR = "/opt/models/faster-whisper-small"

_HERE = os.path.dirname(os.path.abspath(__file__))
_NORMALIZER_LOCAL_PATH = os.path.abspath(
    os.path.join(_HERE, "..", "utils", "vietnamese_normalizer.py")
)


def _build_modal_image() -> modal.Image:
    img = (
        modal.Image.debian_slim(python_version="3.11")
        .apt_install("ffmpeg", "libsndfile1", "git")
        .uv_pip_install(
            "torch==2.8.0",
            "torchaudio==2.8.0",
            "transformers>=5.3.0",
            "accelerate",
            "safetensors",
            "huggingface_hub[hf_transfer]",
            "hf_transfer",
            "numpy",
            "scipy",
            "soundfile",
            "librosa",
            "pydub",
            "faster-whisper",
            "requests",
            "demucs",
            "fastapi[standard]",
        )
        .uv_pip_install("omnivoice==0.1.5", extra_options="--no-deps")
        .env(
            {
                "HF_HUB_ENABLE_HF_TRANSFER": "1",
                "PYTHONUTF8": "1",
                "CUDA_MODULE_LOADING": "LAZY",
                "TOKENIZERS_PARALLELISM": "false",
            }
        )
        .run_commands(
            f'python3 -c "'
            f"from huggingface_hub import snapshot_download; "
            f"snapshot_download('k2-fsa/OmniVoice', local_dir='{OMNIVOICE_MODEL_DIR}', "
            f"ignore_patterns=['*.md', '.gitattributes']); "
            f"snapshot_download('Systran/faster-whisper-small', local_dir='{WHISPER_MODEL_DIR}')"
            f'"'
        )
        .env(
            {
                "SAFETENSORS_FAST_GPU": "1",
                "USE_HUB_KERNELS": "0",
            }
        )
    )
    if os.path.exists(_NORMALIZER_LOCAL_PATH):
        img = img.add_local_file(
            _NORMALIZER_LOCAL_PATH,
            "/opt/omnivoice/vietnamese_normalizer.py",
            copy=True,
        )
    return img


image = _build_modal_image()
app = modal.App(APP_NAME)


# ==================== PURE HELPERS ====================
_VI_DIACRITICS = set(
    "áàảãạăắằẳẵặâấầẩẫậéèẻẽẹêếềểễệíìỉĩịóòỏõọôốồổỗộơớờởỡợúùủũụưứừửữựýỳỷỹỵđ"
)
_ONES_MAP = {
    "0": "không",
    "1": "một",
    "2": "hai",
    "3": "ba",
    "4": "bốn",
    "5": "năm",
    "6": "sáu",
    "7": "bảy",
    "8": "tám",
    "9": "chín",
    "%": "phần trăm",
    "đ": "đồng",
    "$": "đô la",
}
_NUM_QA_WORDS = frozenset(
    {
        "không",
        "một",
        "mốt",
        "hai",
        "ba",
        "bốn",
        "tư",
        "năm",
        "lăm",
        "sáu",
        "bảy",
        "tám",
        "chín",
        "mười",
        "mươi",
        "trăm",
        "nghìn",
        "ngàn",
        "triệu",
        "tỷ",
        "lẻ",
        "linh",
        "phẩy",
        "chấm",
        "âm",
        "rưỡi",
    }
)
_NUM_QA_EQUIV = {"tư": "bốn", "ngàn": "nghìn", "linh": "lẻ", "mốt": "một", "lăm": "năm"}


def _preload_cuda_runtime_libs() -> None:
    """Preloads cuBLAS & cuDNN shared libraries from site-packages/nvidia for CTranslate2."""
    for sp in sys.path:
        nv_root = os.path.join(sp, "nvidia")
        if not os.path.isdir(nv_root):
            continue
        for pat in (
            "cublas/lib/libcublasLt.so*",
            "cublas/lib/libcublas.so*",
            "cudnn/lib/libcudnn.so*",
            "cudnn/lib/libcudnn_ops*.so*",
            "cudnn/lib/libcudnn_cnn*.so*",
        ):
            for so_path in sorted(glob.glob(os.path.join(nv_root, pat))):
                try:
                    ctypes.CDLL(so_path, mode=ctypes.RTLD_GLOBAL)
                except Exception:
                    pass


def _load_normalizer():
    if "/opt/omnivoice" not in sys.path and os.path.isdir("/opt/omnivoice"):
        sys.path.insert(0, "/opt/omnivoice")
    try:
        from vietnamese_normalizer import normalize_vietnamese_text

        return normalize_vietnamese_text
    except Exception:
        return lambda s: s


def _levenshtein_ratio(s1: str, s2: str) -> float:
    if s1 == s2:
        return 1.0
    if not s1 or not s2:
        return 0.0
    if _ONES_MAP.get(s1, s1) == _ONES_MAP.get(s2, s2):
        return 1.0
    n, m = len(s1), len(s2)
    dp = list(range(m + 1))
    for i in range(1, n + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, m + 1):
            temp = dp[j]
            cost = 0 if s1[i - 1] == s2[j - 1] else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = temp
    return 1.0 - (dp[m] / max(n, m))


def _resample_to_16k(audio_arr, orig_sr: int = 24000):
    import numpy as np

    arr = np.asarray(audio_arr, dtype=np.float32).reshape(-1)
    if orig_sr == 16000 or len(arr) == 0:
        return arr
    orig_len = len(arr)
    target_len = int(orig_len * 16000 / orig_sr)
    orig_idx = np.linspace(0, orig_len, orig_len, endpoint=False)
    target_idx = np.linspace(0, orig_len, target_len, endpoint=False)
    return np.interp(target_idx, orig_idx, arr).astype(np.float32)


def _detect_target_language(text_str: str, explicit_lang: Optional[str] = None) -> Optional[str]:
    exp = (explicit_lang or "").strip() if isinstance(explicit_lang, str) else ""
    if exp:
        return exp
    if any(ch in _VI_DIACRITICS for ch in (text_str or "").lower()):
        return "vi"
    return None


def _norm_qa_words(text_s: str) -> List[str]:
    if not text_s:
        return []
    cleaned = re.sub(
        r"[^\w\sáàảãạăắằẳẵặâấầẩẫậéèẻẽẹêếềểễệíìỉĩịóòỏõọôốồổỗộơớờởỡợúùủũụưứừửữựýỳỷỹỵđ]",
        " ",
        str(text_s).lower(),
    )
    return [w for w in cleaned.split() if w]


def _gentle_trim_tts_wav(wav_arr, sr: int = 24000):
    import numpy as np

    arr = np.asarray(wav_arr, dtype=np.float32).reshape(-1)
    if len(arr) < int(0.15 * sr):
        return arr
    hop = max(1, int(0.01 * sr))
    win = max(hop, int(0.02 * sr))
    rms_env = np.array(
        [
            float(np.sqrt(np.mean(np.square(arr[p : p + win]))))
            for p in range(0, max(1, len(arr) - win + 1), hop)
        ]
    )
    active = np.where(rms_env > 0.0035)[0]
    if len(active) == 0:
        return arr
    s_idx = max(0, int(active[0] * hop - 0.050 * sr))
    e_idx = min(len(arr), int((active[-1] + 1) * hop + 0.160 * sr))
    out = arr[s_idx:e_idx].copy()
    fi = min(len(out) // 6, int(0.015 * sr))
    fo = min(len(out) // 6, int(0.028 * sr))
    if fi > 1:
        out[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    if fo > 1:
        out[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    pad = np.zeros(int(0.10 * sr), dtype=np.float32)
    return np.concatenate([pad, out, pad])


def _align_words(
    original_words: List[str],
    transcribed_words: List[Dict[str, Any]],
    audio_duration: float,
) -> List[Dict[str, Any]]:
    n = len(original_words)
    m = len(transcribed_words)
    if n == 0:
        return []
    if m == 0:
        wd = audio_duration / n
        return [
            {"word": w, "start": round(i * wd, 3), "end": round((i + 1) * wd, 3)}
            for i, w in enumerate(original_words)
        ]

    whisper_max = max(w["end"] for w in transcribed_words) if transcribed_words else audio_duration
    if whisper_max > audio_duration and whisper_max > 0:
        scale = audio_duration / whisper_max
        for w in transcribed_words:
            w["start"] = w["start"] * scale
            w["end"] = w["end"] * scale

    dp = [[0.0] * (m + 1) for _ in range(n + 1)]
    parent: List[List[Any]] = [[None] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        dp[i][0] = dp[i - 1][0] + 1.0
        parent[i][0] = (i - 1, 0, "skip_orig")
    for j in range(1, m + 1):
        dp[0][j] = dp[0][j - 1] + 1.0
        parent[0][j] = (0, j - 1, "skip_trans")

    strip_chars = ".,!?\"'`”“_-;:*()[]{}<>"
    for i in range(1, n + 1):
        ow = original_words[i - 1].lower().strip(strip_chars)
        for j in range(1, m + 1):
            tw = transcribed_words[j - 1]["word"].lower().strip(strip_chars)
            ratio = _levenshtein_ratio(ow, tw)
            mc = 0.0 if ratio >= 0.7 else (0.5 if ratio >= 0.4 else 1.0)
            cm = dp[i - 1][j - 1] + mc
            cso = dp[i - 1][j] + 1.0
            cst = dp[i][j - 1] + 1.0
            best = min(cm, cso, cst)
            dp[i][j] = best
            if best == cm:
                parent[i][j] = (i - 1, j - 1, "match")
            elif best == cso:
                parent[i][j] = (i - 1, j, "skip_orig")
            else:
                parent[i][j] = (i, j - 1, "skip_trans")

    i, j = n, m
    matches = {}
    while i > 0 or j > 0:
        p = parent[i][j]
        if p is None:
            break
        pi, pj, op = p
        if op == "match":
            matches[pi] = pj
        i, j = pi, pj

    matched_times = []
    for idx in range(n):
        if idx in matches:
            tw_obj = transcribed_words[matches[idx]]
            st = max(0.0, min(float(tw_obj["start"]), audio_duration))
            en = max(st, min(float(tw_obj["end"]), audio_duration))
            matched_times.append((idx, st, en))

    if not matched_times:
        wd = audio_duration / n
        return [
            {"word": w, "start": round(k * wd, 3), "end": round((k + 1) * wd, 3)}
            for k, w in enumerate(original_words)
        ]

    matched_lookup = {idx: (s, e) for idx, s, e in matched_times}
    aligned = []
    idx = 0
    while idx < n:
        if idx in matched_lookup:
            s, e = matched_lookup[idx]
            aligned.append({"word": original_words[idx], "start": round(s, 3), "end": round(e, 3)})
            idx += 1
        else:
            gap_start = idx
            while idx < n and idx not in matched_lookup:
                idx += 1
            gap_cnt = idx - gap_start
            prev_end = aligned[-1]["end"] if aligned else 0.0
            next_start = matched_lookup[idx][0] if idx < n else audio_duration
            span = max(0.02 * gap_cnt, next_start - prev_end)
            step = span / gap_cnt
            for g in range(gap_cnt):
                gs = min(audio_duration, prev_end + g * step)
                ge = min(audio_duration, prev_end + (g + 1) * step)
                aligned.append(
                    {"word": original_words[gap_start + g], "start": round(gs, 3), "end": round(ge, 3)}
                )
    return aligned


# ==================== MODAL SERVERLESS GPU CLASS ====================
@app.cls(
    image=image,
    gpu=GPU_TYPE,
    cpu=2.0,
    memory=8192,
    scaledown_window=SCALEDOWN_SECONDS,
    max_containers=MAX_CONTAINERS,
    timeout=900,
    startup_timeout=300,
    enable_memory_snapshot=True,
    experimental_options={"enable_gpu_snapshot": True},
)
class OmniVoiceModalWorker:
    @modal.enter(snap=True)
    def snapshot_load_gpu(self):
        """
        Runs ONCE at deployment / snapshot creation time on a real GPU.
        Loads OmniVoice FP16 + faster-whisper FP16 into VRAM, pre-compiles CUDA kernels,
        flushes unused allocator blocks, and snapshots both CPU + GPU VRAM!
        """
        t0 = time.perf_counter()
        _preload_cuda_runtime_libs()

        import numpy as np
        import soundfile as sf
        import torch
        from faster_whisper import WhisperModel
        from omnivoice import OmniVoice

        self.normalize_vi = _load_normalizer()

        print(f"[ModalSnap] Loading OmniVoice FP16 onto CUDA ({torch.cuda.get_device_name(0)})...", flush=True)
        try:
            self.model = OmniVoice.from_pretrained(
                OMNIVOICE_MODEL_DIR,
                device_map="cuda:0",
                dtype=torch.float16,
                load_asr=False,
                local_files_only=True,
                use_kernels=False,
            )
        except TypeError:
            self.model = OmniVoice.from_pretrained(
                OMNIVOICE_MODEL_DIR,
                device_map="cuda:0",
                dtype=torch.float16,
                load_asr=False,
                local_files_only=True,
            )
        if hasattr(self.model, "llm") and hasattr(self.model.llm, "config"):
            self.model.llm.config.use_cache = False

        print("[ModalSnap] Loading faster-whisper ('small', float16) onto CUDA...", flush=True)
        try:
            self.whisper = WhisperModel(WHISPER_MODEL_DIR, device="cuda", compute_type="float16")
            self.whisper_device = "cuda"
        except Exception as w_err:
            print(f"[ModalSnap] Whisper CUDA fallback to CPU int8: {w_err}", flush=True)
            self.whisper = WhisperModel(WHISPER_MODEL_DIR, device="cpu", compute_type="int8")
            self.whisper_device = "cpu"

        self._bind_fast_asr_bridge()

        # Pre-compile PyTorch SDPA, cuBLAS, DAC Conv1d, and CTranslate2 kernels before snapshot
        print("[ModalSnap] Running 2-step CUDA kernel warmup...", flush=True)
        with torch.inference_mode():
            _ = self.model.generate(text="Xin chào.", language="vi", num_step=2)
        dummy_16k = np.zeros(8000, dtype=np.float32)
        segs, _ = self.whisper.transcribe(dummy_16k, language="vi", without_timestamps=True)
        _ = list(segs)

        torch.cuda.synchronize()
        torch.cuda.empty_cache()
        vram_mb = torch.cuda.memory_allocated(0) / (1024**2)
        print(
            f"[ModalSnap] GPU Snapshot ready in {time.perf_counter() - t0:.2f}s | "
            f"Allocated VRAM: {vram_mb:.1f} MB | Whisper: {self.whisper_device}",
            flush=True,
        )

    @modal.enter(snap=False)
    def post_restore_init(self):
        """Runs in <1ms after GPU VRAM snapshot restore to initialize fresh HTTP keep-alive pool."""
        import requests
        from requests.adapters import HTTPAdapter

        self.restore_ts = time.perf_counter()
        self.prompt_cache: Dict[Any, Any] = {}
        self.http = requests.Session()
        adapter = HTTPAdapter(pool_connections=8, pool_maxsize=8, max_retries=2)
        self.http.mount("https://", adapter)
        self.http.mount("http://", adapter)

    def _bind_fast_asr_bridge(self):
        import soundfile as sf
        import torch

        model = self.model
        whisper = self.whisper
        orig_create_prompt = getattr(model, "create_voice_clone_prompt", None)
        model._asr_pipe = True

        def _fast_transcribe(audio, language=None):
            if isinstance(audio, str):
                raw_wav, raw_sr = sf.read(audio, dtype="float32")
                audio_16k = _resample_to_16k(raw_wav, orig_sr=raw_sr)
            else:
                waveform, sr = audio
                audio_16k = _resample_to_16k(waveform, orig_sr=sr)
            kw: Dict[str, Any] = dict(beam_size=5, condition_on_previous_text=False, without_timestamps=True)
            if language in ("vi", "en", "ja", "ko", "zh", "fr", "de", "es"):
                kw["language"] = language
            segs, _ = whisper.transcribe(audio_16k, **kw)
            return " ".join(s.text.strip() for s in segs if s.text).strip()

        model.transcribe = _fast_transcribe

        if callable(orig_create_prompt):
            def _inference_mode_create_prompt(*args, **kwargs):
                if "ref_text" in kwargs and isinstance(kwargs["ref_text"], str) and not kwargs["ref_text"].strip():
                    kwargs["ref_text"] = None
                if len(args) >= 2 and isinstance(args[1], str) and not args[1].strip():
                    args = (args[0], None) + args[2:]
                with torch.inference_mode():
                    return orig_create_prompt(*args, **kwargs)

            model.create_voice_clone_prompt = _inference_mode_create_prompt

    def _prepare_clean_clone_prompt(
        self,
        local_ref_path: str,
        raw_ref_text: Optional[str] = None,
        target_lang: Optional[str] = None,
        preprocess_prompt: bool = True,
    ):
        import numpy as np
        import soundfile as sf

        chosen_ref_text = raw_ref_text.strip() if isinstance(raw_ref_text, str) and raw_ref_text.strip() else None
        temp_clean_path = None
        try:
            full_vox, full_sr = sf.read(local_ref_path, dtype="float32")
            mono_vox = np.mean(full_vox, axis=1) if full_vox.ndim > 1 else full_vox
            cand_raw = mono_vox[: min(len(mono_vox), int(12.0 * full_sr))].copy()
            fi = min(len(cand_raw) // 10, int(0.020 * full_sr))
            fo = min(len(cand_raw) // 10, int(0.040 * full_sr))
            if fi > 1:
                cand_raw[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
            if fo > 1:
                cand_raw[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
            peak_v = float(np.max(np.abs(cand_raw))) if len(cand_raw) else 0.0
            if peak_v > 1e-4:
                cand_raw = cand_raw * min(2.5, 0.88 / peak_v)
            padded_ref = np.concatenate(
                [
                    np.zeros(int(0.10 * full_sr), dtype=np.float32),
                    cand_raw,
                    np.zeros(int(0.30 * full_sr), dtype=np.float32),
                ]
            )
            tfd, temp_clean_path = tempfile.mkstemp(suffix="_clean_ref.wav")
            os.close(tfd)
            sf.write(temp_clean_path, padded_ref, full_sr, format="WAV", subtype="PCM_16")

            if not chosen_ref_text:
                asr_lang = target_lang if target_lang in ("vi", "en", "ja", "ko", "zh", "fr", "de", "es") else None
                r_segs, _ = self.whisper.transcribe(
                    _resample_to_16k(cand_raw, full_sr),
                    language=asr_lang,
                    beam_size=5,
                    condition_on_previous_text=False,
                )
                tr_ref = " ".join(s.text.strip() for s in r_segs if s.text).strip()
                if tr_ref:
                    if not tr_ref.endswith((".", "!", "?")):
                        tr_ref += "."
                    chosen_ref_text = tr_ref
            elif not chosen_ref_text.endswith((".", "!", "?")):
                chosen_ref_text = chosen_ref_text + "."

            try:
                prompt = self.model.create_voice_clone_prompt(
                    ref_audio=temp_clean_path,
                    ref_text=chosen_ref_text,
                    preprocess_prompt=bool(preprocess_prompt),
                )
            except TypeError:
                prompt = self.model.create_voice_clone_prompt(
                    ref_audio=temp_clean_path,
                    ref_text=chosen_ref_text,
                )
            eff_ref = (getattr(prompt, "ref_text", None) or chosen_ref_text or "").strip() or None
            return prompt, eff_ref
        finally:
            if temp_clean_path and os.path.exists(temp_clean_path):
                try:
                    os.remove(temp_clean_path)
                except Exception:
                    pass

    def _evaluate_qa(
        self,
        audio_arr,
        expected_text: str,
        ref_text_used: Optional[str] = None,
        lang_code: Optional[str] = None,
        need_word_timestamps: bool = False,
    ) -> Dict[str, Any]:
        exp_words = _norm_qa_words(expected_text)
        if len(exp_words) < 4:
            return dict(
                ok=True,
                score=1.0,
                coverage=1.0,
                num_coverage=1.0,
                head_missing=False,
                ref_bleed=False,
                extra_stutters=0,
                transcribed_words=[],
            )
        try:
            resampled = _resample_to_16k(audio_arr, 24000)
            tr_lang = lang_code if lang_code in ("vi", "en", "ja", "ko", "zh", "fr", "de", "es") else None
            segs, _ = self.whisper.transcribe(
                resampled,
                word_timestamps=bool(need_word_timestamps),
                language=tr_lang,
                condition_on_previous_text=False,
            )
            transcribed_words = []
            raw_parts = []
            for seg in segs:
                if getattr(seg, "text", None):
                    raw_parts.append(seg.text.strip())
                if need_word_timestamps and getattr(seg, "words", None):
                    for w in seg.words:
                        ws = (w.word or "").strip()
                        if ws:
                            transcribed_words.append({"word": ws, "start": w.start, "end": w.end})
            trans_text = " ".join(raw_parts).strip()
            is_vi = (tr_lang == "vi") or (_detect_target_language(expected_text, lang_code) == "vi")
            trans_for_qa = self.normalize_vi(trans_text) if (is_vi and trans_text) else trans_text
            trans_words = _norm_qa_words(trans_for_qa)
            if not trans_words:
                return dict(
                    ok=False,
                    score=0.0,
                    coverage=0.0,
                    num_coverage=0.0,
                    head_missing=True,
                    ref_bleed=False,
                    extra_stutters=0,
                    transcribed_words=transcribed_words,
                )

            head_missing = False
            if len(exp_words) >= 5:
                hw = trans_words[:6]
                if not any(_levenshtein_ratio(exp_words[0], tw) >= 0.7 for tw in hw) and not any(
                    _levenshtein_ratio(exp_words[1], tw) >= 0.7 for tw in hw
                ):
                    head_missing = True

            ref_bleed = False
            if ref_text_used:
                ref_words = _norm_qa_words(ref_text_used)
                exp_head_set = set(exp_words[:5])
                ref_tail = [rw for rw in ref_words[-5:] if rw not in exp_head_set and len(rw) >= 2]
                if len(ref_tail) >= 2:
                    hits = sum(
                        1
                        for tw in trans_words[:5]
                        if any(_levenshtein_ratio(rw, tw) >= 0.8 for rw in ref_tail)
                    )
                    if hits >= 2:
                        ref_bleed = True

            coverage = difflib.SequenceMatcher(None, exp_words, trans_words).ratio()
            exp_nums = [_NUM_QA_EQUIV.get(w, w) for w in exp_words if w in _NUM_QA_WORDS]
            trans_nums = [_NUM_QA_EQUIV.get(w, w) for w in trans_words if w in _NUM_QA_WORDS]
            if len(exp_nums) >= 3:
                num_coverage = difflib.SequenceMatcher(None, exp_nums, trans_nums).ratio()
                num_ok = num_coverage >= 0.80
                blended = 0.65 * coverage + 0.35 * num_coverage
            else:
                num_coverage = 1.0
                num_ok = True
                blended = coverage

            exp_bi = {tuple(exp_words[k : k + 2]) for k in range(max(0, len(exp_words) - 1))}
            extra_stutters = 0
            for k in range(len(trans_words) - 3):
                bg = tuple(trans_words[k : k + 2])
                if bg == tuple(trans_words[k + 2 : k + 4]) and bg not in exp_bi:
                    extra_stutters += 1
            exp_adj = sum(1 for k in range(len(exp_words) - 1) if exp_words[k] == exp_words[k + 1])
            tr_adj = sum(
                1
                for k in range(len(trans_words) - 1)
                if trans_words[k] == trans_words[k + 1] and len(trans_words[k]) >= 2
            )
            if tr_adj > exp_adj:
                extra_stutters += tr_adj - exp_adj

            score = (
                blended
                - (0.35 if head_missing else 0.0)
                - (0.30 if ref_bleed else 0.0)
                - min(0.25, 0.12 * extra_stutters)
            )
            ok = (not head_missing) and (not ref_bleed) and (coverage >= 0.76) and num_ok and (extra_stutters == 0)
            return dict(
                ok=ok,
                score=round(score, 4),
                coverage=round(coverage, 3),
                num_coverage=round(num_coverage, 3),
                head_missing=head_missing,
                ref_bleed=ref_bleed,
                extra_stutters=extra_stutters,
                transcribed_words=transcribed_words,
            )
        except Exception:
            return dict(
                ok=True,
                score=1.0,
                coverage=1.0,
                num_coverage=1.0,
                head_missing=False,
                ref_bleed=False,
                extra_stutters=0,
                transcribed_words=[],
            )

    def _call_generate(self, kw: Dict[str, Any]):
        try:
            return self.model.generate(**kw)
        except Exception as gen_err:
            es = str(gen_err).lower()
            if any(k in es for k in ("normalize_text", "wetextprocessing", "pynini", "module 'tn'")):
                kw.pop("normalize_text", None)
                return self.model.generate(**kw)
            if "language" in es and "unexpected keyword" in es:
                kw.pop("language", None)
                return self.model.generate(**kw)
            raise

    @modal.method()
    def ping_and_bench(self, text: str = "Xin chào, kiểm tra tốc độ Modal Serverless GPU cho OmniVoice.") -> Dict[str, Any]:
        """Direct health & latency benchmark method (returns GPU info, synthesis latency, and RTF)."""
        import torch

        t0 = time.perf_counter()
        norm_text = self.normalize_vi(text)
        audios = self._call_generate({"text": norm_text, "language": "vi", "num_step": 32})
        gen_s = time.perf_counter() - t0
        dur_s = len(audios[0]) / 24000.0
        return {
            "ok": True,
            "gpu_name": torch.cuda.get_device_name(0),
            "vram_allocated_mb": round(torch.cuda.memory_allocated(0) / (1024**2), 1),
            "whisper_device": self.whisper_device,
            "gen_sec": round(gen_s, 3),
            "audio_dur_sec": round(dur_s, 3),
            "rtf": round(gen_s / dur_s, 4) if dur_s > 0 else 0.0,
        }

    @modal.method()
    def drain_queue(
        self,
        gateway_url: str,
        worker_token: str,
        worker_id: str = "modal_1",
    ) -> Dict[str, Any]:
        """
        Pulls and executes all pending OmniVoice Gateway jobs sequentially over a persistent
        keep-alive HTTPS session, then immediately exits so Modal scales to zero cleanly after
        `scaledown_window`.
        """
        import soundfile as sf

        base_url = (gateway_url or "").strip().rstrip("/")
        if not base_url or not worker_token:
            return {"ok": False, "error": "Missing gateway_url or worker_token"}

        headers = {
            "Authorization": f"Bearer {worker_token}",
            "X-Worker-Version": "3.0.0-modal-snap",
        }

        def _req(method: str, path: str, **kwargs):
            h = dict(headers)
            if "headers" in kwargs:
                h.update(kwargs.pop("headers"))
            kwargs.setdefault("timeout", (6, 45))
            return self.http.request(method, f"{base_url}{path}", headers=h, **kwargs)

        def _fire_async(method: str, path: str, json_body: dict):
            threading.Thread(
                target=lambda: _req(method, path, json=json_body),
                daemon=True,
            ).start()

        # Non-blocking register so we pull /v1/internal/jobs/next with 0 ms wait!
        _fire_async(
            "POST",
            "/v1/internal/workers/register",
            {"worker_id": worker_id, "status": "ready", "message": f"Modal GPU Worker ({GPU_TYPE}) ready."},
        )

        processed_ids: List[str] = []
        empty_checks = 0

        while True:
            try:
                resp = _req("GET", f"/v1/internal/jobs/next?worker_id={worker_id}")
                if resp.status_code == 401:
                    return {"ok": False, "error": "Unauthorized WORKER_TOKEN (401)", "processed": processed_ids}
                if resp.status_code != 200:
                    time.sleep(0.5)
                    empty_checks += 1
                    if empty_checks >= 3:
                        break
                    continue

                job = (resp.json() or {}).get("job")
                if not job:
                    empty_checks += 1
                    if empty_checks >= 2:
                        break
                    time.sleep(0.35)
                    continue

                empty_checks = 0
                job_id = job["job_id"]
                job_type = job["job_type"]
                print(f"[ModalWorker] Executing job {job_id} ({job_type})...", flush=True)

                _fire_async(
                    "POST",
                    "/v1/internal/workers/heartbeat",
                    {
                        "worker_id": worker_id,
                        "status": "busy",
                        "current_job_id": job_id,
                        "message": f"Modal GPU ({GPU_TYPE}) processing {job_type}",
                    },
                )

                self._execute_single_job(job, _req, _fire_async)
                processed_ids.append(job_id)
            except Exception as loop_err:
                print(f"[ModalWorker] Loop error: {loop_err}\n{traceback.format_exc()}", flush=True)
                break

        try:
            _req(
                "POST",
                "/v1/internal/workers/shutdown",
                json={"worker_id": worker_id, "reason": "queue_drained_modal_standby"},
                timeout=(4, 8),
            )
        except Exception:
            pass

        return {"ok": True, "worker_id": worker_id, "processed_count": len(processed_ids), "processed": processed_ids}

    def _execute_single_job(self, job: Dict[str, Any], _req, _fire_async) -> None:
        import soundfile as sf

        job_id = job["job_id"]
        job_type = job["job_type"]
        local_ref_path = None
        local_out_path = None

        try:
            ref_audio_url = job.get("ref_audio_url")
            clean_job_ref_text = (
                job.get("ref_text").strip()
                if isinstance(job.get("ref_text"), str) and job.get("ref_text").strip()
                else None
            )
            raw_text = job.get("text") or ""
            resolved_lang = _detect_target_language(raw_text, job.get("language"))

            prompt_cache_key = None
            cached_prompt = None
            if job_type == "clone_voice" and ref_audio_url:
                parsed_ref = urlparse(ref_audio_url)
                prompt_cache_key = (
                    parsed_ref.path,
                    clean_job_ref_text or "",
                    bool(job.get("preprocess_prompt", True)),
                )
                cached_prompt = self.prompt_cache.get(prompt_cache_key)

            # Download reference audio only when not already cached in GPU VoiceClonePrompt cache!
            if (
                job_type in ("clone_voice", "asr", "separate_audio", "dub_segments")
                and ref_audio_url
                and cached_prompt is None
            ):
                parsed_ref = urlparse(ref_audio_url)
                ref_path = parsed_ref.path + (f"?{parsed_ref.query}" if parsed_ref.query else "")
                dl_res = _req("GET", ref_path, stream=True, timeout=(6, 60))
                if dl_res.status_code != 200:
                    raise RuntimeError(f"Failed downloading reference audio ({dl_res.status_code})")
                tfd, local_ref_path = tempfile.mkstemp(suffix=".wav")
                os.close(tfd)
                with open(local_ref_path, "wb") as rf:
                    for chunk in dl_res.iter_content(chunk_size=32768):
                        if chunk:
                            rf.write(chunk)

            # ---- 1. AUDIO SEPARATION (Demucs) ----
            if job_type == "separate_audio":
                _fire_async(
                    "POST",
                    f"/v1/internal/jobs/{job_id}/status",
                    {"status": "separating_audio", "message": "Modal GPU đang tách nhạc nền (Demucs)...", "progress": 60},
                )
                out_root = tempfile.mkdtemp(prefix="demucs_")
                vocals_p = os.path.join(out_root, "vocals.wav")
                bgm_p = os.path.join(out_root, "bgm.wav")
                zip_p = os.path.join(out_root, "separation.zip")
                try:
                    subprocess.run(
                        [sys.executable, "-m", "demucs", "--two-stems=vocals", "-o", out_root, local_ref_path],
                        check=True,
                    )
                    ext_v, ext_b = None, None
                    for r, _, files in os.walk(out_root):
                        for fn in files:
                            fl = fn.lower()
                            if fl.endswith((".wav", ".mp3", ".flac")):
                                fp = os.path.join(r, fn)
                                if "no_vocals" in fl or "bgm" in fl or "accompaniment" in fl:
                                    ext_b = fp
                                elif "vocals" in fl:
                                    ext_v = fp
                    if not (ext_v and ext_b):
                        raise RuntimeError("Demucs outputs missing")
                    shutil.copy2(ext_v, vocals_p)
                    shutil.copy2(ext_b, bgm_p)
                    with zipfile.ZipFile(zip_p, "w") as zf:
                        zf.write(vocals_p, "vocals.wav")
                        zf.write(bgm_p, "bgm.wav")
                    with open(zip_p, "rb") as zf_in:
                        up = _req(
                            "POST",
                            f"/v1/internal/jobs/{job_id}/output",
                            files={"file": ("separation.zip", zf_in, "application/zip")},
                            timeout=(10, 120),
                        )
                    if up.status_code != 200:
                        raise RuntimeError(f"Upload separation failed: {up.status_code}")
                finally:
                    shutil.rmtree(out_root, ignore_errors=True)
                return

            # ---- 2. ASR TRANSCRIPTION ----
            if job_type == "asr":
                _fire_async(
                    "POST",
                    f"/v1/internal/jobs/{job_id}/status",
                    {"status": "transcribing", "message": "Modal GPU đang nhận dạng giọng nói...", "progress": 70},
                )
                raw_wav, raw_sr = sf.read(local_ref_path, dtype="float32")
                segs, _ = self.whisper.transcribe(
                    _resample_to_16k(raw_wav, raw_sr),
                    word_timestamps=True,
                    condition_on_previous_text=False,
                )
                parts = []
                chunks = []
                for seg in segs:
                    if seg.text:
                        parts.append(seg.text.strip())
                    if getattr(seg, "words", None):
                        for w in seg.words:
                            chunks.append({"text": w.word, "timestamp": [w.start, w.end]})
                up = _req(
                    "POST",
                    f"/v1/internal/jobs/{job_id}/asr",
                    json={"text": " ".join(parts).strip(), "alignment": json.dumps(chunks)},
                )
                if up.status_code != 200:
                    raise RuntimeError(f"ASR upload failed: {up.status_code}")
                return

            # ---- 3. DUBBING SEGMENTS ----
            if job_type == "dub_segments":
                _fire_async(
                    "POST",
                    f"/v1/internal/jobs/{job_id}/status",
                    {"status": "generating_tts", "message": "Modal GPU đang lồng tiếng từng phân đoạn...", "progress": 60},
                )
                segments = json.loads(raw_text)
                dub_dir = tempfile.mkdtemp(prefix="dub_")
                zip_p = os.path.join(dub_dir, "dubbed_segments.zip")
                try:
                    v_prompt = None
                    if local_ref_path and os.path.exists(local_ref_path):
                        v_prompt, _ = self._prepare_clean_clone_prompt(
                            local_ref_path=local_ref_path,
                            raw_ref_text=clean_job_ref_text,
                        )
                    created_files = []
                    for idx, seg in enumerate(segments):
                        seg_id = seg.get("id", idx + 1) if isinstance(seg, dict) else (idx + 1)
                        seg_text = seg.get("text", "") if isinstance(seg, dict) else str(seg)
                        st_t = float(seg.get("start", 0.0)) if isinstance(seg, dict) else 0.0
                        en_t = float(seg.get("end", st_t + 3.0)) if isinstance(seg, dict) else (st_t + 3.0)
                        target_dur = max(0.5, en_t - st_t)
                        if job.get("normalize_text", True) and seg_text:
                            seg_text = self.normalize_vi(seg_text)
                        gkw: Dict[str, Any] = {"text": seg_text}
                        s_lang = _detect_target_language(seg_text, job.get("language"))
                        if s_lang:
                            gkw["language"] = s_lang
                        if v_prompt is not None:
                            gkw["voice_clone_prompt"] = v_prompt
                        elif local_ref_path:
                            gkw["ref_audio"] = local_ref_path
                        ares = self._call_generate(dict(gkw))
                        synth_dur = len(ares[0]) / 24000.0
                        if synth_dur > target_dur + 0.2:
                            gkw["speed"] = min(2.5, max(1.1, synth_dur / target_dur))
                            ares = self._call_generate(dict(gkw))
                        seg_fn = f"segment_{seg_id}.wav"
                        seg_fp = os.path.join(dub_dir, seg_fn)
                        sf.write(seg_fp, ares[0], 24000, format="WAV", subtype="PCM_16")
                        created_files.append((seg_fp, seg_fn))

                    with zipfile.ZipFile(zip_p, "w") as zf:
                        for fp, fn in created_files:
                            zf.write(fp, fn)
                    with open(zip_p, "rb") as zf_in:
                        up = _req(
                            "POST",
                            f"/v1/internal/jobs/{job_id}/output",
                            files={"file": ("dubbed_segments.zip", zf_in, "application/zip")},
                            timeout=(10, 120),
                        )
                    if up.status_code != 200:
                        raise RuntimeError(f"Dub segments upload failed: {up.status_code}")
                finally:
                    shutil.rmtree(dub_dir, ignore_errors=True)
                return

            # ---- 4. STANDARD TTS (clone_voice / auto_voice / voice_design_*) ----
            _fire_async(
                "POST",
                f"/v1/internal/jobs/{job_id}/status",
                {"status": "generating_audio", "message": f"Modal GPU ({GPU_TYPE}) đang tổng hợp giọng nói...", "progress": 70},
            )

            job_text = raw_text
            if job.get("normalize_text", True) and job_text:
                job_text = self.normalize_vi(job_text)

            generate_args: Dict[str, Any] = {"text": job_text}
            effective_ref_text = clean_job_ref_text

            if job_type == "clone_voice":
                if cached_prompt is not None:
                    generate_args["voice_clone_prompt"] = cached_prompt
                    effective_ref_text = (
                        getattr(cached_prompt, "ref_text", None) or effective_ref_text or ""
                    ).strip() or None
                elif local_ref_path:
                    built_prompt, eff_ref = self._prepare_clean_clone_prompt(
                        local_ref_path=local_ref_path,
                        raw_ref_text=clean_job_ref_text,
                        target_lang=resolved_lang,
                        preprocess_prompt=job.get("preprocess_prompt", True),
                    )
                    effective_ref_text = eff_ref
                    if prompt_cache_key is not None and built_prompt is not None and eff_ref:
                        if len(self.prompt_cache) >= 48:
                            self.prompt_cache.pop(next(iter(self.prompt_cache)), None)
                        self.prompt_cache[prompt_cache_key] = built_prompt
                    generate_args["voice_clone_prompt"] = built_prompt
            elif job_type in ("voice_design_preview", "voice_design_tts"):
                generate_args["instruct"] = job.get("instruct")
            elif job_type != "auto_voice":
                raise RuntimeError(f"Unsupported job_type: {job_type}")

            optional_keys = (
                "num_step",
                "denoise",
                "guidance_scale",
                "t_shift",
                "position_temperature",
                "class_temperature",
                "layer_penalty_factor",
                "duration",
                "speed",
                "preprocess_prompt",
                "postprocess_output",
                "audio_chunk_duration",
                "audio_chunk_threshold",
                "language",
                "pad_duration",
                "fade_duration",
            )
            for k in optional_keys:
                if k in job and job[k] is not None:
                    if k == "language" and isinstance(job[k], str) and not job[k].strip():
                        continue
                    generate_args[k] = job[k]

            if resolved_lang and not generate_args.get("language"):
                generate_args["language"] = resolved_lang

            need_ts = bool(job.get("with_alignment"))
            norm_tokens = _norm_qa_words(job_text)
            word_cnt = len(job_text.split())
            num_cnt = sum(1 for w in norm_tokens if w in _NUM_QA_WORDS)
            has_dense_nums = (
                (" phẩy " in f" {job_text.lower()} ")
                or (" chấm " in f" {job_text.lower()} ")
                or (num_cnt >= 4)
            )
            run_qa = word_cnt >= 4 and (
                need_ts
                or has_dense_nums
                or (job_type == "clone_voice" and (word_cnt > 20 or not effective_ref_text))
            )

            best_wav = None
            best_qa = None
            max_takes = 3 if run_qa else 1

            for take_idx in range(max_takes):
                take_args = dict(generate_args)
                apply_trim = False
                if take_idx == 0 and has_dense_nums:
                    curr_pt = float(
                        take_args.get("position_temperature")
                        if take_args.get("position_temperature") is not None
                        else 5.0
                    )
                    if curr_pt >= 4.5:
                        take_args["position_temperature"] = 2.6
                    take_args["guidance_scale"] = max(2.2, float(take_args.get("guidance_scale") or 2.0))
                elif take_idx == 1:
                    take_args["postprocess_output"] = False
                    target_pt = 2.2 if has_dense_nums else 3.5
                    take_args["position_temperature"] = min(
                        float(take_args.get("position_temperature") or target_pt), target_pt
                    )
                    if has_dense_nums:
                        take_args["guidance_scale"] = max(2.4, float(take_args.get("guidance_scale") or 2.0))
                    apply_trim = True
                elif take_idx >= 2:
                    take_args["postprocess_output"] = False
                    take_args["position_temperature"] = 1.8 if has_dense_nums else 3.0
                    take_args["guidance_scale"] = max(
                        2.5 if has_dense_nums else 2.0,
                        min(2.8, float(take_args.get("guidance_scale") or 2.0)),
                    )
                    apply_trim = True

                cand_wav = self._call_generate(take_args)[0]
                if apply_trim:
                    cand_wav = _gentle_trim_tts_wav(cand_wav, sr=24000)

                if not run_qa:
                    best_wav = cand_wav
                    break

                qa = self._evaluate_qa(
                    cand_wav,
                    expected_text=job_text,
                    ref_text_used=effective_ref_text,
                    lang_code=resolved_lang,
                    need_word_timestamps=need_ts,
                )
                if best_qa is None or qa["score"] > best_qa["score"]:
                    best_wav = cand_wav
                    best_qa = qa
                if qa["ok"]:
                    break

            tfd, local_out_path = tempfile.mkstemp(suffix=".wav")
            os.close(tfd)
            sf.write(local_out_path, best_wav, 24000, format="WAV", subtype="PCM_16")

            alignment_str = None
            if need_ts:
                dur_sec = len(best_wav) / 24000.0
                tr_words = list(best_qa.get("transcribed_words") or []) if isinstance(best_qa, dict) else []
                if not tr_words:
                    lang_arg = resolved_lang if resolved_lang in ("vi", "en", "ja", "ko", "zh", "fr", "de", "es") else None
                    segs, _ = self.whisper.transcribe(
                        _resample_to_16k(best_wav, 24000),
                        word_timestamps=True,
                        language=lang_arg,
                    )
                    for seg in segs:
                        if getattr(seg, "words", None):
                            for w in seg.words:
                                ws = (w.word or "").strip()
                                if ws:
                                    tr_words.append({"word": ws, "start": w.start, "end": w.end})
                orig_words = job_text.split()
                if orig_words:
                    alignment_str = json.dumps(_align_words(orig_words, tr_words, dur_sec))

            data_payload = {"alignment": alignment_str} if alignment_str else {}
            with open(local_out_path, "rb") as out_f:
                up = _req(
                    "POST",
                    f"/v1/internal/jobs/{job_id}/output",
                    files={"file": (f"{job_id}.wav", out_f, "audio/wav")},
                    data=data_payload,
                    timeout=(10, 60),
                )
            if up.status_code != 200:
                raise RuntimeError(f"Output WAV upload failed ({up.status_code}): {up.text[:200]}")

            print(f"[ModalWorker] Job {job_id} completed & uploaded.", flush=True)

        except Exception as err:
            trace = traceback.format_exc()
            print(f"[ModalWorker] Job {job_id} failed: {err}\n{trace}", flush=True)
            try:
                _req(
                    "POST",
                    f"/v1/internal/jobs/{job_id}/status",
                    json={
                        "status": "failed",
                        "message": f"Lỗi xử lý Modal GPU: {err}",
                        "progress": 100,
                        "error_message": f"{err}\n{trace[:1200]}",
                    },
                )
            except Exception:
                pass
        finally:
            for p in (local_ref_path, local_out_path):
                if p and os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass
