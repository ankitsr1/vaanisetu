import { strToU8, zipSync } from 'fflate';
import { formatCsvRow } from './csvSanitize';

export interface MedicineCandidate {
  brand: string;
  generic_salt: string;
  dosage_form: string;
  similarity: number;
  name_only?: boolean;
}

export type ScheduleClass = 'OTC' | 'H' | 'H1' | 'X' | 'UNVERIFIED';

export interface DdiAdvisory {
  type: string;
  severity: string;
  rows: number[];
  message: string;
  advisory_only: boolean;
}

export interface OpdMedicine {
  raw_line: string;
  matched_brand: string;
  generic_salt: string;
  dosage_form: string;
  strength: string;
  frequency: string;
  duration: string;
  confidence: number;
  match_status: 'catalog_exact' | 'fuzzy_corrected' | 'needs_review' | 'unverified_handwritten';
  catalog_source: 'full_254k_sqlite' | 'core_indian_pharma' | 'ingredient_dictionary' | 'none';
  alternatives?: MedicineCandidate[];
  top_candidate?: MedicineCandidate | null;
  visual_rerank_verified?: boolean;
  context_recheck?: boolean;
  written_schedule?: string;
  reviewer_confirmed?: boolean;
  bbox_norm?: [number, number, number, number];
  schedule_class?: ScheduleClass;
  schedule_h1_register_required?: boolean;
  schedule_x_physical_copy_required?: boolean;
}

export interface OpdResult {
  engine_label?: string;
  missing_fields_summary?: string[];
  original_medicine_lines?: string[];
  patient_details: Record<string, string>;
  doctor_clinic_details: Record<string, string>;
  diagnosis: string;
  follow_up_date: string;
  vitals?: Record<string, string>;
  lab_orders?: string[];
  ddi_warnings?: DdiAdvisory[];
  intended_use_notice?: string;
  medicines: OpdMedicine[];
  missing_fields: string[];
  full_page_preserved: true;
  auto_crop_disabled: true;
  bytes_stored_on_disk: 0;
  original_dimensions: [number, number];
  auto_inverted?: boolean;
  rescue_pass_triggered?: boolean;
  zero_row_reason?: 'ok' | 'abstained_empty_vlm' | 'filtered_all_rows' | 'blank_or_unreadable' |
    'inverted_low_contrast' | 'rescued_plain_text' | 'truncated_response' | 'unreadable_names';
  low_dpi_enhanced: boolean;
  enhanced_preview_b64?: string | null;
  clean_text: string;
  patient_voice_summary: string;
  clinical_safety_notice: string;
}

export type OpdReview = Pick<OpdResult, 'medicines' | 'missing_fields' | 'missing_fields_summary' | 'patient_voice_summary'>;

export const medicineHeaders = ['Raw OCR', 'Catalog candidate', 'Generic salt', 'Written strength', 'Written schedule', 'Written duration', 'Catalog similarity', 'Match status'];
export const statusLabels: Record<OpdMedicine['match_status'], string> = {
  catalog_exact: 'Exact catalog match',
  fuzzy_corrected: 'Fuzzy candidate',
  needs_review: 'Needs review',
  unverified_handwritten: 'Verify manually',
};

export const sampleImage = '/assets/opd-prescription-demo.png';
const safety = 'Verify matched medicines with a licensed doctor or pharmacist before dispensing.';
export const sampleResult: OpdResult = {
  patient_details: { patient_name: 'Demo' },
  doctor_clinic_details: { clinic_name: 'Training Clinic' },
  diagnosis: '',
  follow_up_date: '',
  full_page_preserved: true,
  auto_crop_disabled: true,
  bytes_stored_on_disk: 0,
  original_dimensions: [165, 234],
  low_dpi_enhanced: true,
  medicines: [
    { raw_line: 'Dollo650 BD', matched_brand: 'Dolo 650', generic_salt: 'Paracetamol (650mg)',
      dosage_form: '', strength: '650', frequency: 'BD (twice daily)', duration: '', confidence: 0.97,
      match_status: 'fuzzy_corrected', catalog_source: 'core_indian_pharma' },
    { raw_line: 'Pan D OD', matched_brand: 'Pan-D', generic_salt: 'Domperidone (30mg) + Pantoprazole (40mg)',
      dosage_form: '', strength: '', frequency: 'OD (once daily)', duration: '', confidence: 1,
      match_status: 'catalog_exact', catalog_source: 'core_indian_pharma' },
  ],
  missing_fields: ['doctor_name', 'diagnosis', 'follow_up_date', 'medicine_1_duration', 'medicine_2_strength', 'medicine_2_duration'],
  clean_text: 'Training Clinic\nPatient: Demo\nRx\nDollo650 BD\nPan D OD\nReview:',
  patient_voice_summary: 'The sample scan found two possible medicine entries. ' + safety +
    ' Ask them to confirm the dose, schedule and duration from the original sheet.',
  clinical_safety_notice: safety,
};

