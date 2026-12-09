import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Check, Code2, UploadCloud } from 'lucide-react';
import { LANGUAGES_23, formatDropdownLanguageLabel, getLanguageMeta } from '../data/languages';
import { usePlatform } from '../context/usePlatform';
import { isAbortError } from '../lib/apiClient';
import { formatCsvRow } from '../lib/csvSanitize';
import { preprocessImageForOcr } from '../lib/imagePreprocess';
import { DocBBoxField, DocResultAndExportPanel } from '../components/doc/DocResultAndExportPanel';
import { ElectoralRollReconcilerCard } from '../components/doc/ElectoralRollReconcilerCard';
import {
  DocPipelineStageId,
  DocProcessingProgressBar,
  DocProgressStage,
} from '../components/doc/DocProcessingProgressBar';
import { MissingFieldDetail } from '../components/doc/DocStructuredExtractCard';
import { DocumentCategoryItem, DynamicCategoryBar } from '../components/doc/DynamicCategoryBar';
import {
  DOC_SAMPLES,
  DocPillar,
  TEMPLATES_12,
  buildPreviewPillarOutput,
  extractDocQualityBadges,
  mapBackendFieldsToBBox,
  resolveTemplateForDocCategory,
  resolveUiCategoryForDocument,
  splitSpeechChunks,
} from '../data/docSamples';

function buildVirtualTextFile(templateName: string, content: string): File {
  const slug = templateName.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
  return new File([content], `${slug || 'document'}.txt`, { type: 'text/plain' });
}

function buildSampleFieldsForRedaction(
  sample: (typeof DOC_SAMPLES)[string],
  redact: boolean,
): DocBBoxField[] {
  if (redact) return sample.fields;
  const unredactedMatches = [
    ...(sample.unredactedRaw.match(/(?:\+91[- ]?\d{5}[- ]?\d{5}|\+91[- ]?\d{10})/g) || []),
    ...(sample.unredactedRaw.match(/ABHA(?:\s+ID)?:\s*[\d-]+/gi) || []),
    ...(sample.unredactedRaw.match(/\b\d{4}\s+\d{4}\s+\d{4}\b/g) || []),
    ...(sample.unredactedRaw.match(/\b[A-Z]{5}\d{4}[A-Z]\b/g) || []),
    ...(sample.unredactedRaw.match(/Addr:\s*([^\n|]+)/gi) || []),
    ...(sample.unredactedRaw.match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g) || []),
  ];
  const unredactedSummary = unredactedMatches.map((m) => m.replace(/^Addr:\s*/i, '')).join(' · ');
  const scrubMaskedBadge = (badge?: string): string | undefined => {
    if (!badge || !/masked/i.test(badge)) return badge;
    return badge.replace(/·?\s*Masked\s*✓?/gi, '').replace(/\s{2,}/g, ' ').trim() || 'Full Output ✓';
  };
  return sample.fields.map((f) => {
    if (f.value.includes('[REDACTED_') || f.id === 'pii') {
      if (unredactedSummary && (f.value.includes('[REDACTED_') || f.label.toLowerCase().includes('pii'))) {
        const cleanLabel = f.label.toLowerCase().includes('uidai')
          ? 'UIDAI & Address'
          : f.label.toLowerCase().includes('pii')
            ? 'Contact & ID'
            : f.label;
        return {
          ...f,
          label: cleanLabel,
          value: unredactedSummary,
          checksumBadge: scrubMaskedBadge(f.checksumBadge),
        };
      }
    }
    if (f.value.toLowerCase().includes('pii masked')) {
      return {
        ...f,
        label: 'Output Mode',
        value: 'Unredacted · Full Output ✓',
        checksumBadge: 'DPDP Optional (Off) ✓',
      };
    }
    return f.checksumBadge ? { ...f, checksumBadge: scrubMaskedBadge(f.checksumBadge) } : f;
  });
}

function buildSampleCleanExtractData(sampleFields: DocBBoxField[]): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const f of sampleFields) {
    const key = f.label
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '_')
      .replace(/^_|_$/g, '');
    if (key && f.value.trim()) {
      out[key] = f.value;
    }
  }
  return out;
}

