# VaaniSetu prescription review handoff

## Prompt to paste into the next session

You are reviewing VaaniSetu in the shared Windows repository. Use the current main commit and the Antigravity output pasted below. Read AGENTS.md and ARCHITECTURE.md. Treat the pasted output as evidence to reproduce. Check each claimed change against the actual diff, the running service and the deployed interface.

Start with the two supplied examples. Open the small handwritten slip and archive member 97.jpg locally. On each, compare the image with the transcribed rows, header values and any displayed catalog candidates. Record which fields match, which abstain, and which are wrong. Never turn a margin number or a guessed pronunciation into a dose, route or confirmed drug identity. Preserve the written spelling. Do not include patient names, images or extracted prescriptions in Git, public reports or logs.

Run `python -m scripts.eval_opd_gold path/to/archive.zip --slip path/to/slip.png` on the local GPU service. The seven contributor-labeled pages in `eval/opd_gold_manifest.jsonl` form two separate cohorts. Their medicine-only transcriptions are provisional. The ambiguous slip has no scoring reference. Report pooled normalized character error rate, visible top-one and top-three drug retrieval in reading order, expected line count, extra or missing rows, conflicting forms and footer rows. Check candidate alignment and wrong forms by eye where a line was inserted or omitted. Preserve graphical schedules separately. The benchmark cannot certify clinical accuracy.

Repeat with `--model` and each installed vision challenger. Record image-probe failures separately from scored pages. Compare whole-endpoint and model benchmark durations with their respective settings. Check true first-request, resident new-page and repeat latency. Require independent pharmacist transcriptions of new held-out pages before recommending a production model change. Verify that the optional joint text pass can only request rechecking. It must never resolve a medicine from the other medicines on the page.

Run the default single-pass read and the optional visual comparison separately. Measure a fresh model load, the first scan of a different photo with the model resident, and an immediate repeat. Report latency distributions separately for each condition. Check the actual request body and available model memory before attributing time to model reasoning. Tune only if the change improves an explicit metric on held-out images.

Evaluate the fifteen cases using scripts/benchmark_opd_review.py with the local archive and slip. The manifest in eval/opd_review_cases.jsonl intentionally has null references pending independent transcription. A pharmacist should put reviewed rows in a private copy as an ordered array of objects with text and, where independently established, brand. Pass that copy using --manifest. Report the labeled denominator with CER and top-one and top-three brand retrieval. Classify omissions and extra rows separately. Recheck form conflicts and footer false positives against the original images, including where OCR omitted the form. Report coverage alongside accuracy. Keep the ambiguous slip unresolved unless independent evidence supports a reading.

Walk through upload, zoom, rotate, pan, compare, catalog lookup by brand and ingredient, line editing, confirmation, restore, speech, print and downloads. Try two rapid search terms and a failed request. Confirm that old results cannot be selected under the new term. Check the homepage and review route in light and dark mode at 360, 390, 768, 1280 and 1440 pixels, with keyboard navigation and reduced motion. Verify print preview retains row status and the professional-review notice.

Prioritize a wrong promoted medicine or a lost written instruction first, then workflow blockers, then latency and visual polish. Write a regression test for every reproduced defect before the fix. Follow the repository verification and release rules. Return one concise table giving the claim, reproduction, fix, evidence and remaining limitation, followed by the commit, deployment and CI links.

### Paste the Antigravity output below

[Insert the output, commit SHA, measured timings, failed test names and sanitized screenshots here.]

## Phase 52 verification prompt

Start with current main. Reproduce any new Antigravity findings before changing the reader. The two reads already use plain text. An empty array in a response does not establish that the model returned JSON. Keep evaluation labels out of prompts, spelling rules and training.

