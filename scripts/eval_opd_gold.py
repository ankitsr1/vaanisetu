"""Score local ZIP photos against contributor transcriptions. Emit aggregate data only."""

import argparse
import base64
import io
import json
import re
import secrets
import statistics
import time
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont, ImageOps

from backend.pipeline.indian_medicine_matcher import medicine_catalog
from backend.pipeline.opd_handwriting import extract_candidate_prescription_lines
from backend.pipeline.opd_handwriting_engine import READ_PROMPT
from backend.pipeline.opd_polarity import is_negative_sheet
from backend.pipeline.opd_prescription import review_medicine_lines
from scripts.benchmark_opd_review import edit_distance


def words(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def score(case, rows):
    """Score candidates in reading order. Restrict retrieval to visible suggestions."""
    reference = case["reference"]
    actual = words(" ".join(row["raw_line"] for row in rows))
    target = words(" ".join(row["text"] for row in reference))
    result = Counter(
        chars=len(target),
        errors=edit_distance(actual, target),
        expected=len(reference),
        extra=max(0, len(rows) - len(reference)),
        omitted=max(0, len(reference) - len(rows)),
    )
    for row in rows:
        result["footer_rows"] += bool(
            re.match(r"^(?:o?label|refills?|no refill)\b", words(row["raw_line"]))
        )
    for truth, row in zip(reference, rows, strict=False):
        options = [item for item in row.get("alternatives", []) if item["similarity"] >= 0.78]
        if not options and (row.get("matched_brand") or row.get("generic_salt")):
            options = [
                {
                    "brand": row.get("matched_brand", ""),
                    "generic_salt": row.get("generic_salt", ""),
                    "dosage_form": row.get("dosage_form", ""),
                }
            ]
        for item in options[:3]:
            form = item.get("dosage_form", "").lower()
            if form and truth.get("form") and truth["form"] not in form:
                result["cross_form"] += 1
        for rank, item in enumerate(options[:3]):
            names = [
                " " + words(item.get(field) or "") + " " for field in ("brand", "generic_salt")
            ]
            if any(" " + words(alias) + " " in name for alias in truth["names"] for name in names):
                result["top1"] += rank == 0
                result["top3"] += 1
                result["name_only_hits"] += bool(item.get("name_only"))
                result["ingredient_hints"] += not item.get("brand") and "similarity" in item
                break
    return result


def chat(client, model, page, prompt, edge):
    page.thumbnail((edge, edge), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    page.save(buf, "PNG")
    response = client.post(
        "http://127.0.0.1:11434/api/chat",
        json={
            "model": model,
            "stream": False,
            "think": False,
            "keep_alive": "10m",
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [base64.b64encode(buf.getvalue()).decode()],
                }
            ],
            "options": {"num_ctx": 4096, "temperature": 0, "num_predict": 650, "seed": 42},
        },
    )
    response.raise_for_status()
    return response.json()["message"]["content"]


def vision_probe(client, model):
    token = secrets.token_hex(3).upper()
    image = Image.new("RGB", (540, 160), "white")
    ImageDraw.Draw(image).text((32, 34), token, fill="black", font=ImageFont.load_default(size=66))
    return (
        token
        in chat(client, model, image, "Copy the identifier printed in this image.", 896).upper()
    )