export const DocumentAiPage: React.FC = () => {
  const { targetLang, setTargetLang, backendStatus, api, audio, toast } = usePlatform();
  const [pillar, setPillar] = useState<DocPillar>('extract');
  const [redactPii, setRedactPii] = useState(false);
  const [translateDoc, setTranslateDoc] = useState(false);
  const [selectedTemplate, setSelectedTemplate] = useState<string>('OPD Prescription');
  const [categories, setCategories] = useState<DocumentCategoryItem[]>(() =>
    TEMPLATES_12.map((label) => ({
      slug: label.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, ''),
      label,
      is_builtin: true,
      usage_count: 0,
    })),
  );
  const [autoCreatedCategory, setAutoCreatedCategory] = useState<string | null>(null);
  const [lastFile, setLastFile] = useState<File | null>(null);
  const [fields, setFields] = useState<DocBBoxField[]>(() =>
    buildSampleFieldsForRedaction(DOC_SAMPLES['OPD Prescription'], false),
  );
  const [cleanExtractMeta, setCleanExtractMeta] = useState<{
    fileSig: string;
    documentType: string;
    extractedData: Record<string, unknown>;
    missingFields: string[];
    missingDetails: MissingFieldDetail[];
    cleanPlainText: string;
    droppedGarbageCount: number;
    lowDpiNote: string | null;
  } | null>(null);
  const [sampleFieldsOverride, setSampleFieldsOverride] = useState<{
    key: string;
    fields: DocBBoxField[];
  } | null>(null);
  const [activeFieldId, setActiveFieldId] = useState('patient');
  const [liveSampleTx, setLiveSampleTx] = useState<{ key: string; text: string } | null>(null);
  const [sampleExtractedOverride, setSampleExtractedOverride] = useState<{
    key: string;
    value: string;
  } | null>(null);
  const [sampleTranslatedOverride, setSampleTranslatedOverride] = useState<{
    template: string;
    pillar: DocPillar;
    txKey: string;
    value: string;
  } | null>(null);
  const [fileMdState, setFileMdState] = useState<{
    fileSig: string;
    extracted: string;
    translated: string;
  } | null>(null);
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
  const [detectedDocCategory, setDetectedDocCategory] = useState<string>('');
  const [dragActive, setDragActive] = useState(false);
  const speakSessionRef = useRef(0);
  const lastFileSyncRef = useRef<{
    sig: string;
    redactPii: boolean;
    translateDoc: boolean;
    targetLang: string;
  } | null>(null);
  const clientOptBadgeRef = useRef('');
  const activeDocReqRef = useRef<AbortController | null>(null);
  const speakAbortRef = useRef<AbortController | null>(null);
  const fileDropTokenRef = useRef(0);
  const progressRunSeqRef = useRef(0);
  const progressTimersRef = useRef<number[]>([]);
  const [progressState, setProgressState] = useState<{
    runKey: number;
    active: boolean;
    completed: boolean;
    stage: DocProgressStage;
    message: string;
    serverPercent: number | null;
    startedAtMs: number;
    elapsedMs: number | null;
    stageTimings: Partial<Record<DocPipelineStageId, number>>;
    stageDetails: Partial<Record<DocPipelineStageId, string>>;
  }>({
    runKey: 0,
    active: false,
    completed: false,
    stage: 'uploading',
    message: 'Uploading & validating in RAM...',
    serverPercent: null,
    startedAtMs: 0,
    elapsedMs: null,
    stageTimings: {},
    stageDetails: {},
  });

  const clearProgressTimers = useCallback(() => {
    for (const id of progressTimersRef.current) {
      window.clearTimeout(id);
    }
    progressTimersRef.current = [];
  }, []);

  const handleCancelProcessing = useCallback(() => {
    clearProgressTimers();
    activeDocReqRef.current?.abort();
    activeDocReqRef.current = null;
    setLoading(false);
    setProgressState((prev) => ({ ...prev, active: false, completed: false }));
    setPillarBanner('Extraction cancelled cleanly.');
    toast('Document extraction cancelled.');
  }, [clearProgressTimers, toast]);

  useEffect(() => {
    return () => {
      clearProgressTimers();
      activeDocReqRef.current?.abort();
      speakAbortRef.current?.abort();
    };
  }, [clearProgressTimers]);

  useEffect(() => {
    return () => {
      if (pagePreviewUrl.startsWith('blob:') && typeof URL.revokeObjectURL === 'function') {
        URL.revokeObjectURL(pagePreviewUrl);
      }
    };
  }, [pagePreviewUrl]);

  useEffect(() => {
    if (backendStatus !== 'live' || typeof api.listDocumentCategories !== 'function') return;
    const ctrl = new AbortController();
    void api
      .listDocumentCategories(ctrl.signal)
      .then((res) => {
        if (!ctrl.signal.aborted && Array.isArray(res.categories) && res.categories.length > 0) {
          setCategories(
            res.categories
              .filter(
                (c) =>
                  String(c.slug || '').toLowerCase() !== 'general_document' &&
                  String(c.label || '').trim().toLowerCase() !== 'general document',
              )
              .map((c) => ({
                slug: String(c.slug || ''),
                label: String(c.label || ''),
                is_builtin: Boolean(c.is_builtin),
                usage_count: Number(c.usage_count ?? 0),
              })),
          );
        }
      })
      .catch(() => undefined);
    return () => ctrl.abort();
  }, [api, backendStatus]);

  const tgtMeta = getLanguageMeta(targetLang);
  const activeSample = useMemo(() => {
    const builtin = DOC_SAMPLES[selectedTemplate];
    if (builtin) return builtin;
    const dynamicSlug = selectedTemplate
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '_')
      .replace(/^_|_$/g, '');
    return {
      name: selectedTemplate,
      templateId: dynamicSlug || 'custom_doc',
      domain: 'general',
      title: `${selectedTemplate.toUpperCase()} · SAVED CATEGORY TEMPLATE`,
      raw: `Document Category: ${selectedTemplate}\nStatus: Saved dynamically in SQLite WAL for auto-selection`,
      unredactedRaw: `Document Category: ${selectedTemplate}\nStatus: Saved dynamically in SQLite WAL for auto-selection`,
      translatedHi: `दस्तावेज़ श्रेणी: ${selectedTemplate}\nस्थिति: SQLite में सहेजा गया`,
      translatedTa: `ஆவண வகை: ${selectedTemplate}\nநிலை: SQLite-இல் சேமிக்கப்பட்டது`,
      fields: [
        {
          id: 'dyn_cat',
          label: 'Category',
          value: selectedTemplate,
          confidence: 0.99,
          box: { top: '18%', left: '4%', width: '55%', height: '10%' },
        },
      ],
      classification: {
        predictedType: dynamicSlug || 'custom_doc',
        confidence: 0.96,
        reasoning: `Dynamically persisted SQLite category (${selectedTemplate}).`,
        signals: [selectedTemplate],
      },
      qaHint: `Upload any ${selectedTemplate} scan or photo to extract Clean Text, Key-Value, and JSON fields.`,
    };
  }, [selectedTemplate]);
  const fileSig = lastFile ? `${lastFile.name}:${lastFile.size}` : '';
  const sampleConfigKey = `${selectedTemplate}|${String(redactPii)}|${String(translateDoc)}|${targetLang}`;
  const sampleRaw = redactPii ? activeSample.raw : activeSample.unredactedRaw;
  const sampleExtractedKey = `${selectedTemplate}|${String(redactPii)}`;
  const sampleTxKey = `${targetLang}|${String(translateDoc)}|${String(redactPii)}`;
  const sampleBaseTranslated = (() => {
    if (!translateDoc || targetLang === 'en') return sampleRaw;
    if (targetLang === 'ta') return activeSample.translatedTa;
    if (targetLang === 'hi') return activeSample.translatedHi;
    if (liveSampleTx && liveSampleTx.key === sampleConfigKey) return liveSampleTx.text;
    if (backendStatus === 'live') return `${sampleRaw}\n\n[${tgtMeta.nativeName} · Translating...]`;
    return `${sampleRaw}\n\n[${tgtMeta.nativeName} · ${tgtMeta.name} Output]`;
  })();

  const extractedMd = lastFile
    ? fileMdState && fileMdState.fileSig === fileSig
      ? fileMdState.extracted
      : ''
    : sampleExtractedOverride && sampleExtractedOverride.key === sampleExtractedKey
      ? sampleExtractedOverride.value
      : sampleRaw;

  const isTranslatedOverrideActive =
    sampleTranslatedOverride !== null &&
    sampleTranslatedOverride.template === selectedTemplate &&
    sampleTranslatedOverride.pillar === pillar &&
    (pillar === 'parse' || pillar === 'translate' ? sampleTranslatedOverride.txKey === sampleTxKey : true);

  const translatedMd = lastFile
    ? fileMdState && fileMdState.fileSig === fileSig
      ? fileMdState.translated
      : ''
    : isTranslatedOverrideActive
      ? sampleTranslatedOverride.value
      : sampleBaseTranslated;

  const mdStateRef = useRef({ extracted: extractedMd, translated: translatedMd });
  useEffect(() => {
    mdStateRef.current = { extracted: extractedMd, translated: translatedMd };
  }, [extractedMd, translatedMd]);

  const updateExtractedMd = useCallback(
    (next: string | ((prev: string) => string), targetFileSig?: string) => {
      if (targetFileSig !== undefined ? Boolean(targetFileSig) : Boolean(lastFile)) {
        const sig = targetFileSig ?? fileSig;
        setFileMdState((prev) => {
          const baseExtracted = prev && prev.fileSig === sig ? prev.extracted : '';
          const baseTranslated = prev && prev.fileSig === sig ? prev.translated : '';
          const val = typeof next === 'function' ? next(baseExtracted) : next;
          return { fileSig: sig, extracted: val, translated: baseTranslated };
        });
        return;
      }
      setSampleExtractedOverride((prev) => {
        const baseExtracted = prev && prev.key === sampleExtractedKey ? prev.value : sampleRaw;
        const val = typeof next === 'function' ? next(baseExtracted) : next;
        return { key: sampleExtractedKey, value: val };
      });
    },
    [fileSig, lastFile, sampleExtractedKey, sampleRaw],
  );

  const updateTranslatedMd = useCallback(
    (next: string | ((prev: string) => string), targetFileSig?: string, targetPillar?: DocPillar) => {
      if (targetFileSig !== undefined ? Boolean(targetFileSig) : Boolean(lastFile)) {
        const sig = targetFileSig ?? fileSig;
        setFileMdState((prev) => {
          const baseExtracted = prev && prev.fileSig === sig ? prev.extracted : '';
          const baseTranslated = prev && prev.fileSig === sig ? prev.translated : '';
          const val = typeof next === 'function' ? next(baseTranslated) : next;
          return { fileSig: sig, extracted: baseExtracted, translated: val };
        });
        return;
      }
      const effPillar = targetPillar ?? pillar;
      setSampleTranslatedOverride((prev) => {
        const prevValid =
          prev !== null &&
          prev.template === selectedTemplate &&
          prev.pillar === effPillar &&
          (effPillar === 'parse' || effPillar === 'translate' ? prev.txKey === sampleTxKey : true);
        const baseTranslated = prevValid ? prev.value : sampleBaseTranslated;
        const val = typeof next === 'function' ? next(baseTranslated) : next;
        return { template: selectedTemplate, pillar: effPillar, txKey: sampleTxKey, value: val };
      });
    },
    [fileSig, lastFile, pillar, sampleBaseTranslated, sampleTxKey, selectedTemplate],
  );

  const applyBackendPillarResult = useCallback(
    (
      targetPillar: DocPillar,
      res: Record<string, unknown>,
      sample: typeof activeSample,
      hasUploadedFile: boolean,
      targetFileSig = '',
    ) => {
      const nextFields = mapBackendFieldsToBBox(res, sample.fields, !hasUploadedFile);
      if (hasUploadedFile) {
        setFields(nextFields);
      } else {
        setSampleFieldsOverride({
          key: `${selectedTemplate}|${String(redactPii)}`,
          fields: buildSampleFieldsForRedaction({ ...sample, fields: nextFields }, redactPii),
        });
      }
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
              hasUploadedFile ? '' : sample.templateId,
            );
      if (hasUploadedFile) {
        setDetectedTemplateId(resolvedTpl);
        if (typeof res.doc_category === 'string' && res.doc_category) {
          setDetectedDocCategory(res.doc_category);
        }
        const resolvedCatRaw =
          res.resolved_category && typeof res.resolved_category === 'object'
            ? (res.resolved_category as Record<string, unknown>)
            : null;
        const resolvedLabelFromServer =
          resolvedCatRaw && typeof resolvedCatRaw.label === 'string'
            ? resolvedCatRaw.label.trim()
            : '';
        const heuristicCategory = resolveUiCategoryForDocument(
          res,
          targetFileSig ? targetFileSig.replace(/:\d+$/, '') : undefined,
        );
        const chosenCategory =
          resolvedLabelFromServer && resolvedLabelFromServer !== 'General Document'
            ? resolvedLabelFromServer
            : heuristicCategory || resolvedLabelFromServer;

        if (chosenCategory) {
          const catSlug =
            (resolvedCatRaw && typeof resolvedCatRaw.slug === 'string' && resolvedCatRaw.slug) ||
            chosenCategory.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
          const isNew = Boolean(resolvedCatRaw?.is_newly_created);
          const isBuiltin =
            resolvedCatRaw?.is_builtin !== undefined
              ? Boolean(resolvedCatRaw.is_builtin)
              : TEMPLATES_12.some((t) => t.toLowerCase() === chosenCategory.toLowerCase());
          const usageCount = Number(resolvedCatRaw?.usage_count ?? 1);

          const isGenericFallback =
            catSlug === 'general_document' || chosenCategory.toLowerCase() === 'general document';
          if (!isGenericFallback) {
            setCategories((prev) => {
              const existsIdx = prev.findIndex(
                (c) =>
                  c.slug === catSlug ||
                  c.label.toLowerCase() === chosenCategory.toLowerCase(),
              );
              const item: DocumentCategoryItem = {
                slug: catSlug,
                label: chosenCategory,
                is_builtin: isBuiltin,
                usage_count: usageCount,
                is_newly_created: isNew,
              };
              if (existsIdx >= 0) {
                return prev.map((c, idx) => (idx === existsIdx ? { ...c, ...item } : c));
              }
              return [...prev, item];
            });
            setAutoCreatedCategory(isNew ? chosenCategory : null);
            setSelectedTemplate(chosenCategory);
          } else {
            setAutoCreatedCategory(null);
          }
        }
      }
      const croppedPreview =
        typeof res.cropped_preview_b64 === 'string' &&
        res.cropped_preview_b64.startsWith('data:image/')
          ? res.cropped_preview_b64
          : '';
      const previews = Array.isArray(res.page_previews)
        ? (res.page_previews as Array<Record<string, unknown>>)
        : [];
      if (croppedPreview) {
        setPagePreviewUrl(croppedPreview);
      } else if (previews[0]?.data_b64) {
        const mime = String(previews[0].mime || 'image/jpeg');
        setPagePreviewUrl(`data:${mime};base64,${String(previews[0].data_b64)}`);
      }

      const curExtracted = mdStateRef.current.extracted;
      const curTranslated = mdStateRef.current.translated;
      const sigArg = hasUploadedFile ? targetFileSig : '';

      const rawCleanData =
        res.extracted_data && typeof res.extracted_data === 'object'
          ? (res.extracted_data as Record<string, unknown>)
          : Object.fromEntries(
              Object.entries((res.extracted as Record<string, unknown>) || {}).filter(
                ([, val]) => val !== null && val !== undefined && String(val).trim() !== '',
              ),
            );
      const rawMissingFields = Array.isArray(res.missing_fields)
        ? (res.missing_fields as unknown[]).map((k) => String(k))
        : Object.entries((res.extracted as Record<string, unknown>) || {})
            .filter(([, val]) => val === null || val === undefined || String(val).trim() === '')
            .map(([k]) => k);
      const rawMissingDetails: MissingFieldDetail[] = Array.isArray(res.missing_details)
        ? (res.missing_details as Array<Record<string, unknown>>).map((item) => ({
            field: String(item.field || ''),
            label: String(item.label || String(item.field || '').replace(/_/g, ' ')),
            reason: String(item.reason || 'Not clearly legible in this image.'),
          }))
        : [];
      const rawCleanPlainText = typeof res.clean_plain_text === 'string' ? res.clean_plain_text : '';
      const iq = res.image_quality as Record<string, unknown> | undefined;
      const resolvedLowDpiNote =
        typeof res.low_dpi_note === 'string' && res.low_dpi_note.trim()
          ? res.low_dpi_note
          : typeof iq?.low_dpi_note === 'string' && iq.low_dpi_note.trim()
            ? String(iq.low_dpi_note)
            : null;
      if (hasUploadedFile) {
        setCleanExtractMeta({
          fileSig: targetFileSig,
          documentType: String(
            res.doc_category || res.document_type || res.predicted_type || resolvedTpl || 'DOCUMENT',
          ),
          extractedData: rawCleanData,
          missingFields: rawMissingFields,
          missingDetails: rawMissingDetails,
          cleanPlainText: rawCleanPlainText,
          droppedGarbageCount: Number(res.dropped_garbage_count ?? 0),
          lowDpiNote: resolvedLowDpiNote,
        });
      }

      if (targetPillar === 'extract') {
        const schemaEntries = Object.entries((res.extracted as Record<string, unknown>) || {});
        const kvEntries = Object.entries(rawCleanData);
        const displayEntries = kvEntries.length > 0 ? kvEntries : schemaEntries;
        const mdFromRes = String(res.markdown || rawCleanPlainText || curExtracted);
        const summary = displayEntries
          .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${v === null ? 'Not Found' : String(v)}`)
          .join('\n');
        const foundCount = Number(res.fields_found ?? kvEntries.length);
        const totalCount = Number(res.fields_total ?? Math.max(displayEntries.length, foundCount));
        const banner = `Extract (${String(res.template_id || resolvedTpl || sample.templateId)}) · ${foundCount}/${totalCount} grounded fields${Number(res.dropped_garbage_count ?? 0) > 0 ? ` · ${String(res.dropped_garbage_count)} noise removed` : ''}`;
        setPillarBanner(banner);
        updateExtractedMd(mdFromRes, sigArg);
        updateTranslatedMd(
          rawCleanPlainText || (summary ? `Extracted Data (${String(res.template_id || resolvedTpl || sample.templateId)})\n${summary}` : mdFromRes),
          sigArg,
          targetPillar,
        );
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
              .map((s) => `${s.type}: ${Math.round(Number(s.confidence ?? 0) * 100)}%`)
              .join('\n')
          : '';
        const banner = `Classified: ${pred} (${confPct}% confidence)${signals ? ` · Signals: ${signals}` : ''}`;
        setPillarBanner(banner);
        updateTranslatedMd(
          `Classification Verdict: ${pred} (${confPct}%)\nReasoning: ${reason}\n\n${scores ? `Top Scores:\n${scores}\n\n` : ''}${curExtracted}`,
          sigArg,
          targetPillar,
        );
        return banner;
      }

      if (targetPillar === 'split') {
        const segs = Array.isArray(res.segments) ? (res.segments as Array<Record<string, unknown>>) : [];
        const segCount = Number(res.segment_count ?? segs.length);
        const segList = segs
          .map(
            (s, idx) =>
              `${idx + 1}. ${String(s.document_type || s.doc_type || 'document')} (Pages ${String(s.start_page ?? 1)}–${String(s.end_page ?? 1)} · ${Math.round(Number(s.confidence ?? 0.95) * 100)}%)\n   ${String(s.summary || s.reasoning || s.preview_text || '')}`,
          )
          .join('\n');
        const banner = `Split Bundle Complete · ${segCount} segment${segCount === 1 ? '' : 's'} detected (${String(res.total_pages ?? 1)} page(s))`;
        setPillarBanner(banner);
        updateTranslatedMd(
          segList ? `Logical Document Segments (${segCount})\n${segList}` : String(res.markdown || curExtracted),
          sigArg,
          targetPillar,
        );
        return banner;
      }

      if (targetPillar === 'translate') {
        const translations = (res.translations && typeof res.translations === 'object' ? res.translations : {}) as Record<
          string,
          Record<string, unknown>
        >;
        const langRes = translations[targetLang] || Object.values(translations)[0] || {};
        const outMd = String(langRes.translated_markdown || langRes.translated_text || res.source_markdown || curTranslated);
        const srcMd = String(res.source_markdown || curExtracted);
        const banner = `Batch Translate → ${tgtMeta.name} (${targetLang}) · ${String(langRes.mt_ms ?? res.total_ms ?? res.processing_ms ?? 'OK')} ms · 0 B stored`;
        setPillarBanner(banner);
        updateExtractedMd(srcMd, sigArg);
        updateTranslatedMd(outMd, sigArg, targetPillar);
        return banner;
      }

      const md = String(res.markdown || res.raw_text || curExtracted);
      const tx = String(res.translated_markdown || res.translated_text || md);
      const modeText = redactPii
        ? `Redacted ${String(res.redacted_count ?? 0)} PII`
        : 'Unredacted · Full Output';
      const banner = `Parsed Layout (${String(res.doc_category || sample.domain)}) · ${modeText} · 0 B stored`;
      setPillarBanner(banner);
      updateExtractedMd(md, sigArg);
      updateTranslatedMd(tx, sigArg, targetPillar);
      return banner;
    },
    [targetLang, tgtMeta.name, updateExtractedMd, updateTranslatedMd, redactPii, selectedTemplate],
  );

  useEffect(() => {
    if (lastFile) {
      const prevSync = lastFileSyncRef.current;
      const curSync = { sig: fileSig, redactPii, translateDoc, targetLang };
      lastFileSyncRef.current = curSync;
      if (!prevSync || prevSync.sig !== fileSig) {
        return;
      }
      const redactChanged = prevSync.redactPii !== redactPii;
      const txChanged = prevSync.translateDoc !== translateDoc || prevSync.targetLang !== targetLang;
      const langMatters = pillar === 'parse' || pillar === 'translate' || pillar === 'extract';
      const shouldRefetch = redactChanged || (txChanged && langMatters);
      if (shouldRefetch && backendStatus === 'live') {
        const sample = DOC_SAMPLES[selectedTemplate] ?? DOC_SAMPLES['OPD Prescription'];
        activeDocReqRef.current?.abort();
        const ctrl = new AbortController();
        activeDocReqRef.current = ctrl;
        void api
          .processDocument(lastFile, {
            targetLang,
            domain: 'general',
            redactPii,
            translate: translateDoc,
            pillar,
            templateId: detectedTemplateId || 'auto',
            extractedMarkdown: mdStateRef.current.extracted,
            forceAutoCrop: true,
            signal: ctrl.signal,
          })
          .then((res) => {
            if (ctrl.signal.aborted || activeDocReqRef.current !== ctrl) return;
            applyBackendPillarResult(pillar, res, sample, true, fileSig);
            setLoading(false);
          })
          .catch((err) => {
            if (ctrl.signal.aborted || activeDocReqRef.current !== ctrl || isAbortError(err)) return;
            setLoading(false);
            toast(err instanceof Error ? err.message : 'Unable to refresh uploaded file translation');
          });
        return () => {
          ctrl.abort();
        };
      }
      return;
    }

    if (pillar !== 'parse' && pillar !== 'translate') return;
    if (!translateDoc || targetLang === 'en' || targetLang === 'ta' || targetLang === 'hi') return;
    if (backendStatus !== 'live') return;

    const sample = DOC_SAMPLES[selectedTemplate];
    if (!sample) return;
    const ctrl = new AbortController();
    void api
      .translateStudioText(
        {
          text: sampleRaw,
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
          setLiveSampleTx({ key: sampleConfigKey, text: res.output_text });
        }
      })
      .catch((err) => {
        if (ctrl.signal.aborted || isAbortError(err)) return;
        setLiveSampleTx({
          key: sampleConfigKey,
          text: `${sampleRaw}\n\n[${tgtMeta.nativeName} · ${err instanceof Error ? err.message : 'Translation pending'}]`,
        });
      });
    return () => {
      ctrl.abort();
    };
  }, [
    api,
    applyBackendPillarResult,
    backendStatus,
    detectedTemplateId,
    fileSig,
    lastFile,
    pillar,
    redactPii,
    sampleConfigKey,
    sampleRaw,
    selectedTemplate,
    targetLang,
    tgtMeta.nativeName,
    toast,
    translateDoc,
  ]);

  const executePillar = async (nextPillar: DocPillar, overrideFile?: File | null, forceAutoCrop = true) => {
    activeDocReqRef.current?.abort();
    const reqCtrl = new AbortController();
    activeDocReqRef.current = reqCtrl;
    setPillar(nextPillar);
    const fileToSend = overrideFile !== undefined ? overrideFile : lastFile;
    const targetFileSig = fileToSend ? `${fileToSend.name}:${fileToSend.size}` : '';
    const sample = activeSample;
    const activeSourceText = redactPii ? sample.raw : sample.unredactedRaw;
    const textPayload = fileToSend ? mdStateRef.current.extracted : activeSourceText;

    if (backendStatus === 'live') {
      clearProgressTimers();
      const nextRunKey = ++progressRunSeqRef.current;
      const lowerName = fileToSend?.name.toLowerCase() ?? '';
      const useSse =
        nextPillar === 'parse' &&
        Boolean(fileToSend) &&
        (lowerName.endsWith('.pdf') ||
          lowerName.endsWith('.zip') ||
          /\.(png|jpe?g|webp|bmp|tiff?|gif)$/i.test(lowerName)) &&
        typeof api.processDocumentStream === 'function';

      const startMsg = fileToSend
        ? `Uploading & validating ${fileToSend.name} in RAM...`
        : `Running ${nextPillar.toUpperCase()} pipeline on Live AI...`;
      setProgressState({
        runKey: nextRunKey,
        active: true,
        completed: false,
        stage: 'uploading',
        message: startMsg,
        serverPercent: useSse ? 16 : null,
        startedAtMs: 0,
        elapsedMs: null,
        stageTimings: {},
        stageDetails: { uploading: startMsg },
      });
      setLoading(true);
      setPillarBanner(`Running ${nextPillar.toUpperCase()} pipeline on Live AI...`);

      if (!useSse) {
        const stageSteps: Array<[number, DocPipelineStageId, string]> = [
          [220, 'enhancing', 'Auto-cropping borders & enhancing 15-30 DPI clarity...'],
          [750, 'ocr', 'Running Vaani-Vision™ Pro & spatial BBox anchor binding...'],
          [1450, 'vlm_verify', 'Running Vaani-Vision™ Pro consensus verification...'],
          [2600, 'finalizing', 'Finalizing Clean Text, JSON & missing-field checks...'],
        ];
        for (const [delayMs, st, msg] of stageSteps) {
          const tid = window.setTimeout(() => {
            if (reqCtrl.signal.aborted || activeDocReqRef.current !== reqCtrl) return;
            setProgressState((prev) =>
              prev.runKey === nextRunKey
                ? {
                    ...prev,
                    stage: st,
                    message: msg,
                    stageTimings: { ...prev.stageTimings, [st]: delayMs },
                    stageDetails: { ...prev.stageDetails, [st]: msg },
                  }
                : prev,
            );
          }, delayMs);
          progressTimersRef.current.push(tid);
        }
      }

      try {
        const res = useSse && fileToSend
          ? await api.processDocumentStream(
              fileToSend,
              {
                targetLang,
                domain: 'general',
                redactPii,
                translate: translateDoc,
                forceAutoCrop,
                signal: reqCtrl.signal,
                onStage: (stageEv) => {
                  if (reqCtrl.signal.aborted || activeDocReqRef.current !== reqCtrl) return;
                  const s = stageEv.stage;
                  const validStage: DocPipelineStageId =
                    s === 'uploading' ||
                    s === 'enhancing' ||
                    s === 'ocr' ||
                    s === 'vlm_verify' ||
                    s === 'finalizing'
                      ? s
                      : 'ocr';
                  const stageMsg = String(stageEv.message || '');
                  setProgressState((prev) =>
                    prev.runKey === nextRunKey
                      ? {
                          ...prev,
                          stage: validStage,
                          message: stageMsg || prev.message,
                          serverPercent:
                            typeof stageEv.percent === 'number'
                              ? stageEv.percent
                              : prev.serverPercent,
                          stageDetails: stageMsg
                            ? { ...prev.stageDetails, [validStage]: stageMsg }
                            : prev.stageDetails,
                        }
                      : prev,
                  );
                },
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
                  updateExtractedMd(
                    (prev) =>
                      pageEv.page === 1 || !prev
                        ? String(pageEv.text)
                        : `${prev}\n\n---\n\n${String(pageEv.text)}`,
                    targetFileSig,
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
                domain: fileToSend ? 'general' : sample.domain,
                redactPii,
                translate: translateDoc,
                pillar: nextPillar,
                templateId: fileToSend ? detectedTemplateId || 'auto' : sample.templateId,
                extractedMarkdown: textPayload,
                forceAutoCrop,
                signal: reqCtrl.signal,
              },
            );
        if (reqCtrl.signal.aborted || activeDocReqRef.current !== reqCtrl) return;
        clearProgressTimers();
        const banner = applyBackendPillarResult(nextPillar, res, sample, Boolean(fileToSend), targetFileSig);
        const srvTotalMs =
          typeof res.total_ms === 'number' && Number.isFinite(res.total_ms)
            ? res.total_ms
            : typeof res.processing_ms === 'number' && Number.isFinite(res.processing_ms)
              ? res.processing_ms
              : null;
        setProgressState((prev) =>
          prev.runKey === nextRunKey
            ? {
                ...prev,
                active: false,
                completed: true,
                stage: 'completed',
                serverPercent: 100,
                elapsedMs: srvTotalMs,
                message: `Completed 100% · ${banner}`,
                stageDetails: { ...prev.stageDetails, finalizing: banner },
              }
            : prev,
        );
        toast(banner);
        if (activeDocReqRef.current === reqCtrl) {
          activeDocReqRef.current = null;
          setLoading(false);
        }
        return;
      } catch (err) {
        clearProgressTimers();
        if (reqCtrl.signal.aborted || activeDocReqRef.current !== reqCtrl || isAbortError(err)) {
          return;
        }
        const msg = err instanceof Error ? err.message : 'Live processing error';
        setProgressState((prev) =>
          prev.runKey === nextRunKey ? { ...prev, active: false, completed: false } : prev,
        );
        toast(msg);
        if (activeDocReqRef.current === reqCtrl) {
          activeDocReqRef.current = null;
          setLoading(false);
        }
        if (fileToSend) {
          setFields([]);
          updateExtractedMd('', targetFileSig);
          updateTranslatedMd(`Upload Error: ${msg}`, targetFileSig, nextPillar);
          setQaAnswer('');
          setPagePreviewUrl('');
          setPillarBanner(`Upload Error: ${msg}`);
          return;
        }
      }
      if (reqCtrl.signal.aborted || activeDocReqRef.current !== reqCtrl) return;
      clearProgressTimers();
      setLoading(false);
    }

    const previewFields = buildSampleFieldsForRedaction(sample, redactPii);
    const preview = buildPreviewPillarOutput(
      nextPillar,
      sample,
      textPayload,
      targetLang,
      tgtMeta.name,
      translateDoc,
      previewFields,
    );
    setFields(preview.fields);
    setPillarBanner(preview.banner);
    updateTranslatedMd(preview.mdOut, targetFileSig, nextPillar);
    toast(preview.banner);
  };

  const loadSample = (name: string) => {
    activeDocReqRef.current?.abort();
    clearProgressTimers();
    setLoading(false);
    setProgressState((prev) => ({ ...prev, active: false, completed: false }));
    setSelectedTemplate(name);
    lastFileSyncRef.current = null;
    clientOptBadgeRef.current = '';
    setDetectedTemplateId('');
    setDetectedDocCategory('');
    setLastFile(null);
    setFileMdState(null);
    setCleanExtractMeta(null);
    setSampleExtractedOverride(null);
    setSampleTranslatedOverride(null);
    setPagePreviewUrl('');
    setDocBadges([]);
    setPillar('extract');
    setPillarBanner('');
    const sample = DOC_SAMPLES[name] ?? DOC_SAMPLES['OPD Prescription'];
    const nextSampleFields = buildSampleFieldsForRedaction(sample, redactPii);
    setFields(nextSampleFields);
    if (nextSampleFields[0]) setActiveFieldId(nextSampleFields[0].id);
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
    lastFileSyncRef.current = {
      sig: `${readyFile.name}:${readyFile.size}`,
      redactPii,
      translateDoc,
      targetLang,
    };
    setDetectedTemplateId('');
    setDetectedDocCategory('');
    setCleanExtractMeta(null);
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
    const isBrowserRenderableImg =
      readyFile.type.startsWith('image/') && !/\.tiff?$/i.test(readyFile.name) && readyFile.type !== 'image/tiff';
    if (isBrowserRenderableImg && typeof URL.createObjectURL === 'function') {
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

  const handleReadAloud = async (overrideText?: string) => {
    if (speakingState !== 'idle') {
      handleStopSpeaking();
      return;
    }

    // Unlock WebAudio synchronously inside the click gesture before any async fetch
    audio.ensureContext();
    const rawToSpeak = (overrideText && overrideText.trim()) || (pillar !== 'parse' || translateDoc ? translatedMd : extractedMd);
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

    toast(`24 kHz Voice Read-Aloud (${tgtMeta.nativeName}) — connect Sovereign GPU node for live audio`);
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
    const csvRows = fields.map((f) => formatCsvRow([f.label, f.value, f.confidence]));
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
          doc_category: lastFile && detectedDocCategory ? detectedDocCategory : activeSample.classification.predictedType,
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
    <div className="mx-auto w-full min-w-0 max-w-[1260px] overflow-x-clip px-3 py-6 sm:px-6 sm:py-8">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            5-Pillar Sovereign Document AI · Vaani-Vision™ Pro + Stage-0 Office + Indian Checksums
          </span>
          <h1 className="font-display mt-1 text-3xl sm:text-5xl" style={{ color: 'var(--ink-primary)' }}>
            Parse, Extract, Classify, Split &amp; Translate
          </h1>
        </div>

        <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="doc-pii-pill"
            onClick={() => setRedactPii((v) => !v)}
            className="inline-flex h-10 items-center gap-2 rounded-xl border px-3.5 text-xs font-bold leading-none transition-[transform,border-color,box-shadow,opacity]"
            style={{
              backgroundColor: redactPii ? 'var(--brand-emerald-soft)' : 'var(--bg-subtle)',
              borderColor: redactPii ? 'var(--brand-emerald)' : 'var(--border-hairline)',
              color: redactPii ? 'var(--brand-emerald)' : 'var(--ink-secondary)',
            }}
          >
            <Check className="h-3.5 w-3.5 shrink-0" />
            <span className="whitespace-nowrap">Mask PII (DPDP)</span>
          </button>

          <button
            type="button"
            data-testid="doc-translate-pill"
            onClick={() => setTranslateDoc((v) => !v)}
            className="inline-flex h-10 items-center gap-2 rounded-xl border px-3.5 text-xs font-bold leading-none transition-[transform,border-color,box-shadow,opacity]"
            style={{
              backgroundColor: translateDoc ? 'var(--ink-primary)' : 'var(--bg-subtle)',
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
            className="vs-select !w-auto max-w-full text-xs font-semibold"
          >
            {LANGUAGES_23.map((l) => (
              <option key={l.code} value={l.code}>
                {formatDropdownLanguageLabel(l)}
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

      {/* 1-2-3 Guided Strip */}
      <div
        className="mb-4 min-w-0 break-words rounded-2xl border px-3.5 py-2.5 text-xs font-semibold leading-relaxed sm:px-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-hairline)', color: 'var(--ink-secondary)' }}
      >
        <strong style={{ color: 'var(--brand-saffron)' }}>Quick Flow:</strong> 1. Upload Photo/PDF/Doc or Pick Demo → 2. Auto-Select Category &amp; View Clean Text (or switch to Key-Value / JSON) → 3. Copy Text, Copy JSON, or Export
      </div>

      {/* 5-Pillar Mode Selector — Extract Key-Value & JSON Default */}
      <div className="mb-5 flex flex-wrap gap-2">
        {(
          [
            ['extract', 'Extract (Key-Value & JSON)'],
            ['parse', 'Parse'],
            ['classify', 'Classify'],
            ['split', 'Split Bundle'],
            ['translate', 'Batch Translate'],
          ] as Array<[DocPillar, string]>
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => void executePillar(id)}
            className="rounded-full border px-4 py-2 text-xs font-bold transition-[transform,border-color,box-shadow,opacity]"
            style={{
              backgroundColor: pillar === id ? 'var(--ink-primary)' : 'var(--bg-surface)',
              color: pillar === id ? 'var(--bg-canvas)' : 'var(--ink-secondary)',
              borderColor: pillar === id ? 'transparent' : 'var(--border-hairline)',
            }}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Dynamic Category Pill Bar (12 Core + SQLite Persisted Categories) */}
      <DynamicCategoryBar
        categories={categories}
        selectedLabel={selectedTemplate}
        autoCreatedLabel={autoCreatedCategory}
        onSelect={(lbl) => {
          setAutoCreatedCategory(null);
          loadSample(lbl);
        }}
      />

      {/* Interactive 5-Stage Live Progress Bar */}
      <DocProcessingProgressBar
        active={progressState.active}
        completed={progressState.completed}
        runKey={progressState.runKey}
        fileName={lastFile?.name}
        stage={progressState.stage}
        statusMessage={progressState.message}
        serverPercent={progressState.serverPercent}
        elapsedMs={progressState.elapsedMs}
        stageTimings={progressState.stageTimings}
        stageDetails={progressState.stageDetails}
        onCancel={handleCancelProcessing}
        onDismiss={() =>
          setProgressState((prev) => ({
            ...prev,
            active: false,
            completed: false,
            stage: 'uploading',
          }))
        }
      />

      <div className="grid min-w-0 gap-6 lg:grid-cols-2">
        {/* Left: Upload Dropzone + Interactive Normalized Bounding Box Canvas */}
        <div className="vs-card min-w-0 max-w-full p-4 sm:p-6">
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
            className="mb-5 block cursor-pointer rounded-2xl border-2 border-dashed p-6 text-center transition-[transform,border-color,box-shadow,opacity]"
            style={{
              backgroundColor: dragActive ? 'var(--brand-emerald-soft)' : 'var(--brand-saffron-soft)',
              borderColor: dragActive ? 'var(--brand-emerald)' : 'var(--brand-saffron)',
            }}
          >
            <input
              type="file"
              accept=".pdf,image/*,.tiff,.tif,.gif,.docx,.xlsx,.pptx,.html,.htm,.txt,.md,.csv,.tsv,.json,.zip"
              className="hidden"
              onChange={(e) => {
                const selected = e.target.files?.[0];
                e.currentTarget.value = '';
                void handleFile(selected);
              }}
            />
            <UploadCloud className="mx-auto mb-2 h-8 w-8" style={{ color: 'var(--brand-saffron)' }} />
            <div className="break-words text-sm font-extrabold" style={{ color: 'var(--ink-primary)' }}>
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
            className="relative min-w-0 max-w-full overflow-hidden rounded-2xl border p-3.5 sm:p-5"
            style={{
              backgroundColor: 'var(--bg-surface-solid)',
              color: 'var(--ink-primary)',
              borderColor: 'var(--border-strong)',
            }}
          >
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs font-extrabold tracking-wide" style={{ color: 'var(--brand-indigo)' }}>
              <span className="min-w-0 break-words [overflow-wrap:anywhere]">
                {lastFile ? `UPLOADED DOCUMENT · ${lastFile.name.toUpperCase()}` : activeSample.title}
              </span>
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
              <div
                className="mb-3 flex justify-center overflow-hidden rounded-xl border p-1"
                style={{ borderColor: 'var(--border-hairline)', backgroundColor: 'var(--bg-subtle)' }}
              >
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
                      className="max-w-full break-words rounded-md px-2.5 py-1.5 text-left transition-all"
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
                    className="block w-full max-w-full break-words rounded-md px-2.5 py-1.5 text-left transition-all"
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
          fields={
            lastFile
              ? fields
              : sampleFieldsOverride?.key === `${selectedTemplate}|${String(redactPii)}`
                ? sampleFieldsOverride.fields
                : buildSampleFieldsForRedaction(
                    DOC_SAMPLES[selectedTemplate] || DOC_SAMPLES['OPD Prescription'],
                    redactPii,
                  )
          }
          setFields={(updater) => {
            if (lastFile) {
              setFields(updater);
              return;
            }
            const curKey = `${selectedTemplate}|${String(redactPii)}`;
            const baseList =
              sampleFieldsOverride?.key === curKey
                ? sampleFieldsOverride.fields
                : buildSampleFieldsForRedaction(
                    DOC_SAMPLES[selectedTemplate] || DOC_SAMPLES['OPD Prescription'],
                    redactPii,
                  );
            const nextList = typeof updater === 'function' ? updater(baseList) : updater;
            setSampleFieldsOverride({ key: curKey, fields: nextList });
          }}
          activeFieldId={activeFieldId}
          setActiveFieldId={setActiveFieldId}
          extractedMd={extractedMd}
          setExtractedMd={(v) => updateExtractedMd(v)}
          translatedMd={translatedMd}
          setTranslatedMd={(v) => updateTranslatedMd(v)}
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
          documentType={
            lastFile && cleanExtractMeta?.fileSig === fileSig
              ? cleanExtractMeta.documentType
              : activeSample.classification.predictedType
          }
          extractedData={
            lastFile && cleanExtractMeta?.fileSig === fileSig
              ? cleanExtractMeta.extractedData
              : buildSampleCleanExtractData(
                  sampleFieldsOverride?.key === `${selectedTemplate}|${String(redactPii)}`
                    ? sampleFieldsOverride.fields
                    : buildSampleFieldsForRedaction(
                        DOC_SAMPLES[selectedTemplate] || DOC_SAMPLES['OPD Prescription'],
                        redactPii,
                      ),
                )
          }
          missingFields={
            lastFile && cleanExtractMeta?.fileSig === fileSig ? cleanExtractMeta.missingFields : []
          }
          missingDetails={
            lastFile && cleanExtractMeta?.fileSig === fileSig ? cleanExtractMeta.missingDetails : []
          }
          cleanPlainText={
            lastFile && cleanExtractMeta?.fileSig === fileSig ? cleanExtractMeta.cleanPlainText : ''
          }
          droppedGarbageCount={
            lastFile && cleanExtractMeta?.fileSig === fileSig
              ? cleanExtractMeta.droppedGarbageCount
              : 0
          }
          lowDpiNote={
            lastFile && cleanExtractMeta?.fileSig === fileSig ? cleanExtractMeta.lowDpiNote : null
          }
          isUploadedFile={Boolean(lastFile)}
          onAutoCropRescan={lastFile ? () => void executePillar(pillar, lastFile, true) : undefined}
        />
      </div>

      <ElectoralRollReconcilerCard />
    </div>
  );
};
