import React, { useEffect, useRef, useState } from 'react';
import { Check, Code2, UploadCloud } from 'lucide-react';
import { LANGUAGES_23, getLanguageMeta } from '../data/languages';
import { usePlatform } from '../context/PlatformContext';
import { isAbortError } from '../lib/apiClient';
import { preprocessImageForOcr } from '../lib/imagePreprocess';
import { DocBBoxField, DocResultAndExportPanel } from '../components/doc/DocResultAndExportPanel';
import {
  DOC_SAMPLES,
  DocPillar,
  TEMPLATES_12,
  buildPreviewPillarOutput,
  extractDocQualityBadges,
  mapBackendFieldsToBBox,
  resolveTemplateForDocCategory,
  splitSpeechChunks,
} from '../data/docSamples';

function buildVirtualTextFile(templateName: string, content: string): File {
  const slug = templateName.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
  return new File([content], `${slug || 'document'}.txt`, { type: 'text/plain' });
}

export const DocumentAiPage: React.FC = () => {
  const { targetLang, setTargetLang, backendStatus, api, audio, toast } = usePlatform();
  const [pillar, setPillar] = useState<DocPillar>('parse');
  const [redactPii, setRedactPii] = useState(true);
  const [translateDoc, setTranslateDoc] = useState(true);
  const [selectedTemplate, setSelectedTemplate] = useState<string>('OPD Prescription');
  const [lastFile, setLastFile] = useState<File | null>(null);
  const [fields, setFields] = useState<DocBBoxField[]>(DOC_SAMPLES['OPD Prescription'].fields);
  const [activeFieldId, setActiveFieldId] = useState('patient');
  const [extractedMd, setExtractedMd] = useState(DOC_SAMPLES['OPD Prescription'].raw);
  const [translatedMd, setTranslatedMd] = useState(
    targetLang === 'en'
      ? DOC_SAMPLES['OPD Prescription'].raw
      : targetLang === 'ta'
        ? DOC_SAMPLES['OPD Prescription'].translatedTa
        : DOC_SAMPLES['OPD Prescription'].translatedHi,
  );
  const [pillarBanner, setPillarBanner] = useState('');
  const [qaQuestion, setQaQuestion] = useState('');
  const [qaAnswer, setQaAnswer] = useState('');
  const [qaLoading, setQaLoading] = useState(false);
  const [speakingState, setSpeakingState] = useState<'idle' | 'loading' | 'playing'>('idle');
  const [loading, setLoading] = useState(false);
  const [showApiModal, setShowApiModal] = useState(false);
  const [pagePreviewUrl, setPagePreviewUrl] = useState<string>('');
  const [docBadges, setDocBadges] = useState<string[]>([]);
  const [detectedTemplateId, setDetectedTemplateId] = useState<string>('');
  const [dragActive, setDragActive] = useState(false);
  const speakSessionRef = useRef(0);
  const lastFileKeyRef = useRef('');
  const clientOptBadgeRef = useRef('');
  const activeDocReqRef = useRef<AbortController | null>(null);
  const speakAbortRef = useRef<AbortController | null>(null);
  const fileDropTokenRef = useRef(0);

  useEffect(() => {
    return () => {
      activeDocReqRef.current?.abort();
      speakAbortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    return () => {
      if (pagePreviewUrl.startsWith('blob:') && typeof URL.revokeObjectURL === 'function') {
        URL.revokeObjectURL(pagePreviewUrl);
      }
    };
  }, [pagePreviewUrl]);

  const tgtMeta = getLanguageMeta(targetLang);
  const activeSample = DOC_SAMPLES[selectedTemplate] ?? DOC_SAMPLES['OPD Prescription'];

  useEffect(() => {
    if (lastFile) {
      const nextKey = `${lastFile.name}:${lastFile.size}:${targetLang}:${String(redactPii)}:${String(translateDoc)}`;
      if (lastFileKeyRef.current && lastFileKeyRef.current !== nextKey && backendStatus === 'live') {
        lastFileKeyRef.current = nextKey;
        const sample = DOC_SAMPLES[selectedTemplate] ?? DOC_SAMPLES['OPD Prescription'];
        activeDocReqRef.current?.abort();
        const ctrl = new AbortController();
        activeDocReqRef.current = ctrl;
        void api
          .processDocument(lastFile, {
            targetLang,
            domain: sample.domain,
            redactPii,
            translate: translateDoc,
            pillar,
            templateId: detectedTemplateId || 'auto',
            extractedMarkdown: extractedMd,
            signal: ctrl.signal,
          })
          .then((res) => {
            if (ctrl.signal.aborted || activeDocReqRef.current !== ctrl) return;
            const md = String(res.markdown || res.raw_text || extractedMd);
            const tx = String(res.translated_markdown || res.translated_text || '');
            const schemaEntries = Object.entries((res.extracted as Record<string, unknown>) || {});
            setExtractedMd(md);
            if (pillar === 'extract' && schemaEntries.length > 0) {
              const summary = schemaEntries
                .map(([k, v]) => `- **${k}**: ${v === null ? 'null' : String(v)}`)
                .join('\n');
              setTranslatedMd(
                `### Schema Extraction (${String(res.template_id || detectedTemplateId || sample.templateId)})\n${summary}\n\n---\n${md}`,
              );
            } else if (tx) {
              setTranslatedMd(tx);
            } else if (!translateDoc || targetLang === 'en') {
              setTranslatedMd(md);
            }
          })
          .catch((err) => {
            if (ctrl.signal.aborted || isAbortError(err)) return;
            toast(err instanceof Error ? err.message : 'Unable to refresh uploaded file translation');
          });
        return () => {
          ctrl.abort();
        };
      }
      return;
    }
    const sample = DOC_SAMPLES[selectedTemplate];
    if (!sample) return;
    const rawForRedact = redactPii ? sample.raw : sample.unredactedRaw;
    setExtractedMd(rawForRedact);
    if (pillar !== 'parse' && pillar !== 'translate') return;

    if (!translateDoc || targetLang === 'en') {
      setTranslatedMd(rawForRedact);
      return;
    }
    if (targetLang === 'ta') {
      setTranslatedMd(sample.translatedTa);
      return;
    }
    if (targetLang === 'hi') {
      setTranslatedMd(sample.translatedHi);
      return;
    }
    if (backendStatus === 'live') {
      const ctrl = new AbortController();
      void api
        .translateStudioText(
          {
            text: rawForRedact,
            src_lang: 'en',
            target_lang: targetLang,
            mode: 'translate',
            domain: sample.domain,
            tone: 'polite',
          },
          ctrl.signal,
        )
        .then((res) => {
          if (!ctrl.signal.aborted && res.output_text) {
            setTranslatedMd(res.output_text);
          }
        })
        .catch((err) => {
          if (ctrl.signal.aborted || isAbortError(err)) return;
          setTranslatedMd(`${rawForRedact}\n\n[${tgtMeta.nativeName} · ${err instanceof Error ? err.message : 'Translation pending'}]`);
        });
      return () => {
        ctrl.abort();
      };
    }
    setTranslatedMd(`${rawForRedact}\n\n[${tgtMeta.nativeName} · ${tgtMeta.name} Output]`);
  }, [targetLang, selectedTemplate, redactPii, translateDoc, backendStatus, pillar, lastFile, api, tgtMeta.name, tgtMeta.nativeName, detectedTemplateId]);

  const applyBackendPillarResult = (
    targetPillar: DocPillar,
    res: Record<string, unknown>,
    sample: typeof activeSample,
    hasUploadedFile: boolean,
  ) => {
    const nextFields = mapBackendFieldsToBBox(res, sample.fields, !hasUploadedFile);
    setFields(nextFields);
    if (nextFields[0]) setActiveFieldId(nextFields[0].id);
    const badges = extractDocQualityBadges(res);
    const mergedBadges = clientOptBadgeRef.current
      ? [clientOptBadgeRef.current, ...badges.filter((b) => b !== clientOptBadgeRef.current)]
      : badges;
    if (mergedBadges.length > 0) setDocBadges(mergedBadges);
    const resolvedTpl =
      typeof res.template_id === 'string' && res.template_id
        ? res.template_id
        : resolveTemplateForDocCategory(
            typeof res.doc_category === 'string'
              ? res.doc_category
              : typeof res.predicted_type === 'string'
                ? res.predicted_type
                : undefined,
            sample.templateId,
          );
    if (hasUploadedFile && resolvedTpl) {
      setDetectedTemplateId(resolvedTpl);
    }
    const previews = Array.isArray(res.page_previews) ? (res.page_previews as Array<Record<string, unknown>>) : [];
    if (previews[0]?.data_b64) {
      const mime = String(previews[0].mime || 'image/jpeg');
      setPagePreviewUrl(`data:${mime};base64,${String(previews[0].data_b64)}`);
    }

    if (targetPillar === 'extract') {
      const schemaEntries = Object.entries((res.extracted as Record<string, unknown>) || {});
      const mdFromRes = String(res.markdown || extractedMd);
      const summary = schemaEntries.map(([k, v]) => `- **${k}**: ${v === null ? 'null' : String(v)}`).join('\n');
      const banner = `Extract (${String(res.template_id || sample.templateId)}) · ${String(res.fields_found ?? schemaEntries.length)}/${String(res.fields_total ?? schemaEntries.length)} grounded fields`;
      setPillarBanner(banner);
      setExtractedMd(mdFromRes);
      setTranslatedMd(summary ? `### Schema Extraction (${String(res.template_id || sample.templateId)})\n${summary}\n\n---\n${mdFromRes}` : mdFromRes);
      return banner;
    }

    if (targetPillar === 'classify') {
      const pred = String(res.predicted_type || sample.classification.predictedType);
      const confPct = Math.round(Number(res.confidence ?? sample.classification.confidence) * 100);
      const reason = String(res.reasoning || sample.classification.reasoning);
      const signals = Array.isArray(res.matched_signals) ? (res.matched_signals as string[]).join(', ') : '';
      const scores = Array.isArray(res.scores)
        ? (res.scores as Array<{ type?: string; confidence?: number }>)
            .slice(0, 4)
            .map((s) => `- \`${s.type}\`: ${Math.round(Number(s.confidence ?? 0) * 100)}%`)
            .join('\n')
        : '';
      const banner = `Classified: ${pred} (${confPct}% confidence)${signals ? ` · Signals: ${signals}` : ''}`;
      setPillarBanner(banner);
      setTranslatedMd(`### Classification Verdict: \`${pred}\` (${confPct}%)\n**Reasoning:** ${reason}\n\n${scores ? `**Top Scores:**\n${scores}\n\n` : ''}${extractedMd}`);
      return banner;
    }

    if (targetPillar === 'split') {
      const segs = Array.isArray(res.segments) ? (res.segments as Array<Record<string, unknown>>) : [];
      const segCount = Number(res.segment_count ?? segs.length);
      const segList = segs
        .map(
          (s, idx) =>
            `${idx + 1}. **${String(s.doc_type || 'document')}** (Pages ${String(s.start_page ?? 1)}–${String(s.end_page ?? 1)} · ${Math.round(Number(s.confidence ?? 0.95) * 100)}%)\n   - ${String(s.summary || '')}`,
        )
        .join('\n');
      const banner = `Split Bundle Complete · ${segCount} segment${segCount === 1 ? '' : 's'} detected (${String(res.total_pages ?? 1)} page(s))`;
      setPillarBanner(banner);
      setTranslatedMd(segList ? `### Logical Document Segments (${segCount})\n${segList}` : String(res.markdown || extractedMd));
      return banner;
    }

    if (targetPillar === 'translate') {
      const translations = (res.translations && typeof res.translations === 'object' ? res.translations : {}) as Record<
        string,
        Record<string, unknown>
      >;
      const langRes = translations[targetLang] || Object.values(translations)[0] || {};
      const outMd = String(langRes.translated_markdown || langRes.translated_text || res.source_markdown || translatedMd);
      const srcMd = String(res.source_markdown || extractedMd);
      const banner = `Batch Translate → ${tgtMeta.name} (${targetLang}) · ${String(langRes.mt_ms ?? res.total_ms ?? 'OK')} ms · 0 B stored`;
      setPillarBanner(banner);
      setExtractedMd(srcMd);
      setTranslatedMd(outMd);
      return banner;
    }

    const md = String(res.markdown || res.raw_text || extractedMd);
    const tx = String(res.translated_markdown || res.translated_text || md);
    const banner = `Parsed Layout (${String(res.doc_category || sample.domain)}) · Redacted ${String(res.redacted_count ?? 0)} PII · 0 B stored`;
    setPillarBanner(banner);
    setExtractedMd(md);
    setTranslatedMd(tx);
    return banner;
  };

  const executePillar = async (nextPillar: DocPillar, overrideFile?: File | null) => {
    activeDocReqRef.current?.abort();
    const reqCtrl = new AbortController();
    activeDocReqRef.current = reqCtrl;
    setPillar(nextPillar);
    const fileToSend = overrideFile !== undefined ? overrideFile : lastFile;
    const sample = activeSample;
    const activeSourceText = redactPii ? sample.raw : sample.unredactedRaw;
    const textPayload = lastFile ? extractedMd : activeSourceText;

    if (backendStatus === 'live') {
      setLoading(true);
      setPillarBanner(`Running ${nextPillar.toUpperCase()} pipeline on Live AI...`);
      try {
        const lowerName = fileToSend?.name.toLowerCase() ?? '';
        const useSse =
          nextPillar === 'parse' &&
          Boolean(fileToSend) &&
          (lowerName.endsWith('.pdf') || lowerName.endsWith('.zip')) &&
          typeof api.processDocumentStream === 'function';

        const res = useSse && fileToSend
          ? await api.processDocumentStream(
              fileToSend,
              {
                targetLang,
                domain: sample.domain,
                redactPii,
                translate: translateDoc,
                signal: reqCtrl.signal,
              },
              (pageEv) => {
                if (reqCtrl.signal.aborted) return;
                if (pageEv.preview?.data_b64) {
                  setPagePreviewUrl(
                    `data:${String(pageEv.preview.mime || 'image/jpeg')};base64,${String(pageEv.preview.data_b64)}`,
                  );
                }
                if (Array.isArray(pageEv.boxes) && pageEv.boxes.length > 0) {
                  const partialFields = mapBackendFieldsToBBox(
                    { bounding_boxes: pageEv.boxes },
                    sample.fields,
                    false,
                  );
                  setFields(partialFields);
                  if (partialFields[0]) setActiveFieldId(partialFields[0].id);
                }
                if (pageEv.text) {
                  setExtractedMd((prev) =>
                    pageEv.page === 1 || !prev
                      ? String(pageEv.text)
                      : `${prev}\n\n---\n\n${String(pageEv.text)}`,
                  );
                }
                setPillarBanner(
                  `Streaming Page ${String(pageEv.page)}/${String(pageEv.total_pages)} (${String(pageEv.elapsed_ms ?? '...')} ms) · ${String(pageEv.ocr_engine || 'parallel')}`,
                );
              },
            )
          : await api.processDocument(
              fileToSend ?? buildVirtualTextFile(selectedTemplate, textPayload),
              {
                targetLang,
                domain: sample.domain,
                redactPii,
                translate: translateDoc,
                pillar: nextPillar,
                templateId: fileToSend ? detectedTemplateId || 'auto' : sample.templateId,
                extractedMarkdown: textPayload,
                signal: reqCtrl.signal,
              },
            );
        if (reqCtrl.signal.aborted || activeDocReqRef.current !== reqCtrl) return;
        const banner = applyBackendPillarResult(nextPillar, res, sample, Boolean(fileToSend));
        toast(banner);
        if (activeDocReqRef.current === reqCtrl) {
          setLoading(false);
        }
        return;
      } catch (err) {
        if (reqCtrl.signal.aborted || isAbortError(err) || activeDocReqRef.current !== reqCtrl) {
          return;
        }
        const msg = err instanceof Error ? err.message : 'Live processing error';
        toast(msg);
        if (fileToSend) {
          setFields([]);
          setExtractedMd('');
          setTranslatedMd(`Upload Error: ${msg}`);
          setQaAnswer('');
          setPagePreviewUrl('');
          setPillarBanner(`Upload Error: ${msg}`);
          if (activeDocReqRef.current === reqCtrl) {
            setLoading(false);
          }
          return;
        }
      }
      if (reqCtrl.signal.aborted || activeDocReqRef.current !== reqCtrl) return;
      setLoading(false);
    }

    const preview = buildPreviewPillarOutput(nextPillar, sample, textPayload, targetLang, tgtMeta.name);
    setFields(preview.fields);
    setPillarBanner(preview.banner);
    setTranslatedMd(preview.mdOut);
    toast(preview.banner);
  };

  const loadSample = (name: string) => {
    activeDocReqRef.current?.abort();
    setLoading(false);
    setSelectedTemplate(name);
    lastFileKeyRef.current = '';
    clientOptBadgeRef.current = '';
    setDetectedTemplateId('');
    setLastFile(null);
    setPagePreviewUrl('');
    setDocBadges([]);
    setPillar('parse');
    setPillarBanner('');
    const sample = DOC_SAMPLES[name] ?? DOC_SAMPLES['OPD Prescription'];
    const rawText = redactPii ? sample.raw : sample.unredactedRaw;
    setFields(sample.fields);
    if (sample.fields[0]) setActiveFieldId(sample.fields[0].id);
    setExtractedMd(rawText);
    setTranslatedMd(targetLang === 'en' ? rawText : targetLang === 'ta' ? sample.translatedTa : targetLang === 'hi' ? sample.translatedHi : rawText);
    setQaAnswer('');
    toast(`Loaded Indian sample template: ${name}`);
  };

  const handleFile = async (file?: File) => {
    if (!file) return;
    fileDropTokenRef.current += 1;
    const dropToken = fileDropTokenRef.current;
    activeDocReqRef.current?.abort();
    const prep = await preprocessImageForOcr(file);
    if (fileDropTokenRef.current !== dropToken) return;
    const readyFile = prep.file;
    lastFileKeyRef.current = `${readyFile.name}:${readyFile.size}:${targetLang}:${String(redactPii)}:${String(translateDoc)}`;
    setDetectedTemplateId('');
    setLastFile(readyFile);
    if (prep.optimized) {
      const optBadge = `Canvas ${prep.originalWidth}×${prep.originalHeight}→${prep.outputWidth}×${prep.outputHeight} (-${prep.savedPercent}% bytes)`;
      clientOptBadgeRef.current = optBadge;
      setDocBadges([optBadge]);
      toast(`Client Canvas Optimized (-${prep.savedPercent}% payload)`);
    } else {
      clientOptBadgeRef.current = '';
      setDocBadges([]);
    }
    if (readyFile.type.startsWith('image/') && typeof URL.createObjectURL === 'function') {
      setPagePreviewUrl(URL.createObjectURL(readyFile));
    } else {
      setPagePreviewUrl('');
    }
    await executePillar(pillar, readyFile);
  };

  const handleAskDoc = async () => {
    if (!qaQuestion.trim()) return;
    audio.ensureContext();
    setQaLoading(true);
    if (backendStatus === 'live') {
      try {
        const res = await api.qaDocument({
          extracted_markdown: extractedMd,
          translated_markdown: translatedMd,
          question: qaQuestion,
          target_lang: targetLang,
          speak_answer: true,
        });
        setQaAnswer(res.answer);
        if (res.audio_wav_b64) audio.playBase64Wav(res.audio_wav_b64);
        setQaLoading(false);
        return;
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Grounded Q&A failed';
        toast(msg);
        if (lastFile) {
          setQaAnswer(`Q&A Error: ${msg}`);
          setQaLoading(false);
          return;
        }
      }
    }
    setQaAnswer(`Grounded Answer (${tgtMeta.name}): ${activeSample.qaHint}`);
    setQaLoading(false);
  };

  const handleStopSpeaking = () => {
    speakSessionRef.current += 1;
    speakAbortRef.current?.abort();
    audio.stopPlayback();
    setSpeakingState('idle');
  };

  const handleReadAloud = async () => {
    if (speakingState !== 'idle') {
      handleStopSpeaking();
      return;
    }

    // Unlock WebAudio synchronously inside the click gesture before any async fetch
    audio.ensureContext();
    const rawToSpeak = pillar !== 'parse' || translateDoc ? translatedMd : extractedMd;
    const chunks = splitSpeechChunks(rawToSpeak);
    if (chunks.length === 0) {
      toast('Nothing to read aloud yet — load or extract a document first.');
      return;
    }

    if (backendStatus === 'live') {
      const sessionId = ++speakSessionRef.current;
      speakAbortRef.current?.abort();
      const speakCtrl = new AbortController();
      speakAbortRef.current = speakCtrl;
      setSpeakingState('loading');
      toast(`Synthesizing 24 kHz ${tgtMeta.nativeName} voice...`);
      try {
        for (let i = 0; i < chunks.length; i++) {
          if (speakSessionRef.current !== sessionId || speakCtrl.signal.aborted) return;
          const blob = await api.speakDocument(
            { text: chunks[i], target_lang: targetLang },
            speakCtrl.signal,
          );
          if (speakSessionRef.current !== sessionId || speakCtrl.signal.aborted) return;
          const buf = await blob.arrayBuffer();
          if (speakSessionRef.current !== sessionId || speakCtrl.signal.aborted) return;
          setSpeakingState('playing');
          const isLast = i === chunks.length - 1;
          await audio.playWavBuffer(buf, () => {
            if (isLast && speakSessionRef.current === sessionId) {
              setSpeakingState('idle');
            }
          });
        }
        toast(`Reading document aloud in ${tgtMeta.name} (24 kHz)`);
        return;
      } catch (err) {
        if (speakCtrl.signal.aborted || isAbortError(err)) {
          setSpeakingState('idle');
          return;
        }
        setSpeakingState('idle');
        toast(err instanceof Error ? `Read Aloud error: ${err.message}` : 'Read Aloud synthesis failed');
        return;
      }
    }

    toast(`24 kHz Voice Read-Aloud (${tgtMeta.nativeName}) — connect RTX server via start_vaanisetu_gpu.bat for live audio`);
  };

  const downloadBlob = (content: BlobPart, filename: string, mime: string) => {
    const blob = content instanceof Blob ? content : new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
    toast(`Exported ${filename} cleanly from RAM (0 B server storage)`);
  };

  const handleExportFormat = async (fmt: 'csv' | 'xlsx' | 'docx' | 'md' | 'json') => {
    const slug = selectedTemplate.toLowerCase().replace(/[^a-z0-9]+/g, '_') || 'vaanisetu_document';
    const csvRows = fields.map((f) => `${JSON.stringify(f.label)},${JSON.stringify(f.value)},${f.confidence}`);
    const csvText = ['Field,Value,Confidence', ...csvRows].join('\n');
    const fieldsDict = Object.fromEntries(fields.map((f) => [f.label, f.value]));
    const activeDocMd = pillar !== 'parse' || translateDoc ? translatedMd : extractedMd;

    if ((fmt === 'docx' || fmt === 'xlsx') && backendStatus === 'live') {
      try {
        const blob = await api.exportDocument({
          export_format: fmt,
          filename: slug,
          target_lang: targetLang,
          target_language_name: tgtMeta.name,
          doc_category: activeSample.classification.predictedType,
          markdown: activeDocMd,
          csv: csvText,
          fields: fieldsDict,
        });
        const mime =
          fmt === 'xlsx'
            ? 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            : 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
        downloadBlob(blob, `${slug}_${targetLang}.${fmt}`, mime);
        return;
      } catch (err) {
        toast(err instanceof Error ? err.message : `${fmt.toUpperCase()} export fallback used`);
      }
    }

    if (fmt === 'csv' || fmt === 'xlsx') {
      downloadBlob(csvText, `${slug}.csv`, 'text/csv');
    } else if (fmt === 'md' || fmt === 'docx') {
      downloadBlob(activeDocMd, `${slug}_${targetLang}.md`, 'text/markdown');
    } else {
      downloadBlob(JSON.stringify({ template: selectedTemplate, pillar, fields, extractedMd, translatedMd }, null, 2), `${slug}_bbox.json`, 'application/json');
    }
  };

  return (
    <div className="mx-auto max-w-[1260px] px-4 py-8 sm:px-6">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            5-Pillar Sovereign Document AI · GLM-OCR + Stage-0 Office + Indian Checksums
          </span>
          <h1 className="font-display mt-1 text-3xl sm:text-5xl" style={{ color: 'var(--ink-primary)' }}>
            Parse, Extract, Classify, Split &amp; Translate
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="doc-pii-pill"
            onClick={() => setRedactPii((v) => !v)}
            className="inline-flex h-10 items-center gap-2 rounded-xl border px-3.5 text-xs font-bold leading-none transition"
            style={{
              background: redactPii ? 'var(--brand-emerald-soft)' : 'var(--bg-subtle)',
              borderColor: redactPii ? 'var(--brand-emerald)' : 'var(--border-hairline)',
              color: redactPii ? 'var(--brand-emerald)' : 'var(--ink-secondary)',
            }}
          >
            <Check className="h-3.5 w-3.5 shrink-0" />
            <span className="whitespace-nowrap">DPDP PII Redaction</span>
          </button>

          <button
            type="button"
            data-testid="doc-translate-pill"
            onClick={() => setTranslateDoc((v) => !v)}
            className="inline-flex h-10 items-center gap-2 rounded-xl border px-3.5 text-xs font-bold leading-none transition"
            style={{
              background: translateDoc ? 'var(--ink-primary)' : 'var(--bg-subtle)',
              borderColor: translateDoc ? 'transparent' : 'var(--border-hairline)',
              color: translateDoc ? 'var(--bg-canvas)' : 'var(--ink-secondary)',
            }}
          >
            <Check className="h-3.5 w-3.5 shrink-0" />
            <span className="indic-safe whitespace-nowrap leading-none">
              Translate ({tgtMeta.nativeName})
            </span>
          </button>

          <select
            aria-label="Document translation target language"
            value={targetLang}
            onChange={(e) => setTargetLang(e.target.value)}
            className="vs-select !w-auto text-xs font-semibold"
          >
            {LANGUAGES_23.map((l) => (
              <option key={l.code} value={l.code}>
                {l.nativeName} · {l.name}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => setShowApiModal(true)}
            className="inline-flex items-center gap-1.5 rounded-full border px-3.5 py-2 text-xs font-semibold"
            style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
          >
            <Code2 className="h-3.5 w-3.5" /> View API Code
          </button>
        </div>
      </div>

      {/* 5-Pillar Mode Selector — Actually runs live/preview execution on click */}
      <div className="mb-5 flex flex-wrap gap-2">
        {(
          [
            ['parse', 'Parse'],
            ['extract', 'Extract (Schema)'],
            ['classify', 'Classify'],
            ['split', 'Split Bundle'],
            ['translate', 'Batch Translate'],
          ] as Array<[DocPillar, string]>
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => void executePillar(id)}
            className="rounded-full border px-4 py-2 text-xs font-bold transition"
            style={{
              background: pillar === id ? 'var(--ink-primary)' : 'var(--bg-surface)',
              color: pillar === id ? 'var(--bg-canvas)' : 'var(--ink-secondary)',
              borderColor: pillar === id ? 'transparent' : 'var(--border-hairline)',
            }}
          >
            {label}
          </button>
        ))}
      </div>

      {/* 12 Ready-to-Use Indian Workflow Templates */}
      <div className="mb-6 flex flex-wrap gap-2">
        {TEMPLATES_12.map((tpl) => (
          <button
            key={tpl}
            type="button"
            onClick={() => loadSample(tpl)}
            className="shrink-0 rounded-full border px-3 py-1.5 text-xs font-semibold transition"
            style={{
              background: selectedTemplate === tpl ? 'var(--brand-saffron-soft)' : 'var(--bg-surface)',
              borderColor: selectedTemplate === tpl ? 'var(--brand-saffron)' : 'var(--border-hairline)',
              color: selectedTemplate === tpl ? 'var(--brand-saffron)' : 'var(--ink-secondary)',
            }}
          >
            {tpl}
          </button>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Left: Upload Dropzone + Interactive Normalized Bounding Box Canvas */}
        <div className="vs-card p-6">
          <label
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              const dropped = e.dataTransfer?.files?.[0];
              if (dropped) void handleFile(dropped);
            }}
            className="mb-5 block cursor-pointer rounded-2xl border-2 border-dashed p-6 text-center transition"
            style={{
              background: dragActive ? 'var(--brand-emerald-soft)' : 'var(--brand-saffron-soft)',
              borderColor: dragActive ? 'var(--brand-emerald)' : 'var(--brand-saffron)',
            }}
          >
            <input
              type="file"
              accept=".pdf,image/*,.docx,.xlsx,.pptx,.html,.txt,.md,.csv,.tsv,.json,.zip"
              className="hidden"
              onChange={(e) => {
                const selected = e.target.files?.[0];
                e.currentTarget.value = '';
                void handleFile(selected);
              }}
            />
            <UploadCloud className="mx-auto mb-2 h-8 w-8" style={{ color: 'var(--brand-saffron)' }} />
            <div className="text-sm font-extrabold" style={{ color: 'var(--ink-primary)' }}>
              {loading
                ? 'Processing RAM-Only OCR & Checksums...'
                : lastFile
                  ? `Active File: ${lastFile.name} · Click to replace or switch pillar above`
                  : 'Drop PDF, Blurry Scan, Camera Photo, Office Doc or ZIP (≤15 MiB)'}
            </div>
            <div className="mt-1 text-xs" style={{ color: 'var(--ink-muted)' }}>
              0 Bytes Written to Disk · Adaptive Laplacian Blur Restoration + Glare Dewarp
            </div>
          </label>

          <div className="mb-2.5 flex items-center justify-between">
            <span className="text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-secondary)' }}>
              Interactive [x0, y0, x1, y1] Bounding-Box Grounding
            </span>
            <span className="font-mono-tabular text-xs font-bold" style={{ color: 'var(--brand-emerald)' }}>
              Click box ↔ field
            </span>
          </div>

          <div
            data-testid="doc-bbox-stage"
            className="relative overflow-hidden rounded-2xl border bg-white p-5 text-slate-900"
            style={{ borderColor: 'var(--border-strong)' }}
          >
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs font-extrabold tracking-wide text-[#14244B]">
              <span>{lastFile ? `UPLOADED DOCUMENT · ${lastFile.name.toUpperCase()}` : activeSample.title}</span>
              {docBadges.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {docBadges.map((b) => (
                    <span
                      key={b}
                      className="rounded-md px-2 py-0.5 text-[10px] font-bold"
                      style={{ background: '#ECFDF5', color: '#047857' }}
                    >
                      {b}
                    </span>
                  ))}
                </div>
              )}
            </div>

            {pagePreviewUrl && (
              <div className="mb-3 flex justify-center overflow-hidden rounded-xl border border-slate-200 bg-slate-50 p-1">
                <div className="relative inline-block max-w-full">
                  <img
                    src={pagePreviewUrl}
                    alt={lastFile ? `Preview of ${lastFile.name}` : 'Uploaded document preview'}
                    className="block max-h-64 w-auto rounded object-contain"
                  />
                  {fields
                    .filter((f) => (f.page ?? 1) === 1 && f.hasRealCoords)
                    .map((f) => {
                      const isAct = activeFieldId === f.id;
                      return (
                        <button
                          key={`overlay_${f.id}`}
                          type="button"
                          title={`${f.label}: ${f.value}`}
                          aria-label={`Overlay region for ${f.label}`}
                          onClick={() => setActiveFieldId(f.id)}
                          data-testid={`bbox-overlay-${f.id}`}
                          className="absolute cursor-pointer rounded-sm transition-all"
                          style={{
                            top: f.box.top,
                            left: f.box.left,
                            width: f.box.width,
                            height: f.box.height,
                            border: isAct ? '2px solid #F26419' : '1.5px solid rgba(37, 99, 235, 0.72)',
                            background: isAct ? 'rgba(242, 100, 25, 0.22)' : 'rgba(37, 99, 235, 0.08)',
                          }}
                        />
                      );
                    })}
                </div>
              </div>
            )}

            <div className="space-y-2.5 text-xs leading-relaxed">
              <div className="flex flex-wrap items-center gap-2">
                {fields.slice(0, 2).map((field) => {
                  const isAct = activeFieldId === field.id;
                  return (
                    <button
                      key={field.id}
                      type="button"
                      onClick={() => setActiveFieldId(field.id)}
                      aria-label={`Inspect bounding box for ${field.label}`}
                      className="rounded-md px-2.5 py-1.5 text-left transition-all"
                      style={{
                        border: isAct ? '2px solid #F26419' : '1.5px solid rgba(37, 99, 235, 0.55)',
                        background: isAct ? 'rgba(242, 100, 25, 0.16)' : 'rgba(37, 99, 235, 0.07)',
                      }}
                    >
                      {field.label}: <strong>{field.value}</strong>
                    </button>
                  );
                })}
              </div>

              {fields.slice(2).map((field) => {
                const isAct = activeFieldId === field.id;
                return (
                  <button
                    key={field.id}
                    type="button"
                    onClick={() => setActiveFieldId(field.id)}
                    aria-label={`Inspect bounding box for ${field.label}`}
                    className="block w-full rounded-md px-2.5 py-1.5 text-left transition-all"
                    style={{
                      border: isAct ? '2px solid #F26419' : '1.5px solid rgba(37, 99, 235, 0.55)',
                      background: isAct ? 'rgba(242, 100, 25, 0.16)' : 'rgba(37, 99, 235, 0.07)',
                    }}
                  >
                    {field.label}: <strong>{field.value}</strong>
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Right: Structured Fields (Editable) + Side-by-Side Translation + Q&A + Exports */}
        <DocResultAndExportPanel
          pillar={pillar}
          pillarBanner={pillarBanner}
          targetLang={targetLang}
          tgtMeta={tgtMeta}
          redactPii={redactPii}
          translateDoc={translateDoc}
          fields={fields}
          setFields={setFields}
          activeFieldId={activeFieldId}
          setActiveFieldId={setActiveFieldId}
          extractedMd={extractedMd}
          setExtractedMd={setExtractedMd}
          translatedMd={translatedMd}
          setTranslatedMd={setTranslatedMd}
          qaQuestion={qaQuestion}
          setQaQuestion={setQaQuestion}
          qaAnswer={qaAnswer}
          qaLoading={qaLoading}
          speakingState={speakingState}
          showApiModal={showApiModal}
          setShowApiModal={setShowApiModal}
          handleReadAloud={handleReadAloud}
          handleStopSpeaking={handleStopSpeaking}
          handleAskDoc={handleAskDoc}
          handleExportFormat={handleExportFormat}
        />
      </div>
    </div>
  );
};
