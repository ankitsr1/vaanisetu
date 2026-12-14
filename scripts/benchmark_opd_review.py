"""Evaluate numbered ZIP members and a slip in memory against optional reviewer references."""

import argparse
import json
import statistics
import time
import zipfile
from pathlib import Path

import httpx


def edit_distance(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("slip", type=Path)
    parser.add_argument("--manifest", type=Path, default=Path("eval/opd_review_cases.jsonl"))
    args = parser.parse_args()
    cases = [json.loads(line) for line in args.manifest.read_text().splitlines() if line.strip()]
    timings = []
    retried = recovered = empty = 0
    edits = chars = top1 = top3 = brands = references = footers = form_errors = 0
    with zipfile.ZipFile(args.archive) as archive, httpx.Client(trust_env=False, timeout=65) as api:
        names = {Path(z.filename).stem: z for z in archive.infolist() if not z.is_dir()}
        for case in cases:
            label = case["case"]
            if label == "slip":
                data = args.slip.read_bytes()
            else:
                member = names[label]
                if member.file_size > 15 * 1024**2:
                    raise ValueError("Oversized image")
                data = archive.read(member)
            started = time.monotonic()
            response = api.post(
                "http://127.0.0.1:8000/v1/documents/opd-prescription",
                content=data,
                headers={"content-type": "application/octet-stream"},
            )
            response.raise_for_status()
            result = response.json()
            rows = result["medicines"]
            retry = bool(result.get("rescue_pass_triggered"))
            retried += int(retry)
            recovered += int(retry and bool(rows))
            empty += int(not rows)
            seconds = time.monotonic() - started
            timings.append(seconds)
            print(
                json.dumps(
                    dict(case=label, seconds=round(seconds, 2), rows=len(rows), retry=retry)
                ),
                flush=True,
            )
            for row in rows:
                flat = "".join(row["raw_line"].upper().split())
                footers += int(flat.startswith(("REFILL", "OLABEL", "NOREFILL")) or flat == "LABEL")
                for candidate in row["alternatives"]:
                    form = row["dosage_form"].lower()
                    if form in ("tablet", "capsule", "injection"):
                        form_errors += int(not candidate["dosage_form"].lower().startswith(form))
            ref = case.get("reference")
            if ref is None:
                continue
            references += 1
            actual = "\n".join(r["raw_line"] for r in rows)
            target = "\n".join(r["text"] for r in ref)
            edits += edit_distance(actual, target)
            chars += len(target)
            for index, truth in enumerate(ref):
                if not truth.get("brand"):
                    continue
                brands += 1
                row = rows[index] if index < len(rows) else {}
                lead = row.get("top_candidate") or {}
                options = [lead.get("brand"), *(x["brand"] for x in row.get("alternatives", []))]
                ranked = list(dict.fromkeys(x for x in options if x))
                top1 += int(bool(ranked) and truth["brand"] == ranked[0])
                top3 += int(truth["brand"] in ranked[:3])
    print(
        json.dumps(
            dict(
                cases=len(cases),
                retries=retried,
                recovered_pages=recovered,
                empty_pages=empty,
                max_s=round(max(timings), 2),
                reviewed_cases=references,
                median_s=round(statistics.median(timings), 2),
                footer_rows=footers,
                candidate_form_conflicts=form_errors,
                cer=edits / chars if chars else None,
                top1=top1 / brands if brands else None,
                top3=top3 / brands if brands else None,
            )
        )
    )


if __name__ == "__main__":
    main()
