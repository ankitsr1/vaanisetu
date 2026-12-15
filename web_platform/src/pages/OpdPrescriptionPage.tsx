import { useEffect, useRef, useState } from 'react';
import { ClipboardCheck, Droplets, FileImage, Pill, ScanLine, Syringe, Volume2 } from 'lucide-react';
import { makeDemoSheet, type SheetDemo } from '../lib/opdDemoSheet';
import { usePlatform } from '../context/usePlatform';
import { formatDropdownLanguageLabel, LANGUAGES_23 } from '../data/languages';
import { OpdCatalogLookup } from '../components/OpdCatalogLookup';
import './opdReview.css';
import { HttpStatusError } from '../lib/apiClient';
import {
  buildClientAbdmFhirBundle, confirmedLine, confirmMedicine, exportOpdCsv, exportOpdXlsx,
  exportScheduleH1Csv, inferScheduleClass, medicineHeaders, medicineRows, missingSummary,
  opdReportJson, prescriptionSpeech, reviewerSummary, sampleImage, sampleResult, visibleCatalogOptions,
} from '../lib/opdPrescription';
import { OpdClinicalSignalsBar, OpdGuidedStepper } from '../components/opd/OpdClinicalWorkbenchBars';
import type { MedicineCandidate, OpdMedicine, OpdResult } from '../lib/opdPrescription';

type View = 'Clean Text' | 'Key-Value' | 'JSON' | 'FHIR R4';
const VIEWS: View[] = ['Clean Text', 'Key-Value', 'JSON', 'FHIR R4'];
const SUPPORTED_IMAGES = ['image/png', 'image/jpeg', 'image/webp', 'image/gif', 'image/bmp', 'image/x-ms-bmp'];
const primary = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-[var(--ink-primary)] px-4 py-2 text-sm font-bold text-[var(--bg-canvas)] disabled:opacity-50';
const secondary = 'inline-flex min-h-10 items-center justify-center gap-2 rounded-xl border border-[var(--border-hairline)] px-3 py-2 text-sm font-semibold text-[var(--ink-primary)] disabled:opacity-50';
const fieldLabel = (key: string) => key.replace(/_/g, ' ');