export function confirmedLine(med: OpdMedicine): string {
  if (!med.reviewer_confirmed) return med.raw_line;
  return med.matched_brand + ' · Original reading — ' + med.raw_line;
}

export function missingSummary(medicines: OpdMedicine[], missing: string[]): string[] {
  const metadata = missing.filter((key) => !/^medicine(?:s$|_)/.test(key));
  const incomplete = medicines.filter((med) => !med.strength || !(med.frequency || med.written_schedule) || !med.duration).length;
  const summary: string[] = [];
  if (metadata.length) summary.push('Missing sheet details — ' + metadata.join(', ').replace(/_/g, ' '));
  if (incomplete) summary.push('Confirm dose, schedule or duration on ' + incomplete + (incomplete === 1 ? ' medicine line.' : ' medicine lines.'));
  if (!medicines.length) summary.push('No readable medicine lines.');
  return summary;
}

export function reviewerSummary(medicines: OpdMedicine[], notice: string, fallback: string): string {
  const confirmed = medicines.filter((med) => med.reviewer_confirmed).map((med) => med.matched_brand);
  if (!confirmed.length) return fallback;
  const names = confirmed.join(', ');
  const summary = names.length <= 850 ? 'Reviewer confirmed ' + names + '. ' :
    'The reviewer confirmed ' + confirmed.length + ' medicine lines. See the full list on screen. ';
  return summary + notice;
}

const speechLabels: Record<string, [string, string, string]> = {
  hi: ['समीक्षक ने इन नामों की पुष्टि की है।', 'पर्चे पर लिखे नामों की जाँच करें।',
    'दवा देने से पहले डॉक्टर या फ़ार्मासिस्ट से दवा का नाम, मात्रा और समय जाँच लें।'],
  ta: ['மதிப்பாய்வாளர் உறுதி செய்த பெயர்கள்.', 'மருந்துச் சீட்டில் உள்ள பெயர்களைச் சரிபார்க்கவும்.',
    'மருந்து வழங்கும் முன் மருத்துவர் அல்லது மருந்தாளரிடம் மருந்தின் பெயர், அளவு மற்றும் நேரத்தைச் சரிபார்க்கவும்.'],
  te: ['సమీక్షకుడు నిర్ధారించిన పేర్లు.', 'చీటీలోని మందుల పేర్లను సరిచూడండి.',
    'మందులు ఇచ్చే ముందు డాక్టర్ లేదా ఫార్మసిస్ట్‌తో మందు పేరు, మోతాదు మరియు సమయాన్ని నిర్ధారించుకోండి.'],
};

export function prescriptionSpeech(result: OpdResult, language: string): string | undefined {
  if (language === 'en') return result.patient_voice_summary;
  const labels = speechLabels[language];
  if (!labels) return undefined;
  const names = result.medicines.filter((med) => med.reviewer_confirmed).map((med) => med.matched_brand).join(', ');
  const intro = names && names.length <= 850 ? labels[0] + ' ' + names + '.' : labels[1];
  return intro + ' ' + labels[2];
}

export function confirmMedicine(result: OpdResult, index: number, choice: MedicineCandidate): OpdResult {
  if (!choice.brand.trim()) return result;
  const medicines = result.medicines.map((med, i) => {
    if (i !== index) return med;
    const updated: OpdMedicine = {
      ...med,
      reviewer_confirmed: true,
      matched_brand: choice.brand,
      generic_salt: choice.generic_salt,
      visual_rerank_verified: med.visual_rerank_verified && med.top_candidate?.brand === choice.brand,
      top_candidate: choice,
      alternatives: [],
      confidence: choice.name_only ? 0 : choice.similarity,
    };
    const sched = inferScheduleClass(updated);
    return {
      ...updated,
      schedule_class: sched,
      schedule_h1_register_required: sched === 'H1' || sched === 'X',
      schedule_x_physical_copy_required: sched === 'X',
    };
  });
  const missing = result.missing_fields.filter((key) => key !== 'medicine_' + (index + 1) + '_matched_brand');
  return {
    ...result, medicines, missing_fields: missing, missing_fields_summary: missingSummary(medicines, missing),
    original_medicine_lines: result.original_medicine_lines ?? result.medicines.map((med) => med.raw_line),
    patient_voice_summary: reviewerSummary(medicines, result.clinical_safety_notice, result.patient_voice_summary),
  };
}

