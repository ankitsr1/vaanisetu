import { useEffect, useRef, useState } from 'react';
import { ClipboardCheck, FileImage, ScanLine, Volume2 } from 'lucide-react';
import { usePlatform } from '../context/usePlatform';
import { formatDropdownLanguageLabel, LANGUAGES_23 } from '../data/languages';
import { HttpStatusError } from '../lib/apiClient';
import { exportOpdCsv, exportOpdXlsx, medicineHeaders, medicineRows, opdReportJson, sampleImage, sampleResult } from '../lib/opdPrescription';
import type { MedicineCandidate, OpdResult } from '../lib/opdPrescription';

type View = 'Clean Text' | 'Key-Value' | 'JSON';
const VIEWS: View[] = ['Clean Text', 'Key-Value', 'JSON'];
const SUPPORTED_IMAGES = ['image/png', 'image/jpeg', 'image/webp'];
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

function CatalogAlternatives({ items }: { items: MedicineCandidate[] }) {
  return <details className="mt-2 text-xs text-[var(--ink-secondary)]">
    <summary className="cursor-pointer font-semibold">Other catalog candidates</summary>
    <ul className="mt-2 grid gap-1">
      {items.map((item) => <li className="rounded-lg bg-[var(--bg-subtle)] p-2" key={[item.brand, item.dosage_form, item.generic_salt].join('|')}>
        <strong>{item.brand}</strong>
        <span className="block">{[item.dosage_form, item.generic_salt].filter(Boolean).join(' · ')}</span>
      </li>)}
    </ul>
  </details>;
}

