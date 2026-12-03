from __future__ import annotations

import csv
import os
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from mt_worker import handle_request, select_mt_model_id  # noqa: E402
from run_s2s_benchmark import (  # noqa: E402
    LANGUAGE_SPECS,
    SPEAKER_REGISTRY,
    BenchmarkConfig,
    IsolatedMTStage,
    LanguageSpec,
    S2SBenchmarkRunner,
    build_arg_parser,
    compute_cer,
    compute_wer,
    configure_hf_cache_env,
    extract_audio_payload,
    load_dotenv_file,
    main,
    parse_language_pairs,
    prepare_storage_paths,
    resolve_hf_token,
    resolve_language,
    resolve_speaker,
    validate_lid_gate,
    validate_target_script_gate,
    validate_tts_gate,
    write_wav_pcm16,
)


def test_resolve_language_accepts_name_iso_and_flores() -> None:
    hi_by_name = resolve_language("hindi")
    hi_by_iso = resolve_language("hi")
    hi_by_flores = resolve_language("hin_Deva")

    assert hi_by_name == hi_by_iso == hi_by_flores
    assert isinstance(hi_by_name, LanguageSpec)
    assert hi_by_name.indicvoices_config == "hindi"
    assert hi_by_name.asr_code == "hi"
    assert hi_by_name.flores_code == "hin_Deva"

    ta = resolve_language("ta")
    assert ta.indicvoices_config == "tamil"
    assert ta.flores_code == "tam_Taml"

    kok = resolve_language("gom")
    assert kok.indicvoices_config == "konkani"
    assert kok.asr_code == "kok"
    assert kok.flores_code == "gom_Deva"


def test_resolve_language_rejects_unknown_language() -> None:
    with pytest.raises(ValueError, match="Unsupported language"):
        resolve_language("klingon")


def test_load_dotenv_file_handles_comments_quotes_and_exports(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n"
        "# comment line\n"
        'HF_TOKEN="hf_secret_123"\n'
        "export BHASHASETU_SRC_LANG='hindi'\n"
        "INVALID_LINE_WITHOUT_EQUALS\n"
        "BHASHASETU_TTS_SPEAKER=Amit\n",
        encoding="utf-8",
    )

    parsed = load_dotenv_file(env_file)
    assert parsed == {
        "HF_TOKEN": "hf_secret_123",
        "BHASHASETU_SRC_LANG": "hindi",
        "BHASHASETU_TTS_SPEAKER": "Amit",
    }


