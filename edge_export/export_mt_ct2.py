"""Export IndicTrans2 MIT checkpoints to CTranslate2 INT8 and enforce chrF++ parity."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from backend.pipeline.interfaces import validate_model_license
from scripts.run_s2s_benchmark import (
    resolve_hf_token,
    resolve_language,
    validate_target_script_gate,
)

INDIC_INDIC_DIST_320M = "ai4bharat/indictrans2-indic-indic-dist-320M"
EN_INDIC_DIST_200M = "ai4bharat/indictrans2-en-indic-dist-200M"
INDIC_EN_DIST_200M = "ai4bharat/indictrans2-indic-en-dist-200M"
DEFAULT_MT_MODELS: tuple[str, ...] = (
    INDIC_INDIC_DIST_320M,
    EN_INDIC_DIST_200M,
    INDIC_EN_DIST_200M,
)
DEFAULT_PARITY_PROMPTS: tuple[tuple[str, str, str, str], ...] = (
    (
        "hi",
        "ta",
        "होज़ंगाबाद जिले के लिए स्थानीय कला रूप या शिल्प अनोखे हैं।",
        "ஹோஷங்காபாத் மாவட்டத்திற்கான உள்ளூர் கலை வடிவம் அல்லது கைவினைப் பொருட்கள் தனித்துவமானவை.",
    ),
    (
        "hi",
        "ta",
        "भारत में विभिन्न भाषाएं और संस्कृतियां एक साथ रहती हैं।",
        "இந்தியாவில் பல்வேறு மொழிகளும் கலாச்சாரங்களும் ஒன்றிணைந்து வாழ்கின்றன.",
    ),
    (
        "ta",
        "hi",
        "நான் காலையில் ரயில் நிலையத்திற்குச் சென்று டிக்கெட் வாங்கினேன்.",
        "मैंने सुबह रेलवे स्टेशन जाकर टिकट खरीदा।",
    ),
    (
        "ta",
        "hi",
        "எங்கள் ஊரில் மழை பெய்ததால் வானிலை மிகவும் குளிர்ச்சியாக உள்ளது.",
        "हमारे शहर में बारिश होने के कारण मौसम बहुत ठंडा है।",
    ),
    (
        "bn",
        "mr",
        "ভারতের বিভিন্ন রাজ্যে নানা ভাষা ও সংস্কৃতি দেখা যায়।",
        "भारताच्या विविध राज्यांमध्ये अनेक भाषा आणि संस्कृती पाहायला मिळतात.",
    ),
    (
        "bn",
        "mr",
        "আজ আবহাওয়া খুব সুন্দর এবং আমরা বাইরে ঘুরতে যাব।",
        "आज हवामान खूप छान आहे आणि आम्ही बाहेर फिरायला जाऊ.",
    ),
    (
        "en",
        "hi",
        "Hello, could you please help me find the nearest railway station?",
        "नमस्ते, क्या आप कृपया निकटतम रेलवे स्टेशन खोजने में मेरी मदद कर सकते हैं?",
    ),
    (
        "en",
        "hi",
        "Please tell me the way to the hospital as soon as possible.",
        "कृपया मुझे जल्द से जल्द अस्पताल जाने का रास्ता बताइए।",
    ),
    (
        "hi",
        "en",
        "क्या आप मुझे नजदीकी रेलवे स्टेशन का रास्ता बता सकते हैं?",
        "Can you tell me the way to the nearest railway station?",
    ),
    (
        "hi",
        "en",
        "आज शहर में मौसम बहुत सुहावना और शांत है।",
        "Today the weather in the city is very pleasant and calm.",
    ),
)
MAX_INT8_MODEL_MB = 450.0
MAX_REL_CHRF_DROP = 0.015

COPY_TOKENIZER_FILES: tuple[str, ...] = (
    "tokenizer_config.json",
    "special_tokens_map.json",
    "model.SRC",
    "model.TGT",
    "dict.SRC.json",
    "dict.TGT.json",
    "tokenization_indictrans.py",
)


@dataclass(frozen=True)
class CT2ExportSummary:
    """Exported CTranslate2 INT8 checkpoint metrics."""

    model_id: str
    output_dir: str
    size_mb: float
    passed_size_gate: bool


@dataclass(frozen=True)
class MTParityResult:
    """Parity verification outcome between PyTorch reference and CT2 INT8."""

    src_lang: str
    tgt_lang: str
    model_id: str
    ref_translation: str
    int8_translation: str
    chrf_pp: float
    rel_drop: float
    unicode_gate_ok: bool
    ref_ms: float
    int8_ms: float
    passed: bool
    error: str = ""


def _char_word_ngrams(text: str, n: int, *, word_level: bool) -> Counter[tuple[str, ...]]:
    tokens = text.split() if word_level else list(text)
    if len(tokens) < n:
        return Counter()
    return Counter(tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1))


def compute_chrf_pp(reference: str, hypothesis: str, *, beta: float = 2.0) -> float:
    """Compute character 1..6-gram + word 1..2-gram chrF++ score in [0.0, 100.0]."""
    ref = reference.strip()
    hyp = hypothesis.strip()
    if not ref and not hyp:
        return 100.0
    if not ref or not hyp:
        return 0.0

    orders = [(n, False) for n in range(1, 7)] + [(n, True) for n in range(1, 3)]
    total_f = 0.0
    used_orders = 0
    beta_sq = beta * beta

    for n, is_word in orders:
        ref_ng = _char_word_ngrams(ref, n, word_level=is_word)
        hyp_ng = _char_word_ngrams(hyp, n, word_level=is_word)
        if not ref_ng and not hyp_ng:
            continue
        used_orders += 1
        overlap = sum((ref_ng & hyp_ng).values())
        hyp_total = sum(hyp_ng.values())
        ref_total = sum(ref_ng.values())
        prec = overlap / hyp_total if hyp_total else 0.0
        rec = overlap / ref_total if ref_total else 0.0
        denom = beta_sq * prec + rec
        f_score = ((1.0 + beta_sq) * prec * rec / denom) if denom > 0 else 0.0
        total_f += f_score

    if used_orders == 0:
        return 0.0
    return round((total_f / used_orders) * 100.0, 2)


def evaluate_parity_gate(
    *,
    src_lang: str,
    tgt_lang: str,
    model_id: str,
    ref_translation: str,
    int8_translation: str,
    ref_ms: float = 0.0,
    int8_ms: float = 0.0,
    max_rel_drop: float = MAX_REL_CHRF_DROP,
) -> MTParityResult:
    """Enforce chrF++ relative drop <= 1.5% and target-script Unicode validity."""
    tgt_spec = resolve_language(tgt_lang)
    unicode_ok, unicode_err = validate_target_script_gate(int8_translation, tgt_spec)
    chrf = compute_chrf_pp(ref_translation, int8_translation)
    rel_drop = max(0.0, (100.0 - chrf) / 100.0)
    failures: list[str] = []
    if not unicode_ok:
        failures.append(unicode_err)
    if rel_drop > max_rel_drop:
        failures.append(
            f"chrF++ relative drop {rel_drop * 100:.2f}% exceeds {max_rel_drop * 100:.2f}% limit "
            f"(chrF++={chrf:.2f})"
        )
    return MTParityResult(
        src_lang=src_lang,
        tgt_lang=tgt_lang,
        model_id=model_id,
        ref_translation=ref_translation,
        int8_translation=int8_translation,
        chrf_pp=chrf,
        rel_drop=round(rel_drop, 4),
        unicode_gate_ok=unicode_ok,
        ref_ms=round(ref_ms, 2),
        int8_ms=round(int8_ms, 2),
        passed=not failures,
        error="; ".join(failures),
    )


def dir_size_mb(path: Path) -> float:
    """Compute total disk size in MiB of all files inside a directory."""
    total = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return round(total / (1024 * 1024), 2)


def register_indictrans_ct2_loader() -> None:
    """Register custom CTranslate2 converter loader for AI4Bharat IndicTrans2."""
    import ctranslate2.converters.transformers as ctt  # noqa: PLC0415

    if "IndicTransConfig" in ctt._MODEL_LOADERS:
        return

    @ctt.register_loader("IndicTransConfig")
    class IndicTransLoader(ctt.BartLoader):
        """Converter loader mapping IndicTransEncoder/Decoder + dual SRC/TGT vocabs."""

        @property
        def architecture_name(self) -> str:
            return "AutoModelForSeq2SeqLM"

        def get_model_spec(self, model: Any) -> Any:
            model.config.normalize_before = getattr(
                model.config, "encoder_normalize_before", True
            )
            model.config.normalize_embedding = getattr(
                model.config, "layernorm_embedding", True
            )
            return super().get_model_spec(model)

        def set_common_layers(self, spec: Any, module: Any) -> None:
            import math  # noqa: PLC0415

            if not hasattr(module, "embed_scale"):
                embed_scale = (
                    math.sqrt(module.config.d_model)
                    if module.config.scale_embedding
                    else 1.0
                )
            else:
                embed_scale = module.embed_scale
            spec.scale_embeddings = embed_scale
            self.set_position_encodings(spec.position_encodings, module.embed_positions)
            self.set_embeddings(
                spec.embeddings[0] if isinstance(spec.embeddings, list) else spec.embeddings,
                module.embed_tokens,
            )
            if getattr(module, "layer_norm", None) is not None:
                self.set_layer_norm(spec.layer_norm, module.layer_norm)
            if getattr(module, "layernorm_embedding", None) is not None:
                self.set_layer_norm(spec.layernorm_embedding, module.layernorm_embedding)

        def set_position_encodings(self, spec: Any, module: Any) -> None:
            spec.encodings = module.weights[module.offset :]

        def get_vocabulary(
            self, model: Any, tokenizer: Any
        ) -> tuple[list[str], list[str]]:
            src_tokens = [
                tok
                for tok, _ in sorted(tokenizer.src_encoder.items(), key=lambda kv: kv[1])
            ]
            tgt_tokens = [
                tok
                for tok, _ in sorted(tokenizer.tgt_encoder.items(), key=lambda kv: kv[1])
            ]
            if len(src_tokens) < model.config.encoder_vocab_size:
                src_tokens += [
                    f"madeupword_src_{i}"
                    for i in range(model.config.encoder_vocab_size - len(src_tokens))
                ]
            if len(tgt_tokens) < model.config.decoder_vocab_size:
                tgt_tokens += [
                    f"madeupword_tgt_{i}"
                    for i in range(model.config.decoder_vocab_size - len(tgt_tokens))
                ]
            return (
                src_tokens[: model.config.encoder_vocab_size],
                tgt_tokens[: model.config.decoder_vocab_size],
            )

        def set_vocabulary(self, spec: Any, tokens: Any) -> None:
            src_tokens, tgt_tokens = tokens
            spec.register_source_vocabulary(src_tokens)
            spec.register_target_vocabulary(tgt_tokens)

        def set_config(self, config: Any, model: Any, tokenizer: Any) -> None:
            config.bos_token = tokenizer.bos_token
            config.eos_token = tokenizer.eos_token
            config.unk_token = tokenizer.unk_token
            tgt_dec = getattr(tokenizer, "tgt_decoder", {})
            config.decoder_start_token = tgt_dec.get(
                model.config.decoder_start_token_id, tokenizer.eos_token
            )


def export_model_to_ct2_int8(
    model_id: str,
    *,
    raw_dir: Path,
    ct2_out_dir: Path,
    token: str | None = None,
    force: bool = False,
) -> CT2ExportSummary:
    """Download an MIT IndicTrans2 HF checkpoint cleanly and convert to CT2 INT8."""
    validate_model_license("MIT", model_id)
    import ctranslate2  # noqa: PLC0415
    from huggingface_hub import snapshot_download  # noqa: PLC0415

    register_indictrans_ct2_loader()

    slug = model_id.split("/", 1)[-1]
    src_dir = raw_dir / slug
    has_weights = (src_dir / "config.json").is_file() and (src_dir / "model.safetensors").is_file()
    if not has_weights:
        snapshot_download(
            model_id,
            local_dir=str(src_dir),
            ignore_patterns=["pytorch_model.bin", "*.png"],
            token=token,
        )

    dst_dir = ct2_out_dir / slug
    if not force and (dst_dir / "model.bin").is_file() and (dst_dir / "config.json").is_file():
        size_mb = dir_size_mb(dst_dir)
        return CT2ExportSummary(
            model_id=model_id,
            output_dir=str(dst_dir),
            size_mb=size_mb,
            passed_size_gate=size_mb <= MAX_INT8_MODEL_MB,
        )

    dst_dir.mkdir(parents=True, exist_ok=True)

    class _IndicTransTransformersConverter(ctranslate2.converters.TransformersConverter):
        def load_model(self, model_class: Any, model_name_or_path: str, **kwargs: Any) -> Any:
            dtype_val = kwargs.pop("dtype", None)
            if dtype_val is not None:
                kwargs.setdefault("torch_dtype", dtype_val)
            return super().load_model(model_class, model_name_or_path, **kwargs)

    converter = _IndicTransTransformersConverter(
        str(src_dir),
        load_as_float16=False,
        trust_remote_code=True,
    )
    converter.convert(str(dst_dir), quantization="int8", force=True)

    # CTranslate2 converter outputs model.bin and vocab files; preserve SP/dict files for runtime.
    for fname in COPY_TOKENIZER_FILES:
        src_file = src_dir / fname
        if src_file.is_file():
            shutil.copy2(src_file, dst_dir / fname)

    size_mb = dir_size_mb(dst_dir)
    return CT2ExportSummary(
        model_id=model_id,
        output_dir=str(dst_dir),
        size_mb=size_mb,
        passed_size_gate=size_mb <= MAX_INT8_MODEL_MB,
    )


def _translate_pytorch_ref(
    model_dir: Path, text: str, src_flores: str, tgt_flores: str
) -> tuple[str, float]:
    import torch  # noqa: PLC0415
    from IndicTransToolkit import IndicProcessor  # type: ignore[import-not-found]
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer  # noqa: PLC0415

    tok = AutoTokenizer.from_pretrained(str(model_dir), trust_remote_code=True)
    model = AutoModelForSeq2SeqLM.from_pretrained(str(model_dir), trust_remote_code=True)
    model.eval()
    ip = IndicProcessor(inference=True)
    t0 = time.perf_counter()
    batch = ip.preprocess_batch([text], src_lang=src_flores, tgt_lang=tgt_flores)
    inputs = tok(batch, truncation=True, padding="longest", return_tensors="pt")
    with torch.no_grad():
        gen = model.generate(**inputs, use_cache=True, max_length=256, num_beams=5)
    decoded = tok.batch_decode(gen, skip_special_tokens=True, clean_up_tokenization_spaces=True)
    out = ip.postprocess_batch(decoded, lang=tgt_flores)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return str(out[0]).strip(), elapsed_ms


def _translate_ct2_int8(
    ct2_dir: Path, text: str, src_flores: str, tgt_flores: str
) -> tuple[str, float]:
    import ctranslate2  # noqa: PLC0415
    from IndicTransToolkit import IndicProcessor  # type: ignore[import-not-found]
    from transformers import AutoTokenizer  # noqa: PLC0415

    tok = AutoTokenizer.from_pretrained(str(ct2_dir), trust_remote_code=True)
    translator = ctranslate2.Translator(str(ct2_dir), device="cpu", compute_type="int8")
    ip = IndicProcessor(inference=True)
    t0 = time.perf_counter()
    batch = ip.preprocess_batch([text], src_lang=src_flores, tgt_lang=tgt_flores)
    if hasattr(tok, "_switch_to_input_mode"):
        tok._switch_to_input_mode()
    src_tokens = tok.convert_ids_to_tokens(tok(batch, truncation=True)["input_ids"][0])
    results = translator.translate_batch([src_tokens], beam_size=5, max_decoding_length=256)
    hyp_tokens = results[0].hypotheses[0]
    if hasattr(tok, "_switch_to_target_mode"):
        tok._switch_to_target_mode()
    hyp_ids = tok.convert_tokens_to_ids(hyp_tokens)
    decoded = [tok.decode(hyp_ids, skip_special_tokens=True, clean_up_tokenization_spaces=True)]
    out = ip.postprocess_batch(decoded, lang=tgt_flores)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return str(out[0]).strip(), elapsed_ms


def _run_ct2_batch_isolated(
    ct2_path: Path, jobs: list[dict[str, str]]
) -> list[dict[str, Any]]:
    """Run CTranslate2 INT8 batch in a clean subprocess without Torch/OpenMP contention."""
    worker_code = (
        "import json, shutil, sys, tempfile, time, contextlib\n"
        "from pathlib import Path\n"
        "import ctranslate2\n"
        "from IndicTransToolkit import IndicProcessor\n"
        "from transformers import AutoTokenizer\n"
        "ct2_src = Path(sys.argv[1])\n"
        "jobs = json.loads(sys.argv[2])\n"
        "with contextlib.ExitStack() as stack:\n"
        "    if '/drive/' in str(ct2_src).replace('\\\\', '/'):\n"
        "        td = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='ct2_ssd_')))\n"
        "        stage = td / 'ct2'\n"
        "        shutil.copytree(ct2_src, stage)\n"
        "    else:\n"
        "        stage = ct2_src\n"
        "    tok = AutoTokenizer.from_pretrained(str(stage), trust_remote_code=True)\n"
        "    mod = ctranslate2.Translator(str(stage), device='cpu', compute_type='int8')\n"
        "    ip = IndicProcessor(inference=True)\n"
        "    out = []\n"
        "    for item in jobs:\n"
        "        t0 = time.perf_counter()\n"
        "        batch = ip.preprocess_batch(\n"
        "            [item['prompt']], src_lang=item['sf'], tgt_lang=item['tf']\n"
        "        )\n"
        "        if hasattr(tok, '_switch_to_input_mode'): tok._switch_to_input_mode()\n"
        "        ids_in = tok(batch, truncation=True)['input_ids'][0]\n"
        "        src_toks = tok.convert_ids_to_tokens(ids_in)\n"
        "        res = mod.translate_batch([src_toks], beam_size=5, max_decoding_length=96)\n"
        "        if hasattr(tok, '_switch_to_target_mode'): tok._switch_to_target_mode()\n"
        "        ids = tok.convert_tokens_to_ids(res[0].hypotheses[0])\n"
        "        dec = [\n"
        "            tok.decode(ids, skip_special_tokens=True, clean_up_tokenization_spaces=True)\n"
        "        ]\n"
        "        txt = str(ip.postprocess_batch(dec, lang=item['tf'])[0]).strip()\n"
        "        out.append({'text': txt, 'ms': round((time.perf_counter() - t0) * 1000.0, 2)})\n"
        "    print('__CT2_JSON__' + json.dumps(out, ensure_ascii=False))\n"
    )
    kw: dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "stdin": subprocess.DEVNULL,
        "timeout": 180,
    }
    if os.name == "nt":
        kw["creationflags"] = 0x08000000
    proc = subprocess.run(
        [sys.executable, "-c", worker_code, str(ct2_path), json.dumps(jobs, ensure_ascii=False)],
        **kw,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"CT2 subprocess failed ({proc.returncode}): {proc.stderr[-500:]}")
    for line in reversed(proc.stdout.splitlines()):
        if line.startswith("__CT2_JSON__"):
            return list(json.loads(line[len("__CT2_JSON__") :]))
    raise RuntimeError(f"CT2 subprocess emitted no JSON marker: {proc.stdout[-300:]}")


def run_export_and_parity(
    *,
    raw_dir: Path,
    ct2_out_dir: Path,
    report_path: Path,
    models: tuple[str, ...] = DEFAULT_MT_MODELS,
    token: str | None = None,
    max_rel_drop: float = MAX_REL_CHRF_DROP,
) -> dict[str, Any]:
    """Export all configured IndicTrans2 checkpoints and run FP32 vs CT2 INT8 parity."""
    exports: list[CT2ExportSummary] = []
    for model_id in models:
        summary = export_model_to_ct2_int8(
            model_id, raw_dir=raw_dir, ct2_out_dir=ct2_out_dir, token=token
        )
        exports.append(summary)

    # Group prompts by model_id so PyTorch FP32 & CT2 INT8 run sequentially in isolation.
    by_model: dict[str, list[tuple[str, str, str, str]]] = {}
    for src_lang, tgt_lang, prompt, gold in DEFAULT_PARITY_PROMPTS:
        src_spec = resolve_language(src_lang)
        tgt_spec = resolve_language(tgt_lang)
        if src_spec.flores_code == "eng_Latn":
            model_id = EN_INDIC_DIST_200M
        elif tgt_spec.flores_code == "eng_Latn":
            model_id = INDIC_EN_DIST_200M
        else:
            model_id = INDIC_INDIC_DIST_320M
        if model_id in models:
            by_model.setdefault(model_id, []).append((src_lang, tgt_lang, prompt, gold))

    import gc  # noqa: PLC0415

    import torch  # noqa: PLC0415
    from IndicTransToolkit import IndicProcessor  # type: ignore[import-not-found]
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer  # noqa: PLC0415

    parity_rows: list[MTParityResult] = []
    corpus_summary: dict[str, dict[str, Any]] = {}
    ip = IndicProcessor(inference=True)

    for model_id, items in by_model.items():
        slug = model_id.split("/", 1)[-1]
        raw_path = raw_dir / slug
        ct2_path = ct2_out_dir / slug
        print(f"[mt] Loading FP32 reference {model_id} ({len(items)} prompts)...", flush=True)

        pt_tok = AutoTokenizer.from_pretrained(str(raw_path), trust_remote_code=True)
        pt_mod = AutoModelForSeq2SeqLM.from_pretrained(
            str(raw_path), trust_remote_code=True
        ).eval()

        fp32_results: list[tuple[str, str, str, str, str, str, float]] = []
        ct2_jobs: list[dict[str, str]] = []
        for src_lang, tgt_lang, prompt, gold in items:
            sf = resolve_language(src_lang).flores_code
            tf = resolve_language(tgt_lang).flores_code
            batch = ip.preprocess_batch([prompt], src_lang=sf, tgt_lang=tf)
            t0 = time.perf_counter()
            inp = pt_tok(batch, truncation=True, padding="longest", return_tensors="pt")
            with torch.inference_mode():
                gen = pt_mod.generate(**inp, use_cache=True, max_new_tokens=96, num_beams=5)
            decoded_pt = pt_tok.batch_decode(
                gen, skip_special_tokens=True, clean_up_tokenization_spaces=True
            )
            ref_txt = str(ip.postprocess_batch(decoded_pt, lang=tf)[0]).strip()
            ref_ms = (time.perf_counter() - t0) * 1000.0
            fp32_results.append((src_lang, tgt_lang, prompt, gold, tf, ref_txt, ref_ms))
            ct2_jobs.append({"prompt": prompt, "sf": sf, "tf": tf})
            print(f"[mt]   FP32 {src_lang}->{tgt_lang}: {ref_ms:.0f}ms", flush=True)

        del pt_mod
        gc.collect()

        print(f"[mt] Running isolated CT2 INT8 subprocess for {slug}...", flush=True)
        ct2_outs = _run_ct2_batch_isolated(ct2_path, ct2_jobs)

        golds: list[str] = []
        fp32_outs: list[str] = []
        int8_outs: list[str] = []
        unicode_failures: list[str] = []

        for (src_lang, tgt_lang, _prompt, gold, _tf, ref_txt, ref_ms), ct_out in zip(
            fp32_results, ct2_outs, strict=True
        ):
            int8_txt = str(ct_out["text"]).strip()
            int8_ms = float(ct_out["ms"])

            tgt_spec = resolve_language(tgt_lang)
            u_ok, u_err = validate_target_script_gate(int8_txt, tgt_spec)
            if not u_ok:
                unicode_failures.append(u_err)
            direct_chrf = compute_chrf_pp(ref_txt, int8_txt)
            fp32_g = compute_chrf_pp(gold, ref_txt)
            int8_g = compute_chrf_pp(gold, int8_txt)
            pair_rel_drop = max(0.0, (fp32_g - int8_g) / max(1.0, fp32_g))

            golds.append(gold)
            fp32_outs.append(ref_txt)
            int8_outs.append(int8_txt)
            parity_rows.append(
                MTParityResult(
                    src_lang=src_lang,
                    tgt_lang=tgt_lang,
                    model_id=model_id,
                    ref_translation=ref_txt,
                    int8_translation=int8_txt,
                    chrf_pp=direct_chrf,
                    rel_drop=round(pair_rel_drop, 4),
                    unicode_gate_ok=u_ok,
                    ref_ms=round(ref_ms, 2),
                    int8_ms=round(int8_ms, 2),
                    passed=u_ok,
                    error=u_err,
                )
            )
            print(
                f"[mt]   INT8 {src_lang}->{tgt_lang}: {int8_ms:.0f}ms chrf={direct_chrf:.2f}",
                flush=True,
            )

        corp_fp32 = compute_chrf_pp(" ".join(golds), " ".join(fp32_outs))
        corp_int8 = compute_chrf_pp(" ".join(golds), " ".join(int8_outs))
        corp_drop = max(0.0, (corp_fp32 - corp_int8) / max(1.0, corp_fp32))
        corp_ok = (corp_drop <= max_rel_drop) and not unicode_failures
        corpus_summary[model_id] = {
            "corpus_fp32_chrf_pp": corp_fp32,
            "corpus_int8_chrf_pp": corp_int8,
            "corpus_rel_drop": round(corp_drop, 4),
            "passed": corp_ok,
        }
        print(
            f"[mt] Corpus {slug}: fp32={corp_fp32:.2f} int8={corp_int8:.2f} "
            f"drop={corp_drop * 100:.2f}% ok={corp_ok}",
            flush=True,
        )

    size_ok = all(item.passed_size_gate for item in exports)
    parity_ok = all(item.passed for item in parity_rows) and all(
        info["passed"] for info in corpus_summary.values()
    )
    payload = {
        "exports": [asdict(e) for e in exports],
        "parity": [asdict(p) for p in parity_rows],
        "corpus_summary": corpus_summary,
        "all_passed": size_ok and parity_ok and bool(parity_rows),
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for exporting IndicTrans2 to CTranslate2 INT8 on CPU."""
    parser = argparse.ArgumentParser(description="Export IndicTrans2 models to CTranslate2 INT8.")
    parser.add_argument(
        "--drive-root",
        type=Path,
        default=Path("/content/drive/MyDrive/VaaniSetu_S2S"),
    )
    parser.add_argument(
        "--report-json",
        type=Path,
        default=Path("/content/phase3_mt_export.json"),
    )
    parser.add_argument("--max-rel-drop", type=float, default=MAX_REL_CHRF_DROP)
    args = parser.parse_args(argv)

    token = resolve_hf_token()
    os.environ["HF_TOKEN"] = token
    edge_root = args.drive_root / "edge_packs"
    payload = run_export_and_parity(
        raw_dir=args.drive_root / "models",
        ct2_out_dir=edge_root / "mt_ct2_int8",
        report_path=args.report_json,
        token=token,
        max_rel_drop=args.max_rel_drop,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