export function OpdPrescriptionPage() {
  const { api, audio, backendStatus, targetLang, toast } = usePlatform();
  const [result, setResult] = useState<OpdResult | null>(null);
  const [sample, setSample] = useState(false);
  const [busy, setBusy] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [error, setError] = useState('');
  const [view, setView] = useState<View>('Key-Value');
  const [language, setLanguage] = useState(targetLang);
  const [uploaded, setUploaded] = useState<{ url: string; name: string } | null>(null);
  const [showEnhanced, setShowEnhanced] = useState(false);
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
    setUploaded(file && url ? { url, name: file.name } : null);
    setShowEnhanced(false);
  };

  const scan = async (input: File | 'sample') => {
    abortRef.current?.abort();
    stopSpeech();
    setError('');
    setResult(null);
    setSample(false);
    setBusy(false);
    if (input !== 'sample' && (!SUPPORTED_IMAGES.includes(input.type) || input.size > 15 * 1024 * 1024)) {
      setError('Choose a still JPEG, PNG or WebP photo up to 15 MiB.');
      return;
    }
    setPreview(input === 'sample' ? null : input);
    if (backendStatus === 'preview') {
      setError('Live scanning is unavailable. You can open the sample results below.');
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
      const scanned = await api.scanOpdPrescription(photo, ctrl.signal);
      if (!ctrl.signal.aborted) setResult(scanned);
    } catch (failure) {
      if (!ctrl.signal.aborted) {
        const unavailable = failure instanceof HttpStatusError && (failure.status === 404 || failure.status >= 500);
        setError(unavailable ? 'Live scanning is unavailable. You can open the sample results below.' :
          'The scan could not be completed. Try a clear photo of the entire sheet.');
      }
    } finally {
      if (!ctrl.signal.aborted) setBusy(false);
    }
  };

  const speak = async () => {
    if (!result || speaking) return;
    const ctrl = new AbortController();
    audioRef.current = ctrl;
    setSpeaking(true);
    try {
      audio.ensureContext();
      let text = result.patient_voice_summary;
      if (language !== 'en') {
        const translation = await api.translateStudioText({
          text, src_lang: 'en', target_lang: language, mode: 'translate', domain: 'medical', tone: 'neutral',
        }, ctrl.signal);
        text = translation.output_text;
      }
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
  const shownText = !result ? '' : view === 'JSON' ? opdReportJson(result) : view === 'Clean Text'
    ? result.clean_text : fields.map(([key, value]) => fieldLabel(key) + ' — ' + (value || 'Unreadable')).join('\n');
  const enhancedPreview = result?.enhanced_preview_b64;
  const previewSource = showEnhanced && enhancedPreview ? 'data:image/jpeg;base64,' + enhancedPreview : uploaded?.url ?? sampleImage;
  const previewLabel = showEnhanced && enhancedPreview ? 'Enhanced full sheet' : uploaded ? 'Uploaded full sheet' : 'Synthetic low-resolution full-page OPD sample';

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6 sm:py-12 text-[var(--ink-primary)]">
      <div className="vs-card grid min-w-0 gap-6 p-5 sm:p-8 md:grid-cols-[minmax(0,1fr)_minmax(0,0.5fr)]">
        <section className="min-w-0 self-center" aria-labelledby="opd-title">
          <div className="mb-3 inline-flex max-w-full items-center gap-2 rounded-lg bg-[var(--brand-emerald-soft)] px-3 py-2 text-xs font-semibold">
            <ScanLine className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>Full-Page Mode · No Cropping · 15–30 DPI Enhancement</span>
          </div>
          <h1 id="opd-title" className="font-display text-4xl leading-tight sm:text-6xl">Handwritten OPD prescriptions</h1>
          <p className="my-4 max-w-lg text-sm leading-6 text-[var(--ink-secondary)]">
            Upload the complete sheet to review extracted fields and compare handwritten medicine names with Indian catalog candidates.
          </p>
          <div className="flex flex-wrap gap-2">
            <label className={primary + ' cursor-pointer'}>
              <FileImage className="h-4 w-4" aria-hidden="true" /> Upload complete sheet
              <input className="sr-only" aria-label="Upload complete prescription sheet" type="file" accept={SUPPORTED_IMAGES.join(',')} onChange={(event) => {
                const file = event.currentTarget.files?.[0];
                event.currentTarget.value = '';
                if (file) void scan(file);
              }} />
            </label>
            <button type="button" className={secondary} disabled={busy || backendStatus === 'preview'} onClick={() => void scan('sample')}>Scan 20 DPI sample</button>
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
          <p className="mt-3 text-xs text-[var(--ink-muted)]">One JPEG, PNG or WebP image · up to 15 MiB</p>
          {busy && <p className="mt-3 text-sm" role="status">Scanning the full sheet…</p>}
          {error && <p className="mt-3 text-sm font-semibold" role="alert">{error}</p>}
        </section>
        <figure className="flex min-w-0 flex-col items-center justify-center rounded-2xl bg-[var(--bg-subtle)] p-4">
          <img className="max-h-64 max-w-full rounded border border-[var(--border-hairline)] object-contain shadow-sm" src={previewSource} alt={previewLabel} />
          <figcaption className="mt-2 max-w-full break-all text-center text-xs text-[var(--ink-muted)]">
            {uploaded ? <><span>{uploaded.name}</span><span className="block">Full-Page · No Cropping</span></> : '20 DPI sample · fictional training sheet'}
          </figcaption>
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
        <div className="overflow-x-auto rounded-xl border border-[var(--border-hairline)]" tabIndex={0} role="region" aria-label="Medicine catalog candidates">
          <table className="w-full min-w-[740px] text-left text-sm">
            <thead className="bg-[var(--bg-subtle)]">
              <tr>{medicineHeaders.map((heading) => <th scope="col" className="p-3" key={heading}>{heading}</th>)}</tr>
            </thead>
            <tbody>{medicineRows(result).map((row, index) => (
              <tr className="border-t border-[var(--border-hairline)]" key={index}>
                {row.map((cell, cellIndex) => <td key={cellIndex} className="max-w-[14rem] break-words p-3 align-top">
                  {cellIndex === 7 ? <span className="rounded-md bg-[var(--bg-subtle)] p-1 text-xs font-semibold">{cell}</span> : cell || '—'}
                  {cellIndex === 1 && result.medicines[index].alternatives?.length ? <CatalogAlternatives items={result.medicines[index].alternatives ?? []} /> : null}
                </td>)}
              </tr>
            ))}</tbody>
          </table>
        </div>
        <div className="my-4 rounded-xl bg-[var(--bg-subtle)] p-4">
          <h3 className="text-sm font-bold">Missing / Unreadable Information</h3>
          <p className="mt-1 break-words text-sm text-[var(--ink-secondary)]">{result.missing_fields.length ? result.missing_fields.map(fieldLabel).join(' · ') : 'None flagged'}</p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <label className="min-w-0 text-sm font-bold">Audio language
            <select className="vs-input mt-1 block max-w-full" value={language} onChange={(event) => { stopSpeech(); setLanguage(event.target.value); }}>
              {LANGUAGES_23.map((item) => <option value={item.code} key={item.code}>{formatDropdownLanguageLabel(item)}</option>)}
            </select>
          </label>
          <button type="button" className={primary} onClick={() => { if (speaking) stopSpeech(); else void speak(); }}>
            <Volume2 className="h-4 w-4 shrink-0" aria-hidden="true" />{speaking ? 'Stop audio' : 'Explain Prescription Aloud (24 kHz)'}
          </button>
        </div>
        <p className="my-2 text-sm text-[var(--ink-secondary)]">{result.patient_voice_summary}</p>
        <div className="my-4 flex flex-wrap gap-2" aria-label="Output format">
          {VIEWS.map((option) => <button type="button" key={option} className={view === option ? primary : secondary} aria-pressed={view === option} onClick={() => setView(option)}>{option}</button>)}
          <button type="button" className={secondary} onClick={() => void navigator.clipboard.writeText(shownText).then(() => toast('Copied'), () => toast('Clipboard is unavailable'))}>Copy</button>
          <button type="button" className={secondary} onClick={() => download(exportOpdCsv(result), 'csv')}>.csv</button>
          <button type="button" className={secondary} onClick={() => download(exportOpdXlsx(result), 'xlsx')}>.xlsx</button>
          <button type="button" className={secondary} onClick={() => download(new Blob([opdReportJson(result)], { type: 'application/json' }), 'json')}>.json</button>
        </div>
        <pre className="max-h-72 overflow-y-auto whitespace-pre-wrap break-words rounded-xl bg-[var(--bg-subtle)] p-4 text-xs">{shownText || 'No readable text.'}</pre>
      </section>}
    </div>
  );
}