def test_resolve_hf_token_precedence_and_placeholder_rejection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("HF_TOKEN=hf_from_dotenv\n", encoding="utf-8")

    monkeypatch.delenv("HF_TOKEN", raising=False)
    assert resolve_hf_token(explicit_token="hf_cli", env_path=env_file) == "hf_cli"

    monkeypatch.setenv("HF_TOKEN", "hf_from_env")
    assert resolve_hf_token(explicit_token=None, env_path=env_file) == "hf_from_env"

    monkeypatch.delenv("HF_TOKEN", raising=False)
    assert resolve_hf_token(explicit_token=None, env_path=env_file) == "hf_from_dotenv"

    # Placeholder value from .env.example must be rejected
    env_file.write_text("HF_TOKEN=hf_replace_with_your_read_token\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="HF_TOKEN"):
        resolve_hf_token(explicit_token=None, env_path=env_file)


def test_configure_hf_cache_env_and_storage_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drive_root = tmp_path / "BhashaSetu_S2S"
    resolved_root, resolved_cache = prepare_storage_paths(
        drive_root=drive_root,
        cache_dir=None,
        mount_drive=False,
    )
    assert resolved_root == drive_root
    assert resolved_cache == drive_root / "hf_cache"

    for key in ("HF_HOME", "HF_HUB_CACHE", "HF_DATASETS_CACHE", "TORCH_HOME"):
        monkeypatch.delenv(key, raising=False)

    configure_hf_cache_env(resolved_cache)

    assert os.environ["HF_HOME"] == str(resolved_cache)
    assert os.environ["HF_HUB_CACHE"] == str(resolved_cache / "hub")
    assert os.environ["HF_DATASETS_CACHE"] == str(resolved_cache / "datasets")
    assert os.environ["TORCH_HOME"] == str(resolved_cache / "torch")
    assert (resolved_cache / "hub").is_dir()
    assert (resolved_cache / "datasets").is_dir()


def test_extract_audio_payload_supports_dict_and_decoder_protocol() -> None:
    samples, sr = extract_audio_payload({"array": [0.0, 0.5, -0.5], "sampling_rate": 16000})
    assert sr == 16000
    assert list(samples) == [0.0, 0.5, -0.5]

    class _FakeTensor:
        def __init__(self, values: list[list[float]]) -> None:
            self._values = values

        def cpu(self) -> _FakeTensor:
            return self

        def numpy(self) -> list[list[float]]:
            return self._values

    class _DecodedPayload:
        def __init__(self) -> None:
            self.data = _FakeTensor([[0.1, -0.2, 0.3]])
            self.sample_rate = 24000

    class _FakeAudioDecoder:
        def get_all_samples(self) -> _DecodedPayload:
            return _DecodedPayload()

    dec_samples, dec_sr = extract_audio_payload(_FakeAudioDecoder())
    assert dec_sr == 24000
    assert list(dec_samples) == pytest.approx([0.1, -0.2, 0.3])

    with pytest.raises(ValueError, match="Unsupported audio payload"):
        extract_audio_payload({"unexpected": 123})


def test_write_wav_pcm16_creates_valid_header(tmp_path: Path) -> None:
    out_wav = tmp_path / "sample.wav"
    write_wav_pcm16(out_wav, [0.0, 0.5, -0.5, 1.5, -1.5], sample_rate=16000)
    assert out_wav.exists()
    assert out_wav.stat().st_size > 44


def test_wer_and_cer_metrics() -> None:
    assert compute_wer("नमस्ते भारत", "नमस्ते भारत") == pytest.approx(0.0)
    assert compute_wer("hello world", "hello there") == pytest.approx(0.5)
    assert compute_wer("", "") == pytest.approx(0.0)
    assert compute_wer("", "extra") == pytest.approx(1.0)
    assert compute_cer("abc", "axc") == pytest.approx(1.0 / 3.0)


def test_runner_executes_and_cleans_temp_wavs_even_on_error(tmp_path: Path) -> None:
    created_wavs: list[Path] = []

    class _FakeASR:
        def transcribe(self, wav_path: Path, lang: str) -> str:
            created_wavs.append(wav_path)
            assert wav_path.exists()
            assert lang == "hi"
            return "नमस्ते दुनिया"

    class _FakeMT:
        def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
            assert src_flores == "hin_Deva"
            assert tgt_flores == "tam_Taml"
            if "FAIL" in text:
                raise RuntimeError("simulated translation error")
            return "வணக்கம் உலகம்"

    class _FakeTTS:
        sample_rate = 24000

        def synthesize(self, text: str, speaker: str) -> list[float]:
            assert speaker == "Amit"
            return [0.0] * 24000

    class _FailOnSecondASR(_FakeASR):
        def __init__(self) -> None:
            self.calls = 0

        def transcribe(self, wav_path: Path, lang: str) -> str:
            self.calls += 1
            created_wavs.append(wav_path)
            assert wav_path.exists()
            if self.calls == 2:
                return "TRIGGER FAIL"
            return "नमस्ते दुनिया"

    fake_stream: list[dict[str, Any]] = [
        {
            "speaker_id": "spk_1",
            "audio_filepath": {"array": [0.0] * 16000, "sampling_rate": 16000},
            "normalized": "नमस्ते दुनिया",
            "duration": 1.0,
        },
        {
            "speaker_id": "spk_2",
            "audio_filepath": {"array": [0.0] * 8000, "sampling_rate": 16000},
            "text": "दूसरा वाक्य",
            "duration": 0.5,
        },
    ]

    output_csv = tmp_path / "benchmarks" / "benchmark_report.csv"
    cfg = BenchmarkConfig(
        src_lang="hindi",
        tgt_lang="tamil",
        split="valid",
        num_samples=2,
        drive_root=tmp_path / "drive",
        cache_dir=tmp_path / "drive" / "hf_cache",
        output_csv=output_csv,
        speaker="Amit",
        hf_token="hf_test_token",
        mount_drive=False,
        sequential_unload=True,
        dry_run=False,
        device="cpu",
    )

    runner = S2SBenchmarkRunner(
        config=cfg,
        asr_stage=_FailOnSecondASR(),
        mt_stage=_FakeMT(),
        tts_stage=_FakeTTS(),
        sample_provider=lambda _cfg, _token: iter(fake_stream),
    )

    results = runner.run()
    assert len(results) == 2
    assert results[0].status == "ok"
    assert results[0].asr_wer == pytest.approx(0.0)
    assert results[0].tts_duration_sec == pytest.approx(1.0)
    assert results[1].status == "error"
    assert "simulated translation error" in results[1].error

    # All ephemeral WAV files must have been deleted in finally blocks
    assert len(created_wavs) == 2
    assert all(not p.exists() for p in created_wavs)

    assert output_csv.exists()
    with output_csv.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
    assert rows[0]["translated_text"] == "வணக்கம் உலகம்"
    assert rows[1]["status"] == "error"


def test_dry_run_cli_produces_csv_without_network(tmp_path: Path) -> None:
    out_csv = tmp_path / "out.csv"
    argv = [
        "--dry-run",
        "--src-lang",
        "hindi",
        "--tgt-lang",
        "tamil",
        "--num-samples",
        "2",
        "--drive-root",
        str(tmp_path / "drive"),
        "--output-csv",
        str(out_csv),
        "--no-mount-drive",
    ]
    args = build_arg_parser().parse_args(argv)
    assert args.dry_run is True
    assert args.num_samples == 2

    rc = main(argv)
    assert rc == 0
    assert out_csv.exists()
    with out_csv.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
    assert all(r["status"] == "ok" for r in rows)


def test_speaker_registry_covers_all_languages_and_rejects_unseen() -> None:
    for spec in LANGUAGE_SPECS:
        assert spec.asr_code in SPEAKER_REGISTRY
        female, male = SPEAKER_REGISTRY[spec.asr_code]
        assert female and male
        assert resolve_speaker(spec.indicvoices_config, "auto") == female

    assert resolve_speaker("tamil", "arun") == "Arun"
    with pytest.raises(ValueError, match="Unverified speaker"):
        resolve_speaker("tamil", "NonExistentVoice123")


def test_hard_gate_target_script_rejects_danda_and_wrong_script() -> None:
    ta_spec = resolve_language("tamil")
    ok_danda, err_danda = validate_target_script_gate("।", ta_spec)
    assert ok_danda is False
    assert "too short" in err_danda

    ok_wrong, err_wrong = validate_target_script_gate("नमस्ते भारत यह हिंदी है", ta_spec)
    assert ok_wrong is False
    assert "script ratio" in err_wrong

    ok_tamil, _ = validate_target_script_gate("வணக்கம் இந்தியா இது தமிழ்", ta_spec)
    assert ok_tamil is True


def test_hard_gate_lid_and_tts_boundaries() -> None:
    # Strict LID rejects mismatch on non-weak language
    ok_ta, err_ta = validate_lid_gate("ta", "hi", [("hi", 0.9)], require_lid=True)
    assert ok_ta is False
    assert "expected 'ta', detected 'hi'" in err_ta

    # Weak LID allows top-3 match for hi/ur unless strict_all=True
    ok_hi, _ = validate_lid_gate(
        "hi", "ur", [("ur", 0.52), ("hi", 0.45)], require_lid=True, strict_all=False
    )
    assert ok_hi is True
    ok_hi_strict, _ = validate_lid_gate(
        "hi", "ur", [("ur", 0.52), ("hi", 0.45)], require_lid=True, strict_all=True
    )
    assert ok_hi_strict is False

    # TTS runaway & short audio gates
    assert validate_tts_gate(30.72, 5.7, hit_max_new_tokens=True)[0] is False
    assert validate_tts_gate(0.2, 3.0, hit_max_new_tokens=False)[0] is False
    assert validate_tts_gate(25.0, 4.0, hit_max_new_tokens=False)[0] is False
    assert validate_tts_gate(3.2, 4.0, hit_max_new_tokens=False)[0] is True


def test_runner_fails_silently_masked_danda_translation(tmp_path: Path) -> None:
    class _StubASR:
        def transcribe(self, wav_path: Path, lang: str) -> str:
            _ = (wav_path, lang)
            return "नमस्ते दुनिया"

    class _DandaMT:
        def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
            _ = (text, src_flores, tgt_flores)
            return "।"

    class _StubTTS:
        sample_rate = 24000

        def synthesize(self, text: str, speaker: str) -> list[float]:
            _ = (text, speaker)
            return [0.0] * 24000

    stream = [
        {
            "speaker_id": "s1",
            "audio_filepath": {"array": [0.0] * 16000, "sampling_rate": 16000},
            "normalized": "नमस्ते दुनिया",
            "duration": 1.0,
        }
    ]
    cfg = BenchmarkConfig(
        src_lang="hindi",
        tgt_lang="tamil",
        num_samples=1,
        output_csv=tmp_path / "fail.csv",
        mount_drive=False,
    )
    results = S2SBenchmarkRunner(
        cfg,
        asr_stage=_StubASR(),
        mt_stage=_DandaMT(),
        tts_stage=_StubTTS(),
        sample_provider=lambda _c, _t: iter(stream),
    ).run()
    assert len(results) == 1
    assert results[0].status == "error"
    assert "Target-script gate failed" in results[0].error


def test_mt_worker_and_isolated_subprocess_rpc(tmp_path: Path) -> None:
    assert select_mt_model_id("hin_Deva", "tam_Taml") == "ai4bharat/indictrans2-indic-indic-1B"
    assert select_mt_model_id("eng_Latn", "hin_Deva") == "ai4bharat/indictrans2-en-indic-dist-200M"
    assert select_mt_model_id("hin_Deva", "eng_Latn") == "ai4bharat/indictrans2-indic-en-dist-200M"

    resp, should_exit = handle_request(
        {"op": "translate", "text": "hi", "src_flores": "hin_Deva", "tgt_flores": "tam_Taml"},
        lambda t, s, d: f"{s}->{d}:{t}",
        lambda: None,
    )
    assert resp["ok"] is True
    assert resp["translated_text"] == "hin_Deva->tam_Taml:hi"
    assert should_exit is False

    # Exercise real subprocess RPC against scripts/mt_worker.py (ping + unload)
    stage = IsolatedMTStage(
        mt_python=Path(sys.executable), worker_script=SCRIPTS_DIR / "mt_worker.py"
    )
    stage._ensure_started()
    stage.unload()

    # Exercise translate + warmup over subprocess with a minimal JSON-RPC script
    dummy_worker = tmp_path / "dummy_mt_worker.py"
    dummy_worker.write_text(
        "import json, sys\n"
        "for line in sys.stdin:\n"
        "    req = json.loads(line)\n"
        "    op = req.get('op')\n"
        "    if op == 'translate':\n"
        "        out = {'ok': True, 'translated_text': 'வணக்கம் உலகம்', 'mt_ms': 1.0}\n"
        "    elif op == 'unload':\n"
        "        sys.stdout.write(json.dumps({'ok': True}) + '\\n'); sys.stdout.flush(); break\n"
        "    else:\n"
        "        out = {'ok': True}\n"
        "    sys.stdout.write(json.dumps(out) + '\\n'); sys.stdout.flush()\n",
        encoding="utf-8",
    )
    dummy_stage = IsolatedMTStage(mt_python=Path(sys.executable), worker_script=dummy_worker)
    dummy_stage.warmup("hin_Deva", "tam_Taml")
    assert dummy_stage.translate("नमस्ते", "hin_Deva", "tam_Taml") == "வணக்கம் உலகம்"
    dummy_stage.unload()


def test_multi_pair_dry_run_with_roundtrip_and_samples(tmp_path: Path) -> None:
    pairs = parse_language_pairs("hi:ta,ta:hi,bn:mr,te:hi", "hindi", "tamil")
    assert len(pairs) == 4

    out_csv = tmp_path / "multi_report.csv"
    samples_dir = tmp_path / "samples"
    rc = main(
        [
            "--dry-run",
            "--pairs",
            "hi:ta,ta:hi,bn:mr,te:hi",
            "--num-samples",
            "2",
            "--roundtrip-check",
            "--require-lid",
            "--save-samples-dir",
            str(samples_dir),
            "--drive-root",
            str(tmp_path / "drive"),
            "--output-csv",
            str(out_csv),
            "--no-mount-drive",
        ]
    )
    assert rc == 0
    with out_csv.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 8
    assert all(r["status"] == "ok" for r in rows)
    assert all(r["roundtrip_asr_text"] != "" for r in rows)
    assert len(list(samples_dir.glob("*.wav"))) == 8