const SCH_X_TOKENS = ['morphine', 'fentanyl', 'oxycodone', 'ketamine', 'pethidine', 'methylphenidate'];
const SCH_H1_TOKENS = [
  'cefixime', 'cefpodoxime', 'ceftriaxone', 'levofloxacin', 'moxifloxacin',
  'meropenem', 'linezolid', 'isoniazid', 'rifampicin', 'alprazolam',
  'zolpidem', 'diazepam', 'clonazepam', 'tramadol', 'codeine',
];
const OTC_TOKENS = ['paracetamol', 'acetaminophen', 'calcium', 'vitamin', 'ors', 'zinc', 'folic'];

export function inferScheduleClass(med: OpdMedicine): ScheduleClass {
  if (med.schedule_class) return med.schedule_class;
  const text = (med.generic_salt + ' ' + med.matched_brand).toLowerCase();
  if (!text.trim()) return 'UNVERIFIED';
  if (SCH_X_TOKENS.some((tok) => text.includes(tok))) return 'X';
  if (SCH_H1_TOKENS.some((tok) => text.includes(tok))) return 'H1';
  if (OTC_TOKENS.some((tok) => text.includes(tok)) && !text.includes('aceclofenac') && !text.includes('domperidone')) {
    return 'OTC';
  }
  return med.matched_brand ? 'H' : 'UNVERIFIED';
}

export function detectClientDuplicateSalts(medicines: OpdMedicine[]): string[] {
  const bySalt = new Map<string, number[]>();
  medicines.forEach((med, idx) => {
    const raw = (med.generic_salt || '').trim();
    if (!raw) return;
    raw.split('+').forEach((part) => {
      const clean = part.replace(/\([^)]*\)/g, '').trim().toLowerCase();
      if (clean.length < 3) return;
      const list = bySalt.get(clean) ?? [];
      list.push(idx + 1);
      bySalt.set(clean, list);
    });
  });
  const warnings: string[] = [];
  bySalt.forEach((rows, salt) => {
    if (rows.length >= 2) {
      warnings.push('Duplicate ingredient advisory: ' + salt + ' appears on lines ' + rows.join(', ') + '.');
    }
  });
  return warnings;
}

export function buildClientAbdmFhirBundle(result: OpdResult): Record<string, unknown> {
  const allConfirmed = result.medicines.length > 0 && result.medicines.every((m) => Boolean(m.reviewer_confirmed));
  const nowIso = new Date().toISOString();
  const medEntries = result.medicines.map((med, idx) => ({
    fullUrl: 'urn:uuid:medreq-' + (idx + 1),
    resource: {
      resourceType: 'MedicationRequest',
      id: 'medreq-' + (idx + 1),
      meta: { profile: ['https://nrces.in/ndhm/fhir/r4/StructureDefinition/MedicationRequest'] },
      status: med.reviewer_confirmed ? 'active' : 'draft',
      intent: med.reviewer_confirmed ? 'order' : 'proposal',
      medicationCodeableConcept: {
        text: [med.matched_brand || med.raw_line, med.generic_salt ? '(' + med.generic_salt + ')' : ''].filter(Boolean).join(' '),
      },
      dosageInstruction: [{
        text: [med.dosage_form, med.strength, med.frequency || med.written_schedule, med.duration].filter(Boolean).join(' · ') || med.raw_line,
      }],
      note: [{ text: 'India D&C Schedule: ' + inferScheduleClass(med) }],
    },
  }));
  return {
    resourceType: 'Bundle',
    meta: {
      versionId: '6.5.0',
      lastUpdated: nowIso,
      profile: ['https://nrces.in/ndhm/fhir/r4/StructureDefinition/DocumentBundle'],
    },
    type: 'document',
    timestamp: nowIso,
    intended_use_notice: result.intended_use_notice ?? 'Pharmacist-in-the-Loop Data Management Co-Pilot — not an autonomous medical device.',
    entry: [
      {
        fullUrl: 'urn:uuid:composition-rx',
        resource: {
          resourceType: 'Composition',
          meta: { profile: ['https://nrces.in/ndhm/fhir/r4/StructureDefinition/PrescriptionRecord'] },
          status: allConfirmed ? 'final' : 'preliminary',
          type: {
            coding: [{ system: 'http://snomed.info/sct', code: '440545006', display: 'Prescription record' }],
            text: 'Prescription record',
          },
          date: nowIso,
          title: 'OPD Prescription Record (VaaniSetu Co-Pilot)',
          section: [{ title: 'Prescription Medications', entry: medEntries.map((m) => ({ reference: m.fullUrl })) }],
        },
      },
      ...medEntries,
    ],
  };
}

export function scheduleH1CsvRows(result: OpdResult): string[][] {
  const headers = ['Prescriber', 'Drug Brand', 'Generic Salt', 'Schedule', 'Dosage Form', 'Strength', 'Duration', 'Reviewer Confirmed'];
  const rows = result.medicines.map((med) => [
    result.doctor_clinic_details.doctor_name || 'On Sheet',
    med.matched_brand || med.raw_line,
    med.generic_salt,
    inferScheduleClass(med),
    med.dosage_form,
    med.strength,
    med.duration,
    med.reviewer_confirmed ? 'TRUE' : 'FALSE',
  ]);
  return [headers, ...rows];
}

