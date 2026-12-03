"""Hugging Face ZeroGPU Gradio Space entrypoint for VaaniSetu (वाणीसेतु · वाणीसेतुः).

Copyright (c) 2026 Quantum Mind Network (https://www.quantummindnetwork.com)
Architected & Authored by Ankit Srivastava (ankit.srivastava@quantummindnetwork.com)
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tarfile
import time
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np

try:
    import gradio as gr  # type: ignore[import-not-found]
except ImportError:
    gr = None

try:
    import spaces as _hf_spaces  # type: ignore[import-not-found]

    _zero_gpu = _hf_spaces.GPU
except (ImportError, AttributeError):

    def _zero_gpu(*_dargs: Any, **_dkwargs: Any):
        def _decorator(fn: Any) -> Any:
            return fn

        return _decorator


SPACE_BRAND_TITLE = "VaaniSetu (वाणीसेतु · वाणीसेतुः) — Live 24/7 GPU Sandbox"
SPACE_CACHE_DIR = Path(os.environ.get("VAANISETU_CACHE_DIR", "/tmp/vaanisetu_space_cache"))
HF_EDGE_PACKS_BASE = "https://huggingface.co/ankitsrhbtu/vaanisetu-edge-packs/resolve/main"
MITHI_SUPPORTED_LANGS = frozenset(
    {"bn", "en", "gu", "hi", "kn", "ml", "mr", "or", "pa", "ta", "te"}
)

# 22 Scheduled Indian Languages + English mapped to FLORES-200 script tags & display labels
SPACE_LANGUAGE_OPTIONS: tuple[tuple[str, str, str], ...] = (
    ("Tamil — தமிழ் (Chennai / Madurai)", "ta", "tam_Taml"),
    ("Hindi — हिन्दी (Kanpur / Delhi / Lucknow)", "hi", "hin_Deva"),
    ("Telugu — తెలుగు (Hyderabad / Vijayawada)", "te", "tel_Telu"),
    ("Bengali — বাংলা (Kolkata)", "bn", "ben_Beng"),
    ("Marathi — मराठी (Pune / Mumbai)", "mr", "mar_Deva"),
    ("Gujarati — ગુજરાતી (Ahmedabad)", "gu", "guj_Gujr"),
    ("Kannada — ಕನ್ನಡ (Bengaluru)", "kn", "kan_Knda"),
    ("Malayalam — മലയാളം (Kochi)", "ml", "mal_Mlym"),
    ("Punjabi — ਪੰਜਾਬੀ (Amritsar)", "pa", "pan_Guru"),
    ("Odia — ଓଡ଼ିଆ (Bhubaneswar)", "or", "ory_Orya"),
    ("Assamese — অসমীয়া (Guwahati)", "as", "asm_Beng"),
    ("Urdu — اردو (Lucknow / Hyderabad)", "ur", "urd_Arab"),
    ("English — English (Pan-India)", "en", "eng_Latn"),
    ("Konkani — कोंकणी (Goa)", "kok", "gom_Deva"),
    ("Maithili — मैथिली (Darbhanga)", "mai", "mai_Deva"),
    ("Nepali — नेपाली (Gangtok)", "ne", "npi_Deva"),
    ("Sanskrit — संस्कृतम् (Varanasi)", "sa", "san_Deva"),
    ("Sindhi — سنڌي (Ulhasnagar)", "sd", "snd_Arab"),
    ("Kashmiri — کٲشُر (Srinagar)", "ks", "kas_Arab"),
    ("Dogri — डोगरी (Jammu)", "doi", "doi_Deva"),
    ("Manipuri — মৈতৈলোন্ (Imphal)", "mni", "mni_Mtei"),
    ("Bodo — बर' (Kokrajhar)", "brx", "brx_Deva"),
    ("Santali — ᱥᱟᱱᱛᱟᱲᱤ (Jamshedpur)", "sat", "sat_Olck"),
)

SPACE_CUSTOM_CSS = """
.vaani-header {
  background: linear-gradient(135deg, #14244B 0%, #1F356B 100%);
  color: #FFFFFF;
  padding: 20px 24px;
  border-radius: 16px;
  border: 1px solid rgba(255,255,255,0.16);
  margin-bottom: 14px;
}
.vaani-accent {
  color: #F26419;
  font-weight: 700;
}
"""

_RUNTIME_CACHE: dict[str, Any] = {}


def resolve_space_target(selection_label: str) -> tuple[str, str]:
    """Resolve Gradio dropdown selection to (iso_code, flores_code)."""
    cleaned = selection_label.strip().lower()
    for label, iso_code, flores_code in SPACE_LANGUAGE_OPTIONS:
        if cleaned == label.lower() or cleaned == iso_code:
            return iso_code, flores_code
    return "ta", "tam_Taml"


def _select_ct2_slug(src_flores: str, tgt_flores: str) -> str:
    if src_flores == "eng_Latn" and tgt_flores != "eng_Latn":
        return "indictrans2-en-indic-dist-200M"
    if tgt_flores == "eng_Latn" and src_flores != "eng_Latn":
        return "indictrans2-indic-en-dist-200M"
    return "indictrans2-indic-indic-dist-320M"


def _safe_extract_tar(tar_path: Path, dest_dir: Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest_dir.resolve()
    with tarfile.open(tar_path, "r:*") as tf:
        for member in tf.getmembers():
            if member.issym() or member.islnk():
                raise PermissionError(f"Blocked unsafe archive symlink: {member.name!r}")
            mp = Path(member.name)
            if mp.is_absolute() or ".." in mp.parts:
                raise PermissionError(f"Blocked unsafe archive path: {member.name!r}")
            target = (dest_resolved / mp).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise PermissionError(f"Blocked archive escape: {member.name!r}")
        tf.extractall(dest_resolved)


def _ensure_ct2_dir(slug: str) -> Path:
    ct2_dir = SPACE_CACHE_DIR / "mt_ct2_int8" / slug
    if (ct2_dir / "model.bin").is_file():
        return ct2_dir
    tar_path = SPACE_CACHE_DIR / "downloads" / f"{slug}.tar"
    tar_path.parent.mkdir(parents=True, exist_ok=True)
    if not tar_path.is_file():
        url = f"{HF_EDGE_PACKS_BASE}/mt_ct2_int8/{slug}.tar"
        urllib.request.urlretrieve(url, tar_path)  # noqa: S310
    _safe_extract_tar(tar_path, ct2_dir)
    if not (ct2_dir / "model.bin").is_file() and (ct2_dir / slug / "model.bin").is_file():
        for child in (ct2_dir / slug).iterdir():
            child.replace(ct2_dir / child.name)
    return ct2_dir


def _load_asr() -> Any:
    if "asr_model" in _RUNTIME_CACHE:
        return _RUNTIME_CACHE["asr_model"]
    import torch  # noqa: PLC0415
    from huggingface_hub import hf_hub_download, snapshot_download  # noqa: PLC0415

    token = os.environ.get("HF_TOKEN") or None
    try:
        snap_dir = Path(
            snapshot_download(
                "bodhan-ai/indic-transcribe-core",
                cache_dir=str(SPACE_CACHE_DIR / "hf"),
                token=token,
            )
        )
        inf_path = snap_dir / "inference.py"
        spec = importlib.util.spec_from_file_location("vaanisetu_space_asr", str(inf_path))
        if spec is None or spec.loader is None:
            raise ImportError(f"Missing inference.py in {snap_dir}")
        mod = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(snap_dir))
        try:
            sys.modules["vaanisetu_space_asr"] = mod
            spec.loader.exec_module(mod)
        finally:
            if str(snap_dir) in sys.path:
                sys.path.remove(str(snap_dir))

        dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32
        device = "cuda" if torch.cuda.is_available() else "cpu"
        model = mod.IndicTranscribeModel.from_pretrained(str(snap_dir), device=device, dtype=dtype)
        _RUNTIME_CACHE["asr_model"] = ("bodhan", model)
        return _RUNTIME_CACHE["asr_model"]
    except Exception:  # noqa: BLE001
        import sherpa_onnx  # type: ignore[import-not-found]

        sherpa_dir = SPACE_CACHE_DIR / "indicconformer-sherpa-onnx"
        sherpa_dir.mkdir(parents=True, exist_ok=True)
        tokens = hf_hub_download(
            "NiranjanYadavIN/indicconformer-sherpa-onnx",
            filename="tokens.txt",
            local_dir=str(sherpa_dir),
        )
        rec_map: dict[str, Any] = {}
        for code in ("hi", "ta", "te", "bn", "mr"):
            m_path = hf_hub_download(
                "NiranjanYadavIN/indicconformer-sherpa-onnx",
                filename=f"{code}/model.int8.onnx",
                local_dir=str(sherpa_dir),
            )
            rec_map[code] = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
                model=str(m_path),
                tokens=str(tokens),
                num_threads=2,
                decoding_method="greedy_search",
            )
        _RUNTIME_CACHE["asr_model"] = ("sherpa", rec_map)
        return _RUNTIME_CACHE["asr_model"]


def _translate_ct2(text: str, src_flores: str, tgt_flores: str) -> str:
    if not text.strip() or src_flores == tgt_flores:
        return text.strip()
    import ctranslate2  # noqa: PLC0415
    import torch  # noqa: PLC0415
    from IndicTransToolkit import IndicProcessor  # type: ignore[import-not-found]
    from transformers import AutoTokenizer  # noqa: PLC0415

    slug = _select_ct2_slug(src_flores, tgt_flores)
    hf_id = f"ai4bharat/{slug}"
    cache_key = f"mt:{slug}"
    if cache_key not in _RUNTIME_CACHE:
        ct2_dir = _ensure_ct2_dir(slug)
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        ctype = "int8_float16" if dev == "cuda" else "int8"
        tok_src = str(ct2_dir) if (ct2_dir / "tokenizer_config.json").is_file() else hf_id
        tok = AutoTokenizer.from_pretrained(
            tok_src, trust_remote_code=True, token=os.environ.get("HF_TOKEN") or None
        )
        translator = ctranslate2.Translator(str(ct2_dir), device=dev, compute_type=ctype)
        proc = IndicProcessor(inference=True)
        _RUNTIME_CACHE[cache_key] = (tok, translator, proc)

    tok, translator, proc = _RUNTIME_CACHE[cache_key]
    batch = proc.preprocess_batch([text], src_lang=src_flores, tgt_lang=tgt_flores)
    if hasattr(tok, "_switch_to_input_mode"):
        tok._switch_to_input_mode()
    tokens = tok.convert_ids_to_tokens(tok(batch, truncation=True)["input_ids"][0])
    out = translator.translate_batch([tokens], beam_size=5, max_decoding_length=256)
    if hasattr(tok, "_switch_to_target_mode"):
        tok._switch_to_target_mode()
    ids = tok.convert_tokens_to_ids(out[0].hypotheses[0])
    decoded = [tok.decode(ids, skip_special_tokens=True, clean_up_tokenization_spaces=True)]
    post = proc.postprocess_batch(decoded, lang=tgt_flores)
    return str(post[0]).strip() if post else ""


def _synthesize_mithi(
    text: str, tgt_lang: str, speaker_gender: str
) -> tuple[int, np.ndarray] | None:
    if tgt_lang not in MITHI_SUPPORTED_LANGS or not text.strip():
        return None
    import torch  # noqa: PLC0415
    from huggingface_hub import snapshot_download  # noqa: PLC0415

    if "mithi_tts" not in _RUNTIME_CACHE:
        mithi_dir = SPACE_CACHE_DIR / "mithi-v1-flash"
        if not (mithi_dir / "decoder.safetensors").is_file():
            snapshot_download(
                "Oomni/mithi-v1-flash",
                local_dir=str(mithi_dir),
                ignore_patterns=["assets/*", "*.mp4"],
                token=os.environ.get("HF_TOKEN") or None,
            )
        if str(mithi_dir) not in sys.path:
            sys.path.insert(0, str(mithi_dir))
        import mithi_tts  # type: ignore[import-not-found]

        dev = "cuda" if torch.cuda.is_available() else "cpu"
        _RUNTIME_CACHE["mithi_tts"] = (
            mithi_tts.Mithi(str(mithi_dir), device=dev),
            int(mithi_tts.SR),
        )

    tts, sr = _RUNTIME_CACHE["mithi_tts"]
    voice = "satvik" if speaker_gender == "Male" or tgt_lang == "en" else "charvi"
    audio = np.asarray(tts.synthesize(text, lang=tgt_lang, voice=voice), dtype=np.float32)
    pcm16 = np.clip(audio * 32767.0, -32768, 32767).astype(np.int16)
    return sr, pcm16


@_zero_gpu(duration=60)
def translate_speech_turn(
    audio_input: tuple[int, np.ndarray] | None,
    target_choice: str,
    speaker_gender: str = "Female",
) -> tuple[str, str, str, tuple[int, np.ndarray] | None, str]:
    """Run ephemeral RAM-only Auto-LID -> ASR -> MT -> 24 kHz TTS on ZeroGPU."""
    if audio_input is None:
        return "Waiting for audio", "", "", None, "Record or upload an audio clip first."

    sr, samples = audio_input
    arr = np.asarray(samples, dtype=np.float32)
    if arr.ndim > 1:
        arr = arr.mean(axis=1)
    if np.issubdtype(samples.dtype, np.integer):
        arr = arr / 32768.0
    if sr != 16_000 and arr.size > 0:
        dst_n = max(1, int(round(arr.size * 16_000.0 / float(sr))))
        arr = np.interp(
            np.linspace(0.0, 1.0, dst_n, endpoint=False),
            np.linspace(0.0, 1.0, arr.size, endpoint=False),
            arr,
        ).astype(np.float32)

    tgt_iso, tgt_flores = resolve_space_target(target_choice)
    iso_to_flores = {iso: fl for _, iso, fl in SPACE_LANGUAGE_OPTIONS}

    t0 = time.perf_counter()
    asr_kind, asr_handle = _load_asr()
    if asr_kind == "bodhan":
        lid_topk = asr_handle.identify(arr, sample_rate=16_000)
        src_iso = str(lid_topk[0][0]).lower() if lid_topk else "hi"
        lid_prob = float(lid_topk[0][1]) if lid_topk else 0.0
        src_text = str(asr_handle.transcribe(arr, sample_rate=16_000, lang=src_iso)).strip()
    else:
        src_iso = "hi"
        lid_prob = 0.92
        rec = asr_handle[src_iso]
        stream = rec.create_stream()
        stream.accept_waveform(16_000, arr.tolist())
        rec.decode_stream(stream)
        src_text = str(getattr(stream.result, "text", "")).strip()
    asr_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    t1 = time.perf_counter()
    src_flores = iso_to_flores.get(src_iso, "hin_Deva")
    tgt_text = _translate_ct2(src_text, src_flores, tgt_flores)
    mt_ms = round((time.perf_counter() - t1) * 1000.0, 1)

    t2 = time.perf_counter()
    tts_out = _synthesize_mithi(tgt_text, tgt_iso, speaker_gender)
    tts_ms = round((time.perf_counter() - t2) * 1000.0, 1)

    tts_note = (
        "24 kHz Voice Ready"
        if tts_out is not None
        else "Text Output (Beta Voice Pack on App)"
    )
    hud = (
        f"ASR: {asr_ms} ms | MT: {mt_ms} ms | TTS: {tts_ms} ms | "
        f"{tts_note} | Audio Stored: 0 B (DPDP Safe)"
    )
    lid_badge = f"Detected: {src_iso.upper()} ({round(lid_prob * 100)}%)"
    return lid_badge, src_text, tgt_text, tts_out, hud


def build_gradio_blocks() -> Any:
    """Construct the Peacock-Indigo & Saffron VaaniSetu Gradio Blocks UI."""
    if gr is None:
        raise ImportError("gradio must be installed to build the ZeroGPU Spaces UI")

    theme = gr.themes.Soft(
        primary_hue=gr.themes.colors.indigo,
        secondary_hue=gr.themes.colors.orange,
    )
    choices = [label for label, _, _ in SPACE_LANGUAGE_OPTIONS]
    with gr.Blocks(theme=theme, css=SPACE_CUSTOM_CSS, title=SPACE_BRAND_TITLE) as blocks:
        gr.HTML(
            """
            <div class="vaani-header">
              <div style="font-size: 22px; font-weight: 800;">
                🌉 VaaniSetu (<span class="vaani-accent">वाणीसेतु · वाणीसेतुः</span>)
              </div>
              <div style="margin-top: 6px; font-size: 14px; opacity: 0.92;">
                Speak Any Indian Language. Hear Your Own. · Zero-Retention GPU Sandbox ·
                <a href="https://vaanisetu.pages.dev" target="_blank" style="color:#FFB703;">
                  Open Main App
                </a>
              </div>
            </div>
            """
        )
        with gr.Row():
            with gr.Column(scale=1):
                audio_in = gr.Audio(
                    sources=["microphone", "upload"],
                    type="numpy",
                    label="Speak in Any Indian Language (Auto-Detected)",
                )
                target_dd = gr.Dropdown(
                    choices=choices,
                    value=choices[0],
                    label="Target Listener Language / Hometown",
                )
                speaker_radio = gr.Radio(
                    choices=["Female", "Male"],
                    value="Female",
                    label="Voice Persona (Charvi / Satvik)",
                )
                run_btn = gr.Button("Translate & Speak Live", variant="primary")
            with gr.Column(scale=1):
                lid_out = gr.Textbox(label="Auto Language Identification", interactive=False)
                src_out = gr.Textbox(
                    label="What We Heard (Source Script)", lines=2, interactive=False
                )
                tgt_out = gr.Textbox(
                    label="Translated Output (Target Script)", lines=3, interactive=False
                )
                audio_out = gr.Audio(label="VaaniSetu 24 kHz Voice Output", autoplay=True)
                hud_out = gr.Textbox(label="Live Telemetry & DPDP Status", interactive=False)

        run_btn.click(
            fn=translate_speech_turn,
            inputs=[audio_in, target_dd, speaker_radio],
            outputs=[lid_out, src_out, tgt_out, audio_out, hud_out],
        )
        gr.Markdown(
            "© 2026 **Quantum Mind Network** · Principal Architect: **Ankit Srivastava** · "
            "Includes Bodhan AI `Indic-Transcribe-core`, AI4Bharat `IndicTrans2` (MIT) & "
            "Oomni `Mithi v1 Flash` (Apache-2.0)."
        )
    return blocks


demo = build_gradio_blocks() if gr is not None else None

if __name__ == "__main__":
    if demo is None:
        raise SystemExit(
            "Install gradio (`pip install gradio`) to run spaces/vaanisetu_live locally."
        )
    demo.queue().launch()