function download(content: Blob, extension: string) {
  const href = URL.createObjectURL(content);
  const link = document.createElement('a');
  link.href = href;
  link.download = 'opd-prescription.' + extension;
  link.click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

function CatalogChoices({ med, index, choose }: {
  med: OpdMedicine; index: number; choose: (candidate: MedicineCandidate) => void;
}) {
  const items = visibleCatalogOptions(med);
  if (items.length === 1 && !items[0].brand && !med.reviewer_confirmed) {
    return <p>Check the ingredient spelling against the sheet before searching the catalog.</p>;
  }
  if (!items.length || med.reviewer_confirmed) return <strong>{med.matched_brand || (med.generic_salt ? 'Generic only' : 'Unresolved')}</strong>;
  return <div className="grid min-w-0 gap-2">
    {items.map((item, i) => <button type="button" key={[item.brand, item.dosage_form, item.generic_salt].join('|')}
      className="min-w-0 rounded-lg border border-[var(--border-hairline)] p-2 text-left text-xs hover:bg-[var(--bg-subtle)] focus-visible:ring-2"
      aria-label={(item.name_only ? 'Confirm name only ' : 'Confirm ') + item.brand + ' on line ' + (index + 1)}
      onClick={() => choose(item)}>
      <strong className="block text-sm">{item.brand}</strong>
      <span className="block text-[var(--ink-secondary)]">{item.dosage_form}{i > 0 && ' · ' + item.generic_salt}</span>
      {item.name_only && <span className="mt-1 block">Check the strength on the original sheet.</span>}
      <span className="mt-1 block font-semibold underline">{item.name_only ? 'Confirm name only' : 'Confirm · ' + Math.round(item.similarity * 100) + '%'}</span>
    </button>)}
  </div>;
}

export function OpdPrescriptionPage() {
  const { api, audio, backendStatus, targetLang, toast } = usePlatform();
  const scanInput = useRef<File | 'sample' | null>(null);
  const [result, setResult] = useState<OpdResult | null>(null);
  const [original, setOriginal] = useState<OpdResult | null>(null);
  const [draft, setDraft] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [reviewError, setReviewError] = useState('');
  const [lineEdit, setLineEdit] = useState<{ index: number; text: string } | null>(null);
  const [aspect, setAspect] = useState(1);
  const [scale, setScale] = useState(1);
  const [turn, setTurn] = useState(0);
  const [deepRead, setDeepRead] = useState(false);
  const zoom = useRef<HTMLDialogElement>(null);
  const [sample, setSample] = useState(false);
  const [busy, setBusy] = useState(false);
  const canScan = backendStatus === 'live' && !busy;
  const [speaking, setSpeaking] = useState(false);
  const [reviewOnly, setReviewOnly] = useState(false);
  const [error, setError] = useState('');
  const [view, setView] = useState<View>('Key-Value');
  const [language, setLanguage] = useState(targetLang);
  const [uploaded, setUploaded] = useState<{ url: string; name: string } | null>(null);
  const [showEnhanced, setShowEnhanced] = useState(false);
  const [activeRow, setActiveRow] = useState<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const audioRef = useRef<AbortController | null>(null);
  const previewUrlRef = useRef<string | null>(null);

  useEffect(() => () => {
    if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
  }, []);

  useEffect(() => () => {
    abortRef.current?.abort();
    audioRef.current?.abort();
    if (audioRef.current) audio.stopPlayback();
  }, [audio]);

  const stopSpeech = () => {
    if (audioRef.current) {
      audioRef.current.abort();
      audio.stopPlayback();
      audioRef.current = null;
    }
    setSpeaking(false);
  };

  const setPreview = (file: File | null) => {
    if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
    const url = file ? URL.createObjectURL(file) : null;
    previewUrlRef.current = url;
    if (!file) scanInput.current = null;
    setUploaded(file && url ? { url, name: file.name } : null);
    setScale(1); setTurn(0); setShowEnhanced(false);
    setReviewOnly(false);
    setOriginal(null);
    setDraft(null);
    setLineEdit(null);
    setReviewError('');
    setChecking(false);
    setActiveRow(null);
    setView('Key-Value');
  };

  const scan = async (input: File | 'sample', deep = deepRead) => {
    abortRef.current?.abort();
    stopSpeech();
    setError('');
    setResult(null);
    setSample(false);
    setBusy(false);
    if (input !== 'sample' && (!SUPPORTED_IMAGES.includes(input.type) || !input.size || input.size > 15 * 1024 * 1024)) {
      setPreview(null);
      setError('Choose one still JPEG, PNG, WebP, GIF or BMP image up to 15 MiB.');
      return;
    }
    setPreview(input === 'sample' ? null : input);
    scanInput.current = input;
    if (backendStatus === 'preview') {
      setError('Live scanning is unavailable. Try again when connected or open the sample results.');
      return;
    }
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setBusy(true);
    try {
      let photo: Blob = input === 'sample' ? new Blob() : input;
      if (input === 'sample') {
        const response = await fetch(sampleImage, { signal: ctrl.signal });
        if (!response.ok) throw new Error('Unable to load the sample image.');
        photo = await response.blob();
      }
      const scanned = await (deep ? api.scanOpdPrescription(photo, ctrl.signal, true) : api.scanOpdPrescription(photo, ctrl.signal));
      if (!ctrl.signal.aborted) {
        setResult(scanned);
        setSample(input === 'sample');
      }
    } catch (failure) {
      if (!ctrl.signal.aborted) {
        const status = failure instanceof HttpStatusError ? failure.status : 0;
        if (status === 429) setError('Too many scans. Wait a minute and try again.');
        else if (status === 415) setError('Choose a single still image. Animated images are unsupported.');
        else if (status === 413) setError('Choose a smaller photo, up to 15 MiB and 24 megapixels.');
        else if (status === 404 || status >= 500) setError('Live scanning is unavailable. Try again shortly.');
        else setError('The scan could not be completed. Try a clear photo of the entire sheet.');
      }
    } finally {
      if (!ctrl.signal.aborted) setBusy(false);
    }
  };

  const checkLines = async () => {
    if (!result || (draft === null && !lineEdit) || checking) return;
    const lines = lineEdit ? result.medicines.map((med, index) =>
      index === lineEdit.index ? lineEdit.text.trim() : med.raw_line) :
      (draft ?? '').split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
    if (lines.length > 50 || lines.some((line) => line.length > 500)) {
      setReviewError('Enter up to 50 lines, with at most 500 characters per line.');
      return;
    }
    stopSpeech();
    const source = original ?? result;
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setChecking(true);
    setReviewError('');
    try {
      const review = await api.reviewOpdLines(lines, ctrl.signal);
      if (ctrl.signal.aborted) return;
      const otherMissing = source.missing_fields.filter((key) => !/^medicine(?:s$|_)/.test(key));
      const medicines = review.medicines.map((med, index) => {
        const previous = result.medicines[index];
        return previous?.raw_line === med.raw_line ? previous : med;
      });
      const missing = [...otherMissing, ...review.missing_fields].filter((key) => {
        const match = /^medicine_(\d+)_matched_brand$/.exec(key);
        return !match || !medicines[Number(match[1]) - 1]?.reviewer_confirmed;
      });
      setOriginal(source);
      setResult({
        ...source, ...review, medicines, missing_fields: missing, missing_fields_summary: missingSummary(medicines, missing),
        original_medicine_lines: source.medicines.map((med) => med.raw_line),
        patient_voice_summary: reviewerSummary(medicines, source.clinical_safety_notice, review.patient_voice_summary),
      });
      setDraft(null);
      setLineEdit(null);
    } catch {
      if (!ctrl.signal.aborted) setReviewError('Catalog check failed. Your edits are still here. Try again.');
    } finally {
      if (!ctrl.signal.aborted) setChecking(false);
    }
  };

  const openDemo = async (kind: SheetDemo) => {
    try {
      await scan(await makeDemoSheet(kind));
    } catch {
      setError('The example could not be opened. Choose a sheet or open the sample results.');
    }
  };

  const audioReady = Boolean(result?.medicines.length && !checking && !lineEdit && draft === null &&
    result.medicines.every(med => med.reviewer_confirmed && med.matched_brand.trim() &&
      !med.top_candidate?.name_only));
  const speak = async () => {
    if (!result || speaking || !audioReady) return;
    const ctrl = new AbortController();
    audioRef.current = ctrl;
    setSpeaking(true);
    try {
      audio.ensureContext();
      let text = prescriptionSpeech(result, language);
      if (!text) {
        const translation = await api.translateStudioText({
          text: result.patient_voice_summary, src_lang: 'en', target_lang: language, mode: 'translate', domain: 'medical', tone: 'neutral',
        }, ctrl.signal);
        text = translation.output_text;
      }
      if (ctrl.signal.aborted) return;
      const speech = await api.speakDocument({ text, target_lang: language }, ctrl.signal);
      const bytes = await speech.arrayBuffer();
      if (!ctrl.signal.aborted) await audio.playWavBuffer(bytes, () => setSpeaking(false));
    } catch {
      if (!ctrl.signal.aborted) {
        toast('Prescription audio is unavailable. The review summary is shown below.');
        setSpeaking(false);
      }
    }
  };

  const fields = result ? Object.entries({ ...result.patient_details, ...result.doctor_clinic_details,
    diagnosis: result.diagnosis, follow_up_date: result.follow_up_date }) : [];
  const transcript = original && result
    ? ['Edited transcription', ...result.medicines.map(confirmedLine), '', 'Original scan', original.clean_text, '', result.clinical_safety_notice].join('\n')
    : result?.clean_text;
  const shownText = !result ? '' : view === 'FHIR R4'
    ? JSON.stringify(buildClientAbdmFhirBundle(result), null, 2)
    : view === 'JSON' ? opdReportJson(result) : view === 'Clean Text'
    ? transcript ?? '' : fields.map(([key, value]) => fieldLabel(key) + ' — ' + (value || 'Unreadable')).join('\n');
  const activeStep: 1 | 2 | 3 = audioReady ? 3 : result ? 2 : 1;
  const activeBox = result && activeRow !== null && result.medicines[activeRow]
    ? (result.medicines[activeRow].bbox_norm ?? [
      70,
      Math.min(860, 260 + Math.round((activeRow / Math.max(1, result.medicines.length)) * 560)),
      930,
      Math.min(940, 260 + Math.round(((activeRow + 0.8) / Math.max(1, result.medicines.length)) * 560)),
    ])
    : null;
  const enhancedPreview = result?.enhanced_preview_b64;
  const previewSource = showEnhanced && enhancedPreview ? 'data:image/jpeg;base64,' + enhancedPreview : uploaded?.url ?? sampleImage;
  const previewLabel = showEnhanced && enhancedPreview ? 'Enhanced full sheet' : uploaded ? 'Uploaded full sheet' : 'Synthetic low-resolution full-page OPD sample';
  const headers = original ? ['Edited transcription', ...medicineHeaders.slice(1)] : medicineHeaders;
  const missing = result ? missingSummary(result.medicines, result.missing_fields) : [];
  const confirmed = result?.medicines.filter((med) => med.reviewer_confirmed).length ?? 0;
  const uncertain = result?.medicines.filter((med) => med.match_status !== 'catalog_exact').length ?? 0;

  return (
    <div className={result ? "opd-layout has-result" : "opd-layout"}><div className="opd-shell mx-auto max-w-6xl px-4 py-8 sm:px-6 sm:py-12 text-[var(--ink-primary)]">
      <div className="vs-card grid min-w-0 gap-6 p-5 sm:p-8 md:grid-cols-[minmax(0,1fr)_minmax(0,0.5fr)]">
        <section className="min-w-0 self-center" aria-labelledby="opd-title">
          <OpdGuidedStepper activeStep={activeStep} />
          <div className="mb-3 inline-flex max-w-full items-center gap-2 rounded-lg bg-[var(--brand-emerald-soft)] px-3 py-2 text-xs font-semibold">
            <ScanLine className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>Vaani-Rx™ Vision · Full-Page Mode · No Cropping</span>
          </div>
          <h1 id="opd-title" className="font-display text-4xl leading-tight sm:text-6xl">Handwritten OPD prescriptions</h1>
          <p className="my-4 max-w-lg text-sm leading-6 text-[var(--ink-secondary)]">
            Photograph the entire page in even light. Compare the scan with the handwriting and correct unclear lines before exporting.
          </p>
          <div className="flex flex-wrap gap-2">
            <label className={primary + (canScan ? ' cursor-pointer focus-within:ring-2' : ' cursor-not-allowed opacity-60')}>
              <FileImage className="h-4 w-4" aria-hidden="true" /> Upload complete sheet
              <input className="sr-only" disabled={!canScan} aria-label="Upload complete prescription sheet" type="file" accept={SUPPORTED_IMAGES.join(',')} onChange={(event) => {
                const file = event.currentTarget.files?.[0];
                event.currentTarget.value = '';
                if (file) void scan(file);
              }} />
            </label>
            <button type="button" className={secondary} disabled={!canScan} onClick={() => void scan('sample')}>Scan 20 DPI sample</button>
            <button type="button" className={secondary} onClick={() => {
              abortRef.current?.abort();
              stopSpeech();
              setPreview(null);
              setBusy(false);
              setError('');
              setResult(sampleResult);
              setSample(true);
            }}>Show sample results</button>
          </div>
          {backendStatus !== 'live' && <p className="mt-3 text-sm" role="status">
            {backendStatus === 'connecting' ? 'Connecting to the scanner…' : 'Scanner offline. You can still open the sample results.'}
          </p>}
          <details className="opd-examples">
            <summary>Try another fictional sheet</summary>
            <div>{(['OPD pad', 'Negative emergency card'] as const).map(kind =>
              <button type="button" className={secondary} disabled={!canScan}
                key={kind} onClick={() => void openDemo(kind)}>{kind}</button>)}</div>
          </details>
          <label className="mt-4 flex items-center gap-2 text-sm"><input type="checkbox" checked={deepRead} disabled={busy} onChange={event => setDeepRead(event.target.checked)} /> Compare handwriting with catalog options (slower)</label>
          <p className="mt-3 text-xs text-[var(--ink-muted)]">One still JPEG, PNG, WebP, GIF or BMP · up to 15 MiB</p>
          {busy && <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
            <p role="status">Reading the full sheet and checking medicine names…</p>
            <button className={secondary} onClick={() => { abortRef.current?.abort(); setBusy(false); }}>Cancel scan</button>
          </div>}
          {error && <p className="mt-3 text-sm font-semibold" role="alert">{error}</p>}
        </section>
        <figure data-scanning={busy} className="opd-sheet flex min-w-0 flex-col items-center justify-center rounded-2xl bg-[var(--bg-subtle)] p-4">
          <div className="opd-viewport"><div style={{position: 'relative', width: String(scale * 100) + '%', aspectRatio: turn % 180 ? 1 / aspect : aspect}}><button aria-label="Enlarge sheet" className="cursor-zoom-in" style={{position: 'absolute', left: '50%', top: '50%',
              maxWidth: 'none', width: String(turn % 180 ? aspect * 100 : 100) + '%', transform: 'translate(-50%, -50%) rotate(' + turn + 'deg)'}} onClick={() => zoom.current?.showModal()}>
            <img className="max-h-64 max-w-full rounded border border-[var(--border-hairline)] object-contain shadow-sm" src={previewSource} alt={previewLabel} onLoad={event => { const img = event.currentTarget; if (img.naturalHeight) setAspect(img.naturalWidth / img.naturalHeight); }} />
            {activeBox && (
              <span
                aria-hidden="true"
                className="opd-spotlight-band"
                style={{
                  left: (activeBox[0] / 10) + '%',
                  top: (activeBox[1] / 10) + '%',
                  width: Math.max(10, (activeBox[2] - activeBox[0]) / 10) + '%',
                  height: Math.max(4, (activeBox[3] - activeBox[1]) / 10) + '%',
                }}
              />
            )}
          </button>
          </div></div><div className="opd-controls">
            <button type="button" aria-label="Change zoom" onClick={() => setScale(scale === 3 ? 1 : scale + 1)}>{scale}×</button>
            <button type="button" aria-label="Rotate clockwise" onClick={() => setTurn((turn + 90) % 360)}>Rotate ↻</button>
            <button type="button" aria-label="Open full sheet" onClick={() => zoom.current?.showModal()}>Full screen</button>
          </div>
          <dialog ref={zoom} aria-label="Full sheet" className="m-auto max-h-[92dvh] max-w-[96vw] rounded-xl bg-[var(--bg-canvas)] p-3 text-[var(--ink-primary)] backdrop:bg-black/60">
            <form method="dialog" className="sticky top-0 flex justify-end"><button className={primary}>Close</button></form>
            <img src={previewSource} alt="" className="w-[clamp(720px,88vw,1080px)] max-w-none" />
          </dialog>
          <figcaption className="mt-2 max-w-full break-all text-center text-xs text-[var(--ink-muted)]">
            {uploaded ? <><span>{uploaded.name}</span><span className="block">Full-Page · No Cropping</span></> : '20 DPI sample · fictional training sheet'}
          </figcaption>
          {result?.auto_inverted && <p className="opd-polarity" role="status">Negative scan corrected for reading</p>}
          {enhancedPreview && <div className="mt-2 flex flex-wrap justify-center gap-2" aria-label="Sheet preview">
            <button type="button" className={secondary} aria-pressed={!showEnhanced} onClick={() => setShowEnhanced(false)}>Original</button>
            <button type="button" className={secondary} aria-pressed={showEnhanced} onClick={() => setShowEnhanced(true)}>Enhanced</button>
          </div>}
        </figure>
      </div>

      {result && <section className="vs-card mt-5 min-w-0 p-4 sm:p-7" aria-labelledby="opd-review">
        <h2 id="opd-review" className="flex items-center gap-2 text-xl font-bold">
          <ClipboardCheck className="h-5 w-5 shrink-0" aria-hidden="true" />{sample ? 'Sample results' : 'Prescription review'}
        </h2>
        <p className="my-3 rounded-lg border border-[var(--brand-saffron)] bg-[var(--bg-subtle)] p-3 text-sm font-semibold">{result.clinical_safety_notice}</p>
        <OpdClinicalSignalsBar result={result} />
        {draft === null && !result.medicines.length && <aside className="opd-recovery" role="status">
          <h3 className="font-bold">No readable medicine lines</h3>
          <p className="my-2 text-sm">{result.zero_row_reason === 'blank_or_unreadable'
            ? 'Check that the whole sheet is in focus and evenly lit.'
            : result.rescue_pass_triggered ? 'Two reads could not identify a line. Try a sharper photo or enter what you can read.'
            : 'Check the photo, then try a closer read or enter the lines yourself.'}</p>
          <div className="flex flex-wrap gap-2">
            <button className={primary} onClick={() => setDraft('')}>+ Add Medicine Line</button>
            {(uploaded || sample) && <button className={secondary} disabled={!canScan}
              onClick={() => { if (scanInput.current) void scan(scanInput.current, true); }}>Run Deep Clinical Read</button>}
          </div>
        </aside>}
        {result.zero_row_reason === 'rescued_plain_text' && !original && <aside className="opd-recovery">
          <h3 className="font-bold">Check the second reading</h3>
          <p className="mt-1 text-sm">These are unverified fragments. Compare each line with the photo before choosing a catalog entry.</p>
        </aside>}
        {(result.medicines.length > 0 || original) && <div className="mb-4 flex flex-wrap items-center gap-3">
          <p role="status" className="mr-auto text-sm font-semibold">
            {confirmed ? String(confirmed) + ' of ' + result.medicines.length + ' lines confirmed by reviewer.' :
              uncertain === result.medicines.length ? 'Compare suggestions with the photo. Percentages show spelling similarity.' :
              String(result.medicines.length - uncertain) + ' of ' + result.medicines.length + ' lines match catalog names exactly.'}
          </p>
          {draft === null && !lineEdit && <button className={primary} onClick={() => {
            stopSpeech();
            setDraft(result.medicines.map((med) => med.raw_line).join('\n'));
          }}>Edit medicine lines</button>}
          {original && draft === null && !lineEdit && <button className={secondary} onClick={() => {
            stopSpeech(); setResult(original); setOriginal(null);
          }}>Restore scan</button>}
        </div>}
        {fields.some(([, value]) => value) && <dl className="opd-metadata">
          {fields.filter(([, value]) => value).map(([label, value]) => <div key={label}>
            <dt>{fieldLabel(label)}</dt><dd>{value}</dd></div>)}</dl>}
        {draft !== null && <div className="mb-4 grid gap-3 rounded-xl bg-[var(--bg-subtle)] p-4 md:grid-cols-2">
          <button aria-label="Enlarge reference" className="min-w-0 cursor-zoom-in" onClick={() => zoom.current?.showModal()}>
            <img src={previewSource} alt="Reference sheet" className="mx-auto max-h-72 object-contain" />
          </button>
          <div className="min-w-0">
            <label className="block text-sm font-bold">One medicine per line
              <textarea autoFocus className="vs-input mt-2 block w-full font-normal" rows={6} value={draft} disabled={checking}
                onChange={(event) => setDraft(event.target.value)} />
            </label>
            <p className="my-2 text-xs">Keep only what you can read. Use [unreadable] for unclear text. The original scan stays available.</p>
            {!result.medicines.length && <fieldset disabled={checking} className="mb-3 min-w-0">
              <OpdCatalogLookup form="" line={draft.split('\n').length} />
            </fieldset>}
            <div className="flex flex-wrap gap-2">
              <button className={primary} disabled={checking} onClick={() => void checkLines()}>{checking ? 'Checking…' : 'Check edited lines'}</button>
              <button className={secondary} onClick={() => {
                abortRef.current?.abort(); setChecking(false); setDraft(null); setReviewError('');
              }}>Cancel edits</button>
            </div>
            {reviewError && <p role="alert" className="my-2 text-sm">{reviewError}</p>}
          </div>
        </div>}
        {draft === null && <>
        {result.medicines.some(med => med.reviewer_confirmed) && <label className="opd-filter">
          <input type="checkbox" checked={reviewOnly} onChange={event => setReviewOnly(event.target.checked)} />
          Show only lines awaiting confirmation
        </label>}
        {result.medicines.length > 0 && <div className="overflow-x-auto rounded-xl border border-[var(--border-hairline)]" tabIndex={0} role="region" aria-label="Medicine catalog candidates">
          <table className="block w-full text-left text-sm lg:table lg:table-fixed">
            <colgroup className="hidden lg:table-column-group">
              <col className="w-[16%]" /><col className="w-[20%]" /><col className="w-[15%]" />
              <col /><col /><col /><col /><col className="w-[12%]" />
            </colgroup>
            <thead className="sr-only bg-[var(--bg-subtle)] lg:not-sr-only">
              <tr>{headers.map((heading) => <th scope="col" className="break-words p-2" key={heading}>{heading}</th>)}</tr>
            </thead>
            <tbody className="block lg:table-row-group">{medicineRows(result).map((row, index) => {
              const schedCls = inferScheduleClass(result.medicines[index]);
              return (
              <tr data-active-row={activeRow === index ? 'true' : undefined} data-reviewed-hidden={reviewOnly && result.medicines[index].reviewer_confirmed && !result.medicines[index].top_candidate?.name_only} className="grid cursor-pointer grid-cols-2 border-t border-[var(--border-hairline)] p-2 lg:table-row" key={index} onClick={() => setActiveRow(index)}>
                {row.map((cell, cellIndex) => <td key={cellIndex} className={'min-w-0 break-words p-2 align-top ' +
                  (cellIndex < 3 ? 'col-span-2 ' : '') + (!cell && cellIndex > 1 ? 'hidden lg:table-cell' : '')}>
                  <span aria-hidden="true" className="mb-1 block text-xs font-semibold text-[var(--ink-secondary)] lg:hidden">{headers[cellIndex]}</span>
                  {cellIndex === 0 && <MedicineFormIcon form={result.medicines[index].dosage_form} />}
                  {cellIndex === 1 ? <fieldset data-print-candidate={cell || 'Unresolved'} disabled={Boolean(lineEdit)} className="min-w-0">
                    <CatalogChoices med={result.medicines[index]} index={index} choose={(choice) => {
                      stopSpeech();
                      setOriginal(original ?? result);
                      setResult(confirmMedicine(result, index, choice));
                    }} />
                    {(!result.medicines[index].reviewer_confirmed || result.medicines[index].top_candidate?.name_only) && <OpdCatalogLookup key={JSON.stringify([result.medicines[index].raw_line, result.medicines[index].dosage_form, index])}
                      form={result.medicines[index].dosage_form} line={index + 1} choose={choice => {
                        stopSpeech(); setOriginal(original ?? result); setResult(confirmMedicine(result, index, choice));
                      }} />}
                  </fieldset> : cellIndex === 7 ? <div className="flex flex-wrap gap-1">
                    <span className="inline-block rounded-md bg-[var(--bg-subtle)] p-1 text-xs font-semibold">{cell}</span>
                    {schedCls !== 'UNVERIFIED' && (
                      <span className="inline-block rounded-md border border-[var(--border-hairline)] px-1.5 py-0.5 text-[11px] font-bold">
                        {schedCls === 'OTC' ? 'OTC' : 'Sch ' + schedCls}
                      </span>
                    )}
                  </div> : cell || '—'}
                  {cellIndex === 0 && (lineEdit?.index === index ? <form className="mt-2 grid gap-2" onSubmit={(event) => {
                    event.preventDefault(); void checkLines();
                  }}>
                    <input aria-label={'Edit line ' + (index + 1)} className="vs-input min-w-0 w-full" maxLength={500}
                      disabled={checking} value={lineEdit.text} onChange={(event) => setLineEdit({ index, text: event.target.value })} />
                    <button className={primary} disabled={checking || !lineEdit.text.trim()}>Check</button>
                    <button type="button" className={secondary} onClick={() => {
                      abortRef.current?.abort(); setChecking(false); setLineEdit(null); setReviewError('');
                    }}>Cancel</button>
                    {reviewError && <span role="alert">{reviewError}</span>}
                  </form> : !lineEdit && <button className="mt-2 block min-h-9 text-xs font-bold underline" onClick={() => {
                    stopSpeech(); setLineEdit({ index, text: cell });
                  }}>Edit line {index + 1}</button>)}
                </td>)}
              </tr>
              );
            })}</tbody>
          </table>
        </div>}
        {missing.length > 0 && <div className="my-4 rounded-xl bg-[var(--bg-subtle)] p-4">
          <h3 className="text-sm font-bold">Missing / Unreadable Information</h3>
          {missing.map((line) => <p key={line} className="mt-1 break-words text-sm text-[var(--ink-secondary)]">{line}</p>)}
        </div>}
        <div className="opd-audio flex flex-wrap items-end gap-2">
          {!audioReady && <p className="w-full text-sm">Confirm every medicine against the sheet to enable audio. A name alone or a possible ingredient still needs review.</p>}
          <label className="min-w-0 text-sm font-bold">Audio language
            <select className="vs-input mt-1 block max-w-full" value={language} onChange={(event) => { stopSpeech(); setLanguage(event.target.value); }}>
              {LANGUAGES_23.map((item) => <option value={item.code} key={item.code}>{formatDropdownLanguageLabel(item)}</option>)}
            </select>
          </label>
          <button type="button" className={primary} disabled={!speaking && !audioReady} onClick={() => { if (speaking) stopSpeech(); else void speak(); }}>
            <Volume2 className="h-4 w-4 shrink-0" aria-hidden="true" />{speaking ? 'Stop audio' : 'Explain Prescription Aloud (24 kHz)'}
          </button>
        </div>
        <p className="my-2 text-sm text-[var(--ink-secondary)]">{prescriptionSpeech(result, language) ?? result.patient_voice_summary}</p>
        <div className="my-4 flex flex-wrap gap-2" aria-label="Output format">
          {VIEWS.map((option) => <button type="button" key={option} className={view === option ? primary : secondary} aria-pressed={view === option} onClick={() => setView(option)}>{option}</button>)}
          <button type="button" className={secondary} onClick={() => void navigator.clipboard.writeText(shownText).then(() => toast('Copied'), () => toast('Clipboard is unavailable'))}>Copy</button>
          <button type="button" className={secondary} onClick={() => window.print()}>Print review</button>
          <button type="button" className={secondary} onClick={() => download(exportOpdCsv(result), 'csv')}>.csv</button>
          <button type="button" className={secondary} onClick={() => download(exportScheduleH1Csv(result), 'h1-register.csv')}>Schedule H1 .csv</button>
          <button type="button" className={secondary} onClick={() => download(exportOpdXlsx(result), 'xlsx')}>.xlsx</button>
          <button type="button" className={secondary} onClick={() => download(new Blob([opdReportJson(result)], { type: 'application/json' }), 'json')}>.json</button>
          <button type="button" className={secondary} onClick={() => download(new Blob([JSON.stringify(buildClientAbdmFhirBundle(result), null, 2)], { type: 'application/json' }), 'fhir-r4.json')}>ABDM FHIR R4</button>
        </div>
        <pre className="max-h-72 overflow-y-auto whitespace-pre-wrap break-words rounded-xl bg-[var(--bg-subtle)] p-4 text-xs">{shownText || 'No readable text.'}</pre>
        </>}
      </section>}
    </div></div>
  );
}

function MedicineFormIcon({ form }: { form: string }) {
  const Icon = /inject/i.test(form) ? Syringe : /syrup|drop|solution/i.test(form) ? Droplets :
    /tablet|capsule/i.test(form) ? Pill : null;
  return Icon ? <Icon size={15} className="opd-form-icon" aria-hidden="true" /> : null;
}