1. On external power, set the local environment variable VAANISETU_OPD_TIMINGS to 1 before starting the GPU launcher. Compare the first request after restart, the next different pages and a repeat. Log only the aggregate opd_stages metrics. The local reader reports prompt and decode timings. Its model load duration is unavailable, so keep that value null. The alternate chat endpoint reports nanoseconds and the profiler converts them to milliseconds.
2. Run the catalog-only, seven-page and fifteen-case checks above. Compare the original empty cases with the new counts for retries, recovered pages and empty pages. A review fragment must have no inferred fields. An unresolved card must offer manual entry and a deep read. Keep the original sheet intact. Do not call an abstention a positive identification.
3. First investigate dense inverted forms and truncated responses on a separate set. Compare image budgets as an experiment only. The higher-detail option VAANISETU_OPD_HIGH_DETAIL=1 produced a truncated read on sparse handwriting during testing. Keep the default until independently reviewed evidence supports a change.
4. Test rapid typing, a failed catalog request, and a name-only selection. Audio must remain off until each row has a reviewer-confirmed product. Verify blank dose fields, original text and row status survive JSON, CSV, XLSX and print. Repeat keyboard checks at five widths and both themes. Report timing conditions and unresolved pages.

For any future training, document commercial rights, provenance and consent per source. Keep patients and writers disjoint across training, development and a private pharmacist-reviewed test set. Exclude the supplied archive and slip from training and examples, including derived crops. Do not submit the files to remote training jobs. Propose a separately validated experiment before changing production weights.

## Baseline for the next comparison

Use the seven provisional references for evaluation only. Keep them out of training, prompt examples and automatic spelling substitutions. Run `python -m scripts.eval_opd_gold --catalog-only` before the image benchmark to isolate catalog retrieval. On the installed catalog, the supplied text now retrieves 8/8 Indian names including three name-only options and 4/8 international or historical names. In the earlier release those figures were 5/8 and 4/8. Report name-only matches and tentative ingredients separately. A name-only match provides no evidence of strength. A tentative ingredient requires checking the source and cannot establish a brand.

On an idle repeat of the earlier upload benchmark the Indian median was 4.34 seconds and the international and historical median was 3.83 seconds. The respective top-three counts were 1/8 and 4/8. Compare the current upload endpoint under the same conditions.

The December 14 battery-powered run used the local upload endpoint during service warmup and verification. Four Indian pages took a median 10.58 seconds with 40.38% normalized character error and 1/8 visible drug matches at both ranks. Three international and historical pages took 8.52 seconds with 34.15% error and 4/8 matches at both ranks. The card produced zero rows for two reference medicines. The unscored slip produced zero rows. Check these abstentions first.

Use an idle, plugged-in machine for the controlled repeat. Prioritize recovery of faint handwriting and missing dose continuations. Measure the time spent on image preparation, visual encoding, decoding and catalog lookup separately. Require the reviewer to resolve ambiguous names before speech. Keep a private, independently labeled set outside the repository for deciding when accuracy improves.

The earlier local challenger runs measured transcription and catalog retrieval with different image sizes. They excluded the optional joint pass. The 9B reader returned 1/8 and 4/8 top-three matches in the two cohorts. The document OCR challenger returned 2/8 and 3/8 and generated 52 excess Indian rows. Recheck both under identical serving conditions before drawing speed conclusions.

## Design and measurement references

- WHO describes the risk of confusing names that look or sound alike. Use spelling scores only to retrieve candidates and keep human selection explicit. [Medication safety for look-alike, sound-alike medicines](https://www.who.int/publications/i/item/9789240058897)
- Ollama exposes load, prompt evaluation and generation durations separately. Use those fields for local profiling. [Chat API](https://docs.ollama.com/api/chat)
- Keep the photographed sheet independently pannable while the review controls reflow into one column. [W3C guidance on reflow](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html)
- The olmOCR model card describes document transcription and a long-edge image setting of 1,288 pixels. Treat its document scores as a separate benchmark. [AllenAI model card](https://huggingface.co/allenai/olmOCR-2-7B-1025)
- Check which model directory the running desktop service uses after reboot. Separate manifests can point at the same local model weights. [Ollama FAQ](https://docs.ollama.com/faq)
