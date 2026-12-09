"""Bundle compact 16 kHz real VaaniSetu WAV speech samples for instant Web/Mobile demo playback."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

ROOT_DIR = Path(__file__).resolve().parents[1]
DEMO_AUDIO_DIR = ROOT_DIR / "app_mobile_web" / "assets" / "demo_audio"

DEMO_CARD_SPECS: tuple[dict[str, str], ...] = (
    {
        "src_rel": "benchmarks/phase2_samples/ws_hi_to_ta.wav",
        "dst_name": "demo_hi_to_ta.wav",
        "route_title": "Kanpur → Madurai",
        "src_lang": "Hindi",
        "src_text": "स्थानीय कला रूप या शिल्प होशंगाबाद ज़िले के लिए एक",
        "tgt_lang": "Tamil",
        "tgt_text": "ஹோஷங்காபாத் மாவட்டத்திற்கான உள்ளூர் கலை வடிவம் அல்லது கைவினை",
        "verified_badge": "Real AI Audio · 16 kHz · CER 0.0",
    },
    {
        "src_rel": "benchmarks/phase2_samples/ws_te_to_mr.wav",
        "dst_name": "demo_te_to_mr.wav",
        "route_title": "Hyderabad → Pune",
        "src_lang": "Telugu",
        "src_text": "అమెరికా ఇంగ్లాండ్ ఇండియా రష్యా జపాన్",
        "tgt_lang": "Marathi",
        "tgt_text": "अमेरिका इंग्लंड भारत रशिया जपान",
        "verified_badge": "Real AI Audio · 16 kHz · CER 0.0",
    },
    {
        "src_rel": "benchmarks/phase3_samples/mithi_hi_charvi.wav",
        "dst_name": "demo_ta_to_hi.wav",
        "route_title": "Chennai → Kanpur",
        "src_lang": "Tamil",
        "src_text": "வணக்கம், இன்று வானிலை மிகவும் நன்றாக உள்ளது.",
        "tgt_lang": "Hindi",
        "tgt_text": "नमस्ते, आज मौसम बहुत सुहावना है।",
        "verified_badge": "Real AI Audio · 16 kHz · Vaani-Voice™ HD",
    },
)

DEMO_SOURCES: list[tuple[Path, str]] = [
    (ROOT_DIR / spec["src_rel"], spec["dst_name"]) for spec in DEMO_CARD_SPECS
]

TARGET_SAMPLE_RATE = 16000
MAX_DURATION_SEC = 5.5


def _resample_and_trim_wav(src_path: Path, dst_path: Path) -> tuple[float, int]:
    with wave.open(str(src_path), "rb") as w:
        n_channels = w.getnchannels()
        sampwidth = w.getsampwidth()
        src_rate = w.getframerate()
        raw = w.readframes(w.getnframes())

    if sampwidth != 2:
        raise ValueError(f"Expected 16-bit PCM WAV in {src_path}, got width={sampwidth}")

    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32)
    if n_channels > 1:
        samples = samples.reshape(-1, n_channels).mean(axis=1)

    max_src_samples = int(src_rate * MAX_DURATION_SEC)
    if samples.size > max_src_samples:
        samples = samples[:max_src_samples]
        fade_len = min(800, samples.size)
        samples[-fade_len:] *= np.linspace(1.0, 0.0, fade_len, dtype=np.float32)

    if src_rate != TARGET_SAMPLE_RATE and samples.size > 1:
        dur = samples.size / src_rate
        out_count = max(1, round(dur * TARGET_SAMPLE_RATE))
        src_x = np.linspace(0.0, dur, samples.size, endpoint=False)
        dst_x = np.linspace(0.0, dur, out_count, endpoint=False)
        samples = np.interp(dst_x, src_x, samples)

    pcm16 = np.clip(np.round(samples), -32768, 32767).astype("<i2")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dst_path), "wb") as out_w:
        out_w.setnchannels(1)
        out_w.setsampwidth(2)
        out_w.setframerate(TARGET_SAMPLE_RATE)
        out_w.writeframes(pcm16.tobytes())

    return round(pcm16.size / TARGET_SAMPLE_RATE, 2), dst_path.stat().st_size


def prepare_all_demo_clips() -> dict[str, tuple[float, int]]:
    results: dict[str, tuple[float, int]] = {}
    for src, dst_name in DEMO_SOURCES:
        if not src.is_file():
            raise FileNotFoundError(f"Missing verified sample WAV: {src}")
        results[dst_name] = _resample_and_trim_wav(src, DEMO_AUDIO_DIR / dst_name)
    return results


def main() -> None:
    clips = prepare_all_demo_clips()
    total_kb = sum(size for _, size in clips.values()) / 1024.0
    print(f"Prepared {len(clips)} demo audio WAV clips (total {total_kb:.1f} KB):")
    for name, (dur, size) in clips.items():
        print(f"  {name}: {dur:.2f}s, {size} bytes")


if __name__ == "__main__":
    main()
