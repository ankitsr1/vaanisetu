"""Commercially-clean sub-80 MB VITS-ONNX recipe for the 11 low-resource languages.

Targets the 11 scheduled Indian languages outside Mithi-v1-flash coverage:
``as, brx, doi, ks, kok, mai, mni, ne, sa, sat, sd``.

Uses ``ai4bharat/indicvoices_r`` (CC-BY-4.0) multi-speaker studio recordings as
training corpus rather than non-commercial ``CC-BY-NC-4.0`` Meta MMS checkpoints.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from backend.pipeline.interfaces import validate_model_license

LOW_RESOURCE_VITS_LANGS: tuple[str, ...] = (
    "as", "brx", "doi", "ks", "kok", "mai", "mni", "ne", "sa", "sat", "sd",
)
TRAINING_DATASET_ID = "ai4bharat/indicvoices_r"
TRAINING_DATASET_LICENSE = "CC-BY-4.0"


@dataclass(frozen=True)
class VITSExportPlan:
    """Single-language VITS INT8 ONNX distillation specification."""

    lang_code: str
    dataset_id: str
    dataset_license: str
    sample_rate: int = 22_050
    hidden_channels: int = 192
    inter_channels: int = 192
    n_flows: int = 4
    quantization: str = "dynamic_int8"
    max_target_size_mb: float = 80.0
    output_filename: str = ""


def build_vits_recipe_plan(
    lang_code: str, *, source_license: str = TRAINING_DATASET_LICENSE
) -> VITSExportPlan:
    """Validate licensing and produce a sub-80 MB VITS-ONNX export spec."""
    norm_lang = lang_code.strip().lower()
    if norm_lang not in LOW_RESOURCE_VITS_LANGS:
        raise ValueError(
            f"{lang_code!r} is covered by Mithi-v1-flash or unsupported; "
            f"expected one of {LOW_RESOURCE_VITS_LANGS}"
        )
    validate_model_license(source_license, f"vits-{norm_lang}")
    return VITSExportPlan(
        lang_code=norm_lang,
        dataset_id=TRAINING_DATASET_ID,
        dataset_license=source_license,
        output_filename=f"vaanisetu_vits_{norm_lang}_int8.onnx",
    )


def main(argv: list[str] | None = None) -> int:
    """Emit documented commercially-clean VITS-ONNX recipes for the 11 languages."""
    parser = argparse.ArgumentParser(description="Generate VITS-ONNX recipe specifications.")
    parser.add_argument("--out-json", type=Path, default=None)
    args = parser.parse_args(argv)

    validate_model_license(TRAINING_DATASET_LICENSE, TRAINING_DATASET_ID)
    plans = [asdict(build_vits_recipe_plan(code)) for code in LOW_RESOURCE_VITS_LANGS]
    text = json.dumps({"excluded_license": "CC-BY-NC-4.0", "plans": plans}, indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