export function exportScheduleH1Csv(result: OpdResult): Blob {
  return new Blob([scheduleH1CsvRows(result).map(formatCsvRow).join('\r\n')], { type: 'text/csv;charset=utf-8' });
}

export function visibleCatalogOptions(med: OpdMedicine): MedicineCandidate[] {
  const options = med.alternatives?.length ? med.alternatives : med.top_candidate ? [med.top_candidate] : [];
  return options.filter(item => item.similarity >= 0.78);
}

export function medicineRows(result: OpdResult): string[][] {
  return result.medicines.map((med) => {
    const lead = visibleCatalogOptions(med)[0];
    const status = lead && !lead.brand ? 'Possible ingredient · Check spelling' : med.top_candidate?.name_only ?
      (med.reviewer_confirmed ? 'Name confirmed · Check strength' : 'Name only · Check strength') :
      med.reviewer_confirmed ? 'Reviewer confirmed' :
      med.context_recheck ? 'Recheck against sheet' : med.visual_rerank_verified ? 'Visual match · Needs review' : statusLabels[med.match_status];
    return [med.raw_line, med.matched_brand || lead?.brand || '', med.generic_salt || lead?.generic_salt || '',
      med.strength, [med.written_schedule, med.frequency].filter(Boolean).join(' · '), med.duration, med.confidence > 0 ? Math.round(med.confidence * 100) + '%' : '', status];
  });
}

export function opdExportRows(result: OpdResult): string[][] {
  const rows = medicineRows(result).map((row, index) => [...row, visibleCatalogOptions(result.medicines[index])
    .map((item) => [item.brand, item.dosage_form, item.generic_salt].filter(Boolean).join(' · ')).join(' / ')]);
  const originals = result.original_medicine_lines;
  const headers = originals ? ['Edited transcription', ...medicineHeaders.slice(1)] : medicineHeaders;
  const source = originals ? [['Original scan'], ...originals.map((line) => [line])] : [];
  return [[...headers, 'Catalog alternatives for review'], ...rows, [], ...source, ['Clinical safety notice', result.clinical_safety_notice],
    ['Missing / unreadable information', missingSummary(result.medicines, result.missing_fields).join(' ')]];
}

export function opdReportJson(result: OpdResult): string {
  const report = { ...result };
  delete report.enhanced_preview_b64;
  return JSON.stringify(result.original_medicine_lines ? {
    ...report, original_scan: result.clean_text, clean_text: result.medicines.map(confirmedLine).join('\n'),
  } : report, null, 2);
}

export function exportOpdCsv(result: OpdResult): Blob {
  return new Blob([opdExportRows(result).map(formatCsvRow).join('\r\n')], { type: 'text/csv;charset=utf-8' });
}

function xml(value: string): string {
  return Array.from(value).filter((character) => {
    const code = character.codePointAt(0) ?? 0;
    return code === 9 || code === 10 || code === 13 || (code >= 32 && code < 0xd800) ||
      (code >= 0xe000 && code <= 0xfffd) || code >= 0x10000;
  }).join('').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

export function exportOpdXlsx(result: OpdResult): Blob {
  const declaration = '<?xml version="1.0" encoding="UTF-8"?>';
  const sheetNS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main';
  const officeNS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
  const relNS = 'http://schemas.openxmlformats.org/package/2006/relationships';
  const rows = opdExportRows(result).map((row) => '<row>' + row.map((cell) =>
    '<c t="inlineStr"><is><t xml:space="preserve">' + xml(cell) + '</t></is></c>',
  ).join('') + '</row>').join('');
  const files = {
    '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
      '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' +
      '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
    '_rels/.rels': '<Relationships xmlns="' + relNS + '"><Relationship Id="rId1" Type="' + officeNS +
      '/officeDocument" Target="xl/workbook.xml"/></Relationships>',
    'xl/workbook.xml': '<workbook xmlns="' + sheetNS + '" xmlns:r="' + officeNS +
      '"><sheets><sheet name="Prescription review" sheetId="1" r:id="rId1"/></sheets></workbook>',
    'xl/_rels/workbook.xml.rels': '<Relationships xmlns="' + relNS + '"><Relationship Id="rId1" Type="' + officeNS +
      '/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
    'xl/worksheets/sheet1.xml': '<worksheet xmlns="' + sheetNS + '"><sheetData>' + rows + '</sheetData></worksheet>',
  };
  const bytes = zipSync(Object.fromEntries(Object.entries(files).map(([path, value]) => [path, strToU8(declaration + value)])));
  return new Blob([new Uint8Array(bytes)], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' });
}
