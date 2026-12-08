"""In-memory audio ingestion, magic-byte validation, and WAV encoding utilities.

Enforces the Zero-Storage Privacy Guarantee: all uploaded voice notes
(.wav, .ogg/.opus, .mp3, .m4a, .webm, .flac) are validated, decoded to mono
16 kHz PCM16, and encoded back to 24 kHz WAV strictly inside RAM buffers.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import wave
from dataclasses import dataclass

import numpy as np

MAX_AUDIO_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MiB
MAX_AUDIO_DURATION_SEC = 120.0
MAX_AUDIO_CHANNELS = 16
MIN_AUDIO_SAMPLE_RATE = 1000
MAX_AUDIO_SAMPLE_RATE = 384000
TARGET_ASR_SAMPLE_RATE = 16000
MAX_DECODED_AUDIO_PCM_BYTES = int((MAX_AUDIO_DURATION_SEC + 2.0) * TARGET_ASR_SAMPLE_RATE * 2)

_DISALLOWED_NON_AUDIO_PREFIXES = (
    b"%PDF-",
    b"<!DOCTYPE",
    b"<html",
    b"{\"",
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"MZ",
    b"\x7fELF",
    b"PK\x03\x04",
)


class AudioIngestError(ValueError):
    """Structured error carrying the intended HTTP status code."""

    def __init__(self, detail: str, *, status_code: int = 415) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class DecodedAudioClip:
    """In-memory normalized mono 16 kHz PCM16 clip ready for ASR."""

    pcm16_bytes: bytes
    sample_rate: int
    duration_sec: float
    detected_container: str


def detect_audio_container(raw_bytes: bytes) -> str:
    """Identify supported audio containers strictly by magic bytes."""
    if len(raw_bytes) < 4:
        raise AudioIngestError(
            "Payload too small to be a valid audio file.", status_code=415
        )
    for blocked in _DISALLOWED_NON_AUDIO_PREFIXES:
        if raw_bytes.startswith(blocked):
            raise AudioIngestError(
                "Unsupported media type: expected audio (.wav, .ogg, .mp3, .m4a, .webm, .flac).",
                status_code=415,
            )

    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WAVE":
        return "wav"
    if raw_bytes[:4] == b"OggS":
        return "ogg"
    if raw_bytes[:4] == b"fLaC":
        return "flac"
    if raw_bytes[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if len(raw_bytes) >= 12 and raw_bytes[4:8] == b"ftyp":
        major = raw_bytes[8:12]
        if major in {b"M4A ", b"mp42", b"isom", b"iso2", b"3gp4", b"3gp5", b"M4B "}:
            return "m4a"
        # Some mobile encoders write generic ISO base media headers for audio-only m4a.
        return "m4a"
    if raw_bytes[:3] == b"ID3":
        return "mp3"
    if raw_bytes[0] == 0xFF and (raw_bytes[1] & 0xE0) == 0xE0:
        # MPEG Audio sync or ADTS AAC sync.
        if (raw_bytes[1] & 0xF6) == 0xF0:
            return "aac"
        return "mp3"

    raise AudioIngestError(
        "Unsupported media type: unrecognized audio container header.",
        status_code=415,
    )


def _resample_float_mono(
    samples: np.ndarray, src_rate: int, dst_rate: int = TARGET_ASR_SAMPLE_RATE
) -> bytes:
    if samples.size == 0:
        return b""
    if src_rate < MIN_AUDIO_SAMPLE_RATE or src_rate > MAX_AUDIO_SAMPLE_RATE:
        raise AudioIngestError(
            "Audio sample rate outside safe decoding bounds (1 kHz–384 kHz).",
            status_code=422,
        )
    mono = samples.astype(np.float32, copy=False)
    n_src = int(mono.shape[0])
    max_src_samples = int((MAX_AUDIO_DURATION_SEC + 2.0) * MAX_AUDIO_SAMPLE_RATE)
    if n_src > max_src_samples:
        raise AudioIngestError(
            "Audio stream exceeds maximum decoded duration safety limit.",
            status_code=413,
        )
    if src_rate != dst_rate:
        n_dst = max(1, round(n_src * (dst_rate / float(src_rate))))
        max_dst_samples = int((MAX_AUDIO_DURATION_SEC + 2.0) * dst_rate)
        if n_dst > max_dst_samples:
            raise AudioIngestError(
                "Audio stream exceeds maximum decoded duration safety limit.",
                status_code=413,
            )
        x_old = np.linspace(0.0, 1.0, num=n_src, endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=n_dst, endpoint=False)
        mono = np.interp(x_new, x_old, mono).astype(np.float32, copy=False)
    clipped = np.clip(mono * 32767.0, -32768.0, 32767.0).astype("<i2")
    return clipped.tobytes()


def _decode_wav_stdlib(raw_bytes: bytes) -> bytes:
    max_frames_limit = 0
    with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        nframes = wf.getnframes()

        if (
            channels < 1
            or channels > MAX_AUDIO_CHANNELS
            or framerate < MIN_AUDIO_SAMPLE_RATE
            or framerate > MAX_AUDIO_SAMPLE_RATE
        ):
            raise AudioIngestError("Corrupt or unsafe WAV stream metadata.", status_code=422)
        if sampwidth not in {1, 2, 4}:
            raise AudioIngestError(
                f"Unsupported WAV sample width: {sampwidth * 8}-bit.", status_code=422
            )

        max_frames_limit = int((MAX_AUDIO_DURATION_SEC + 2.0) * framerate)
        if nframes < 0 or nframes > max_frames_limit:
            raise AudioIngestError(
                "WAV stream exceeds maximum duration safety limit.", status_code=413
            )
        expected_pcm_bytes = nframes * channels * sampwidth
        if expected_pcm_bytes > max(len(raw_bytes) * 4, MAX_AUDIO_UPLOAD_BYTES):
            raise AudioIngestError("Corrupt WAV stream length header.", status_code=422)
        raw_pcm = wf.readframes(min(nframes, max_frames_limit))

    if sampwidth == 1:
        arr = (np.frombuffer(raw_pcm, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sampwidth == 2:
        arr = np.frombuffer(raw_pcm, dtype="<i2").astype(np.float32) / 32768.0
    elif sampwidth == 4:
        arr = np.frombuffer(raw_pcm, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise AudioIngestError(
            f"Unsupported WAV sample width: {sampwidth * 8}-bit.", status_code=422
        )

    if channels > 1:
        usable = (arr.size // channels) * channels
        arr = arr[:usable].reshape(-1, channels).mean(axis=1)
    return _resample_float_mono(arr, framerate, TARGET_ASR_SAMPLE_RATE)


def _decode_soundfile(raw_bytes: bytes) -> bytes:
    import soundfile as sf

    info = sf.info(io.BytesIO(raw_bytes))
    if (
        info.channels < 1
        or info.channels > MAX_AUDIO_CHANNELS
        or info.samplerate < MIN_AUDIO_SAMPLE_RATE
        or info.samplerate > MAX_AUDIO_SAMPLE_RATE
    ):
        raise AudioIngestError("Unsafe audio container stream metadata.", status_code=422)
    if info.duration > (MAX_AUDIO_DURATION_SEC + 2.0) or (
        info.frames > 0 and info.frames > int((MAX_AUDIO_DURATION_SEC + 2.0) * info.samplerate)
    ):
        raise AudioIngestError(
            "Audio stream exceeds maximum duration safety limit.", status_code=413
        )

    data, samplerate = sf.read(
        io.BytesIO(raw_bytes),
        frames=int((MAX_AUDIO_DURATION_SEC + 2.0) * info.samplerate),
        dtype="float32",
        always_2d=True,
    )
    mono = data.mean(axis=1)
    return _resample_float_mono(mono, int(samplerate), TARGET_ASR_SAMPLE_RATE)


def _decode_ffmpeg_pipe(raw_bytes: bytes, container: str) -> bytes:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise AudioIngestError(
            f"ffmpeg is required to decode in-memory .{container} streams.",
            status_code=422,
        )

    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        "pipe:0",
        "-vn",
        "-t",
        f"{MAX_AUDIO_DURATION_SEC + 1.0:.1f}",
        "-ac",
        "1",
        "-ar",
        str(TARGET_ASR_SAMPLE_RATE),
        "-f",
        "s16le",
        "-acodec",
        "pcm_s16le",
        "pipe:1",
    ]
    kwargs: dict[str, object] = {
        "input": raw_bytes,
        "capture_output": True,
        "timeout": 20.0,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

    proc = subprocess.run(cmd, check=False, **kwargs)  # noqa: S603
    if proc.returncode != 0 or not proc.stdout:
        stderr = proc.stderr.decode("utf-8", errors="ignore").strip()[:200]
        raise AudioIngestError(
            f"Failed to decode .{container} audio in RAM: {stderr or 'invalid stream'}",
            status_code=422,
        )
    if len(proc.stdout) > MAX_DECODED_AUDIO_PCM_BYTES:
        raise AudioIngestError(
            "Decoded audio stream exceeds maximum RAM duration limit.",
            status_code=413,
        )
    return proc.stdout


def decode_audio_bytes_to_pcm16(
    raw_bytes: bytes,
    *,
    content_type: str | None = None,
    filename: str | None = None,
) -> DecodedAudioClip:
    """Validate and decode audio bytes strictly in RAM to 16 kHz mono PCM16."""
    if not raw_bytes:
        raise AudioIngestError("Uploaded audio file is empty.", status_code=400)
    if len(raw_bytes) > MAX_AUDIO_UPLOAD_BYTES:
        raise AudioIngestError(
            f"Audio file exceeds {MAX_AUDIO_UPLOAD_BYTES // (1024 * 1024)} MiB limit.",
            status_code=413,
        )

    if content_type:
        ct = content_type.split(";", 1)[0].strip().lower()
        if ct and not (
            ct.startswith("audio/")
            or ct in {"application/octet-stream", "video/webm", "application/ogg"}
        ):
            raise AudioIngestError(
                f"Unsupported Content-Type '{ct}': expected an audio MIME type.",
                status_code=415,
            )

    if filename:
        ext = os.path.splitext(filename.strip().lower())[1]
        if ext in {
            ".txt",
            ".md",
            ".pdf",
            ".png",
            ".jpg",
            ".jpeg",
            ".json",
            ".csv",
            ".exe",
            ".html",
        }:
            raise AudioIngestError(
                f"Unsupported file extension '{ext}': expected an audio file.",
                status_code=415,
            )

    container = detect_audio_container(raw_bytes)
    pcm16_bytes = b""

    if container == "wav":
        try:
            pcm16_bytes = _decode_wav_stdlib(raw_bytes)
        except wave.Error:
            pcm16_bytes = b""

    if not pcm16_bytes and container in {"wav", "ogg", "flac"}:
        try:
            pcm16_bytes = _decode_soundfile(raw_bytes)
        except (ImportError, OSError, RuntimeError, ValueError):
            pcm16_bytes = b""

    if not pcm16_bytes:
        pcm16_bytes = _decode_ffmpeg_pipe(raw_bytes, container)

    # Align to 2-byte PCM16 frame boundary.
    usable_len = len(pcm16_bytes) - (len(pcm16_bytes) % 2)
    pcm16_bytes = pcm16_bytes[:usable_len]
    duration_sec = (len(pcm16_bytes) / 2.0) / float(TARGET_ASR_SAMPLE_RATE)

    if duration_sec < 0.05:
        raise AudioIngestError(
            "Audio clip contains less than 50ms of valid audio.", status_code=400
        )
    if duration_sec > MAX_AUDIO_DURATION_SEC:
        raise AudioIngestError(
            f"Audio duration ({duration_sec:.1f}s) exceeds {int(MAX_AUDIO_DURATION_SEC)}s cap.",
            status_code=413,
        )

    return DecodedAudioClip(
        pcm16_bytes=pcm16_bytes,
        sample_rate=TARGET_ASR_SAMPLE_RATE,
        duration_sec=round(duration_sec, 3),
        detected_container=container,
    )


def encode_pcm16_to_wav_bytes(pcm16_bytes: bytes, sample_rate: int = 24000) -> bytes:
    """Wrap mono PCM16 bytes in a standard RIFF WAV container strictly in RAM."""
    usable_len = len(pcm16_bytes) - (len(pcm16_bytes) % 2)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16_bytes[:usable_len])
    return buf.getvalue()