def recovery_counts(result: dict) -> tuple[int, int, int]:
    """Page counts, independent of reference labels or catalog matches."""
    retried = bool(result.get("rescue_pass_triggered"))
    has_rows = bool(result["medicines"])
    return int(retried), int(retried and has_rows), int(not has_rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?")
    parser.add_argument(
        "--catalog-only",
        action="store_true",
        help="Score retrieval from reference text without reading any photos.",
    )
    parser.add_argument("--manifest", type=Path, default=Path("eval/opd_gold_manifest.jsonl"))
    parser.add_argument(
        "--model", help="Use an installed local challenger. Default uses the full scan API."
    )
    parser.add_argument("--slip", type=Path)
    args = parser.parse_args()
    cases = [
        json.loads(line)
        for line in args.manifest.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if args.slip and not any(case["case"] == "slip" for case in cases):
        cases.append({"case": "slip", "cohort": "Unscored"})
    totals = defaultdict(Counter)
    if args.catalog_only:
        if args.model or args.slip:
            parser.error("Use --catalog-only with a reference manifest alone.")
        for case in cases:
            if case.get("reference"):
                review = review_medicine_lines([row["text"] for row in case["reference"]])
                rows = [row.model_dump() for row in review.medicines]
                totals[case.get("cohort", "Reference")].update(score(case, rows))
        if not totals:
            parser.error("Catalog evaluation requires labeled medicine lines.")
        for cohort, counts in totals.items():
            print(
                json.dumps(
                    dict(
                        cohort=cohort,
                        mode="catalog-only",
                        expected=counts["expected"],
                        top1=counts["top1"],
                        top3=counts["top3"],
                        name_only_hits=counts["name_only_hits"],
                        ingredient_hints=counts["ingredient_hints"],
                        cross_form=counts["cross_form"],
                    )
                )
            )
        return
    if not args.archive:
        parser.error("Provide the ZIP archive or choose --catalog-only.")
    times = defaultdict(list)
    with (
        httpx.Client(trust_env=False, timeout=160) as client,
        zipfile.ZipFile(args.archive) as archive,
    ):
        members = {Path(i.filename).stem: i for i in archive.infolist() if not i.is_dir()}
        if args.model and not vision_probe(client, args.model):
            raise SystemExit("Image probe failed. Challenger ineligible for scoring.")
        for case in cases:
            key, cohort = case["case"], case.get("cohort", "Unscored")
            if key == "slip":
                if args.slip is None:
                    parser.error("This manifest contains a slip. Supply --slip with its photo.")
                if args.slip.stat().st_size > 15 * 1024**2:
                    raise ValueError("Oversized slip")
                data = args.slip.read_bytes()
            else:
                if members[key].file_size > 15 * 1024**2:
                    raise ValueError("Oversized ZIP member")
                data = archive.read(members[key])
            started = time.monotonic()
            inverted = False
            if args.model:
                with Image.open(io.BytesIO(data)) as original:
                    if original.width * original.height > 24000000:
                        raise ValueError("Oversized page")
                    page = ImageOps.exif_transpose(original).convert("RGB")
                inverted = is_negative_sheet(page)
                if inverted:
                    page = ImageOps.invert(page)
                olm = "olmocr" in args.model.lower()
                prompt = (
                    "Return the plain text representation of this document in reading order."
                    if olm
                    else READ_PROMPT
                )
                raw = chat(client, args.model, page, prompt, 1288 if olm else 1024)
                rows = [
                    medicine_catalog().match_line(line).model_dump()
                    for line in extract_candidate_prescription_lines(raw)
                ]
            else:
                response = client.post(
                    "http://127.0.0.1:8000/v1/documents/opd-prescription",
                    content=data,
                    headers={"Content-Type": "application/octet-stream"},
                )
                response.raise_for_status()
                result = response.json()
                rows = result["medicines"]
                inverted = result.get("auto_inverted", False)
            seconds = time.monotonic() - started
            if args.model:
                result = {"medicines": rows}
            retried, recovered, empty = recovery_counts(result)
            totals[cohort].update(retries=retried, recovered_pages=recovered, empty_pages=empty)
            times[cohort].append(seconds)
            if case.get("reference"):
                totals[cohort].update(score(case, rows))
            print(
                json.dumps(
                    dict(
                        case=key,
                        rows=len(rows),
                        seconds=round(seconds, 2),
                        auto_inverted=inverted,
                        retry=bool(retried),
                        reason=result.get("zero_row_reason"),
                    )
                ),
                flush=True,
            )
    for cohort, values in times.items():
        item = totals[cohort]
        print(
            json.dumps(
                dict(
                    cohort=cohort,
                    pages=len(values),
                    median_s=round(statistics.median(values), 2),
                    cer=round(item["errors"] / item["chars"], 4) if item["chars"] else None,
                    **{
                        k: item[k]
                        for k in (
                            "top1",
                            "top3",
                            "name_only_hits",
                            "ingredient_hints",
                            "expected",
                            "omitted",
                            "extra",
                            "cross_form",
                            "footer_rows",
                            "retries",
                            "recovered_pages",
                            "empty_pages",
                        )
                    },
                )
            )
        )


if __name__ == "__main__":
    main()
