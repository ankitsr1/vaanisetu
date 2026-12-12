# VaaniSetu prescription review handoff

## Prompt to paste into the next session

You are reviewing VaaniSetu in the shared Windows repository. Use the current main commit and the Antigravity output pasted below. Read AGENTS.md and ARCHITECTURE.md. Treat the pasted output as evidence to reproduce. Check each claimed change against the actual diff, the running service and the deployed interface.

Start with the two supplied examples. Open the small handwritten slip and archive member 97.jpg locally. On each, compare the image with the transcribed rows, header values and any displayed catalog candidates. Record which fields match, which abstain, and which are wrong. Never turn a margin number or a guessed pronunciation into a dose, route or confirmed drug identity. Preserve the written spelling. Do not include patient names, images or extracted prescriptions in Git, public reports or logs.

Run the default single-pass read and the optional visual comparison separately. Measure a fresh model load, the first scan of a different photo with the model resident, and an immediate repeat. Report latency distributions separately for each condition. Check the actual request body and available model memory before attributing time to model reasoning. Tune only if the change improves an explicit metric on held-out images.

Evaluate the fifteen cases using scripts/benchmark_opd_review.py with the local archive and slip. The manifest in eval/opd_review_cases.jsonl intentionally has null references pending independent transcription. A pharmacist should put reviewed rows in a private copy as an ordered array of objects with text and, where independently established, brand. Pass that copy using --manifest. Report the labeled denominator with CER and top-one and top-three brand retrieval. Classify omissions and extra rows separately. Recheck form conflicts and footer false positives against the original images, including where OCR omitted the form. Report coverage alongside accuracy. Keep the ambiguous slip unresolved unless independent evidence supports a reading.

Walk through upload, zoom, rotate, pan, compare, catalog lookup by brand and ingredient, line editing, confirmation, restore, speech, print and downloads. Try two rapid search terms and a failed request. Confirm that old results cannot be selected under the new term. Check the homepage and review route in light and dark mode at 360, 390, 768, 1280 and 1440 pixels, with keyboard navigation and reduced motion. Verify print preview retains row status and the professional-review notice.

Prioritize a wrong promoted medicine or a lost written instruction first, then workflow blockers, then latency and visual polish. Write a regression test for every reproduced defect before the fix. Follow the repository verification and release rules. Return one concise table giving the claim, reproduction, fix, evidence and remaining limitation, followed by the commit, deployment and CI links.

### Paste the Antigravity output below

[Insert the output, commit SHA, measured timings, failed test names and sanitized screenshots here.]

## Design and measurement references

- WHO describes the risk of confusing names that look or sound alike. Use spelling scores only to retrieve candidates and keep human selection explicit. [Medication safety for look-alike, sound-alike medicines](https://www.who.int/publications/i/item/9789240058897)
- Ollama exposes load, prompt evaluation and generation durations separately. Use those fields for local profiling. [Chat API](https://docs.ollama.com/api/chat)
- Keep the photographed sheet independently pannable while the review controls reflow into one column. [W3C guidance on reflow](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html)
