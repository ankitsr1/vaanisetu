import { strToU8, zipSync } from 'fflate';
import { formatCsvRow } from './csvSanitize';

export interface MedicineCandidate {
  brand: string;
  generic_salt: string;
  dosage_form: string;
  similarity: number;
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
  catalog_source: 'full_254k_sqlite' | 'core_indian_pharma' | 'none';
  alternatives?: MedicineCandidate[];
}

export interface OpdResult {
  patient_details: Record<string, string>;
  doctor_clinic_details: Record<string, string>;
  diagnosis: string;
  follow_up_date: string;
  medicines: OpdMedicine[];
  missing_fields: string[];
  full_page_preserved: true;
  auto_crop_disabled: true;
  bytes_stored_on_disk: 0;
  original_dimensions: [number, number];
  low_dpi_enhanced: boolean;
  enhanced_preview_b64?: string | null;
  clean_text: string;
  patient_voice_summary: string;
  clinical_safety_notice: string;
}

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

export function medicineRows(result: OpdResult): string[][] {
  return result.medicines.map((med) => [med.raw_line, med.matched_brand, med.generic_salt, med.strength,
    med.frequency, med.duration, med.confidence > 0 ? Math.round(med.confidence * 100) + '%' : '',
    statusLabels[med.match_status]]);
}

export function opdExportRows(result: OpdResult): string[][] {
  const rows = medicineRows(result).map((row, index) => [...row, (result.medicines[index].alternatives || [])
    .map((item) => [item.brand, item.dosage_form, item.generic_salt].filter(Boolean).join(' · ')).join(' / ')]);
  return [[...medicineHeaders, 'Catalog alternatives for review'], ...rows, [], ['Clinical safety notice', result.clinical_safety_notice],
    ['Missing / unreadable information', result.missing_fields.join(', ')]];
}

export function opdReportJson(result: OpdResult): string {
  const report = { ...result };
  delete report.enhanced_preview_b64;
  return JSON.stringify(report, null, 2);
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
