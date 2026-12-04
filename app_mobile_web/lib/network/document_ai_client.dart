import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../models/s2s_models.dart';
import 's2s_ws_client.dart';

enum DocSchemaMode {
  auto('auto', 'Schema: Auto'),
  idCard('id_card', 'ID Card'),
  gstInvoice('gst_invoice', 'GST Invoice'),
  medicalPrescription('medical_prescription', 'Medical Rx'),
  bankingKyc('banking_kyc', 'Banking/KYC'),
  govtCircular('govt_circular', 'Govt Circular'),
  generalPicture('general_picture', 'Picture Scene');

  const DocSchemaMode(this.apiValue, this.label);
  final String apiValue;
  final String label;
}

class DocumentQaResult {
  const DocumentQaResult({
    required this.question,
    required this.targetLang,
    required this.targetLanguageName,
    required this.grounded,
    required this.answer,
    required this.answerSource,
    required this.quotes,
    this.audioWavBytes,
    this.sampleRateHz = 24000,
    this.processingMs = 0.0,
    this.isOfflineFallback = false,
  });

  final String question;
  final String targetLang;
  final String targetLanguageName;
  final bool grounded;
  final String answer;
  final String answerSource;
  final List<String> quotes;
  final Uint8List? audioWavBytes;
  final int sampleRateHz;
  final double processingMs;
  final bool isOfflineFallback;

  factory DocumentQaResult.fromJson(Map<String, dynamic> json) {
    final audioB64 = json['audio_wav_b64'] as String?;
    return DocumentQaResult(
      question: (json['question'] as String?) ?? '',
      targetLang: (json['target_lang'] as String?) ?? 'hi',
      targetLanguageName: (json['target_language_name'] as String?) ?? 'Hindi',
      grounded: json['grounded'] == true,
      answer: (json['answer'] as String?) ?? '',
      answerSource: (json['answer_source'] as String?) ?? '',
      quotes: ((json['quotes'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => e.toString())
          .toList(growable: false),
      audioWavBytes:
          (audioB64 != null && audioB64.isNotEmpty) ? base64Decode(audioB64) : null,
      sampleRateHz: (json['sample_rate_hz'] as num?)?.toInt() ?? 24000,
      processingMs: (json['processing_ms'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

class ExtractedDocTable {
  const ExtractedDocTable({
    required this.headers,
    required this.rows,
    required this.markdown,
  });

  final List<String> headers;
  final List<List<String>> rows;
  final String markdown;

  factory ExtractedDocTable.fromJson(Map<String, dynamic> json) {
    final headers = ((json['headers'] as List<dynamic>?) ?? const <dynamic>[])
        .map((e) => e.toString())
        .toList(growable: false);
    final rows = ((json['rows'] as List<dynamic>?) ?? const <dynamic>[])
        .map(
          (row) => ((row as List<dynamic>?) ?? const <dynamic>[])
              .map((cell) => cell.toString())
              .toList(growable: false),
        )
        .toList(growable: false);
    return ExtractedDocTable(
      headers: headers,
      rows: rows,
      markdown: (json['markdown'] as String?) ?? '',
    );
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
        'headers': headers,
        'rows': rows,
        'markdown': markdown,
      };
}

class ImageQualitySummary {
  const ImageQualitySummary({
    required this.sharpnessScore,
    required this.postSharpnessScore,
    required this.brightness,
    required this.blurDetected,
    required this.glareDetected,
    required this.lowDpiDetected,
    required this.autoEnhanced,
    required this.needsRetakeWarning,
    required this.enhancementsApplied,
  });

  final double sharpnessScore;
  final double postSharpnessScore;
  final double brightness;
  final bool blurDetected;
  final bool glareDetected;
  final bool lowDpiDetected;
  final bool autoEnhanced;
  final bool needsRetakeWarning;
  final List<String> enhancementsApplied;

  factory ImageQualitySummary.fromJson(Map<String, dynamic> json) {
    return ImageQualitySummary(
      sharpnessScore: (json['sharpness_score'] as num?)?.toDouble() ?? 0.0,
      postSharpnessScore: (json['post_sharpness_score'] as num?)?.toDouble() ?? 0.0,
      brightness: (json['brightness'] as num?)?.toDouble() ?? 128.0,
      blurDetected: json['blur_detected'] == true,
      glareDetected: json['glare_detected'] == true,
      lowDpiDetected: json['low_dpi_detected'] == true,
      autoEnhanced: json['auto_enhanced'] == true,
      needsRetakeWarning: json['needs_retake_warning'] == true,
      enhancementsApplied:
          ((json['enhancements_applied'] as List<dynamic>?) ?? const <dynamic>[])
              .map((e) => e.toString())
              .toList(growable: false),
    );
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
        'sharpness_score': sharpnessScore,
        'post_sharpness_score': postSharpnessScore,
        'brightness': brightness,
        'blur_detected': blurDetected,
        'glare_detected': glareDetected,
        'low_dpi_detected': lowDpiDetected,
        'auto_enhanced': autoEnhanced,
        'needs_retake_warning': needsRetakeWarning,
        'enhancements_applied': enhancementsApplied,
      };
}

class ValidationCheckItem {
  const ValidationCheckItem({
    required this.id,
    required this.label,
    required this.passed,
    required this.detail,
  });

  final String id;
  final String label;
  final bool passed;
  final String detail;

  factory ValidationCheckItem.fromJson(Map<String, dynamic> json) {
    return ValidationCheckItem(
      id: (json['id'] as String?) ?? 'check',
      label: (json['label'] as String?) ?? 'Verified',
      passed: json['passed'] != false,
      detail: (json['detail'] as String?) ?? '',
    );
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
        'id': id,
        'label': label,
        'passed': passed,
        'detail': detail,
      };
}

class DocumentValidationSummary {
  const DocumentValidationSummary({
    required this.checks,
    required this.needsHumanReview,
    required this.checksPassed,
    required this.checksTotal,
  });

  final List<ValidationCheckItem> checks;
  final bool needsHumanReview;
  final int checksPassed;
  final int checksTotal;

  factory DocumentValidationSummary.fromJson(Map<String, dynamic> json) {
    final items = ((json['checks'] as List<dynamic>?) ?? const <dynamic>[])
        .map((e) => ValidationCheckItem.fromJson(e as Map<String, dynamic>))
        .toList(growable: false);
    return DocumentValidationSummary(
      checks: items,
      needsHumanReview: json['needs_human_review'] == true,
      checksPassed: (json['checks_passed'] as num?)?.toInt() ?? items.length,
      checksTotal: (json['checks_total'] as num?)?.toInt() ?? items.length,
    );
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
        'checks': checks.map((c) => c.toJson()).toList(growable: false),
        'needs_human_review': needsHumanReview,
        'checks_passed': checksPassed,
        'checks_total': checksTotal,
      };
}

class DocumentBoundingBox {
  const DocumentBoundingBox({
    required this.page,
    required this.bbox,
    required this.text,
    required this.confidence,
    required this.confidenceTier,
    this.kind = 'line',
    this.fieldKey = '',
  });

  final int page;
  final List<double> bbox; // Normalized [x0, y0, x1, y1] in 0.0..1.0
  final String text;
  final double confidence;
  final String confidenceTier; // high | medium | review
  final String kind; // field | table | line | heading
  final String fieldKey;

  double get x0 => bbox.isNotEmpty ? bbox[0] : 0.05;
  double get y0 => bbox.length > 1 ? bbox[1] : 0.05;
  double get x1 => bbox.length > 2 ? bbox[2] : 0.95;
  double get y1 => bbox.length > 3 ? bbox[3] : 0.12;

  factory DocumentBoundingBox.fromJson(Map<String, dynamic> json) {
    final raw = ((json['bbox'] as List<dynamic>?) ?? const <dynamic>[0.05, 0.05, 0.95, 0.12])
        .map((e) => (e as num).toDouble())
        .toList(growable: false);
    final nx0 = (raw.isNotEmpty ? raw[0] : 0.05).clamp(0.0, 0.99);
    final ny0 = (raw.length > 1 ? raw[1] : 0.05).clamp(0.0, 0.99);
    final nx1 = (raw.length > 2 ? raw[2] : nx0 + 0.1).clamp(nx0 + 0.01, 1.0);
    final ny1 = (raw.length > 3 ? raw[3] : ny0 + 0.04).clamp(ny0 + 0.01, 1.0);
    final conf = ((json['confidence'] as num?)?.toDouble() ?? 0.9).clamp(0.0, 1.0);
    final tier = (json['confidence_tier'] as String?) ??
        (conf >= 0.85 ? 'high' : (conf >= 0.65 ? 'medium' : 'review'));
    return DocumentBoundingBox(
      page: ((json['page'] as num?)?.toInt() ?? 1).clamp(1, 100),
      bbox: <double>[nx0, ny0, nx1, ny1],
      text: (json['text'] as String?) ?? '',
      confidence: conf,
      confidenceTier: tier,
      kind: (json['kind'] as String?) ?? 'line',
      fieldKey: (json['field_key'] as String?) ?? '',
    );
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
        'page': page,
        'bbox': bbox,
        'text': text,
        'confidence': confidence,
        'confidence_tier': confidenceTier,
        'kind': kind,
        'field_key': fieldKey,
      };
}

class DocumentPagePreview {
  const DocumentPagePreview({
    required this.page,
    required this.width,
    required this.height,
    required this.mime,
    required this.imageBytes,
  });

  final int page;
  final int width;
  final int height;
  final String mime;
  final Uint8List imageBytes;

  factory DocumentPagePreview.fromJson(Map<String, dynamic> json) {
    final b64 = (json['data_b64'] as String?) ?? '';
    return DocumentPagePreview(
      page: ((json['page'] as num?)?.toInt() ?? 1).clamp(1, 100),
      width: ((json['width'] as num?)?.toInt() ?? 400).clamp(64, 2400),
      height: ((json['height'] as num?)?.toInt() ?? 300).clamp(64, 2400),
      mime: (json['mime'] as String?) ?? 'image/jpeg',
      imageBytes: b64.isNotEmpty ? base64Decode(b64) : Uint8List(0),
    );
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
        'page': page,
        'width': width,
        'height': height,
        'mime': mime,
        'data_b64': base64Encode(imageBytes),
      };
}

class PageIndexEntry {
  const PageIndexEntry({
    required this.page,
    required this.detectedCategory,
    required this.relevanceScore,
    required this.hasTables,
    required this.charCount,
  });

  final int page;
  final String detectedCategory;
  final double relevanceScore;
  final bool hasTables;
  final int charCount;

  factory PageIndexEntry.fromJson(Map<String, dynamic> json) {
    return PageIndexEntry(
      page: ((json['page'] as num?)?.toInt() ?? 1).clamp(1, 100),
      detectedCategory: (json['detected_category'] as String?) ?? 'DIGITAL_DOC',
      relevanceScore: ((json['relevance_score'] as num?)?.toDouble() ?? 0.5).clamp(0.0, 1.0),
      hasTables: json['has_tables'] == true,
      charCount: (json['char_count'] as num?)?.toInt() ?? 0,
    );
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
        'page': page,
        'detected_category': detectedCategory,
        'relevance_score': relevanceScore,
        'has_tables': hasTables,
        'char_count': charCount,
      };
}

class DocumentAiResult {
  const DocumentAiResult({
    required this.filename,
    required this.detectedFormat,
    required this.pageCount,
    required this.sourceFlores,
    required this.targetLang,
    required this.targetLanguageName,
    required this.domain,
    required this.documentType,
    this.docCategory = 'DIGITAL_DOC',
    this.schemaMode = 'auto',
    this.structuredSchema = const <String, dynamic>{},
    required this.ocrEngine,
    required this.redactedPii,
    required this.redactedCount,
    required this.bytesStoredOnDisk,
    required this.processingMs,
    required this.rawText,
    required this.markdown,
    required this.html,
    required this.csv,
    required this.tables,
    required this.fields,
    required this.translatedText,
    required this.translatedMarkdown,
    required this.translatedHtml,
    required this.translatedCsv,
    required this.translatedTables,
    required this.translatedFields,
    required this.summaryForSpeech,
    this.imageQuality,
    this.validationReport,
    this.sceneDetails = const <String, dynamic>{},
    this.pageIndexSummary = const <PageIndexEntry>[],
    this.boundingBoxes = const <DocumentBoundingBox>[],
    this.pagePreviews = const <DocumentPagePreview>[],
    this.audioWavBytes,
    this.sampleRateHz = 24000,
    this.isOfflineFallback = false,
  });

  final String filename;
  final String detectedFormat;
  final int pageCount;
  final String sourceFlores;
  final String targetLang;
  final String targetLanguageName;
  final String domain;
  final String documentType;
  final String docCategory;
  final String schemaMode;
  final Map<String, dynamic> structuredSchema;
  final String ocrEngine;
  final bool redactedPii;
  final int redactedCount;
  final int bytesStoredOnDisk;
  final double processingMs;
  final String rawText;
  final String markdown;
  final String html;
  final String csv;
  final List<ExtractedDocTable> tables;
  final Map<String, String> fields;
  final String translatedText;
  final String translatedMarkdown;
  final String translatedHtml;
  final String translatedCsv;
  final List<ExtractedDocTable> translatedTables;
  final Map<String, String> translatedFields;
  final String summaryForSpeech;
  final ImageQualitySummary? imageQuality;
  final DocumentValidationSummary? validationReport;
  final Map<String, dynamic> sceneDetails;
  final List<PageIndexEntry> pageIndexSummary;
  final List<DocumentBoundingBox> boundingBoxes;
  final List<DocumentPagePreview> pagePreviews;
  final Uint8List? audioWavBytes;
  final int sampleRateHz;
  final bool isOfflineFallback;

  factory DocumentAiResult.fromJson(Map<String, dynamic> json) {
    final audioB64 = json['audio_wav_b64'] as String?;
    final rawQuality = json['image_quality'] as Map<String, dynamic>?;
    final rawValidation = json['validation_report'] as Map<String, dynamic>?;
    return DocumentAiResult(
      filename: (json['filename'] as String?) ?? 'document',
      detectedFormat: (json['detected_format'] as String?) ?? 'text',
      pageCount: (json['page_count'] as num?)?.toInt() ?? 1,
      sourceFlores: (json['source_flores'] as String?) ?? 'eng_Latn',
      targetLang: (json['target_lang'] as String?) ?? 'hi',
      targetLanguageName: (json['target_language_name'] as String?) ?? 'Hindi',
      domain: (json['domain'] as String?) ?? 'general',
      documentType: (json['document_type'] as String?) ?? 'general_document',
      docCategory: (json['doc_category'] as String?) ?? 'DIGITAL_DOC',
      schemaMode: (json['schema_mode'] as String?) ?? 'auto',
      structuredSchema: ((json['structured_schema'] as Map<String, dynamic>?) ??
          const <String, dynamic>{}),
      ocrEngine: (json['ocr_engine'] as String?) ?? 'pymupdf+rapidocr',
      redactedPii: json['redacted_pii'] == true,
      redactedCount: (json['redacted_count'] as num?)?.toInt() ?? 0,
      bytesStoredOnDisk: (json['bytes_stored_on_disk'] as num?)?.toInt() ?? 0,
      processingMs: (json['processing_ms'] as num?)?.toDouble() ?? 0.0,
      rawText: (json['raw_text'] as String?) ?? '',
      markdown: (json['markdown'] as String?) ?? '',
      html: (json['html'] as String?) ?? '',
      csv: (json['csv'] as String?) ?? '',
      tables: ((json['tables'] as List<dynamic>?) ?? const <dynamic>[])
          .map((t) => ExtractedDocTable.fromJson(t as Map<String, dynamic>))
          .toList(growable: false),
      fields: ((json['fields'] as Map<String, dynamic>?) ?? const <String, dynamic>{})
          .map((k, v) => MapEntry(k, v.toString())),
      translatedText: (json['translated_text'] as String?) ?? '',
      translatedMarkdown: (json['translated_markdown'] as String?) ?? '',
      translatedHtml: (json['translated_html'] as String?) ?? '',
      translatedCsv: (json['translated_csv'] as String?) ?? '',
      translatedTables: ((json['translated_tables'] as List<dynamic>?) ?? const <dynamic>[])
          .map((t) => ExtractedDocTable.fromJson(t as Map<String, dynamic>))
          .toList(growable: false),
      translatedFields:
          ((json['translated_fields'] as Map<String, dynamic>?) ?? const <String, dynamic>{})
              .map((k, v) => MapEntry(k, v.toString())),
      summaryForSpeech: (json['summary_for_speech'] as String?) ?? '',
      imageQuality: (rawQuality != null && rawQuality.isNotEmpty)
          ? ImageQualitySummary.fromJson(rawQuality)
          : null,
      validationReport: (rawValidation != null && rawValidation.isNotEmpty)
          ? DocumentValidationSummary.fromJson(rawValidation)
          : null,
      sceneDetails:
          ((json['scene_details'] as Map<String, dynamic>?) ?? const <String, dynamic>{}),
      pageIndexSummary: ((json['page_index_summary'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => PageIndexEntry.fromJson(e as Map<String, dynamic>))
          .toList(growable: false),
      boundingBoxes: ((json['bounding_boxes'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => DocumentBoundingBox.fromJson(e as Map<String, dynamic>))
          .toList(growable: false),
      pagePreviews: ((json['page_previews'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => DocumentPagePreview.fromJson(e as Map<String, dynamic>))
          .where((p) => p.imageBytes.isNotEmpty)
          .toList(growable: false),
      audioWavBytes:
          (audioB64 != null && audioB64.isNotEmpty) ? base64Decode(audioB64) : null,
      sampleRateHz: (json['sample_rate_hz'] as num?)?.toInt() ?? 24000,
    );
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
        'filename': filename,
        'detected_format': detectedFormat,
        'page_count': pageCount,
        'source_flores': sourceFlores,
        'target_lang': targetLang,
        'target_language_name': targetLanguageName,
        'domain': domain,
        'document_type': documentType,
        'doc_category': docCategory,
        'schema_mode': schemaMode,
        if (structuredSchema.isNotEmpty) 'structured_schema': structuredSchema,
        'ocr_engine': ocrEngine,
        'redacted_pii': redactedPii,
        'redacted_count': redactedCount,
        'bytes_stored_on_disk': bytesStoredOnDisk,
        'dpdp_compliant': true,
        'processing_ms': processingMs,
        if (imageQuality != null) 'image_quality': imageQuality!.toJson(),
        if (validationReport != null) 'validation_report': validationReport!.toJson(),
        if (sceneDetails.isNotEmpty) 'scene_details': sceneDetails,
        if (pageIndexSummary.isNotEmpty)
          'page_index_summary': pageIndexSummary.map((p) => p.toJson()).toList(growable: false),
        if (boundingBoxes.isNotEmpty)
          'bounding_boxes': boundingBoxes.map((b) => b.toJson()).toList(growable: false),
        'raw_text': rawText,
        'markdown': markdown,
        'html': html,
        'csv': csv,
        'tables': tables.map((t) => t.toJson()).toList(growable: false),
        'fields': fields,
        'translated_text': translatedText,
        'translated_markdown': translatedMarkdown,
        'translated_html': translatedHtml,
        'translated_csv': translatedCsv,
        'translated_tables': translatedTables.map((t) => t.toJson()).toList(growable: false),
        'translated_fields': translatedFields,
        'summary_for_speech': summaryForSpeech,
        'sample_rate_hz': sampleRateHz,
      };
}

class SampleIndianDocument {
  const SampleIndianDocument({
    required this.id,
    required this.title,
    required this.subtitle,
    required this.filename,
    required this.domain,
    required this.rawText,
  });

  final String id;
  final String title;
  final String subtitle;
  final String filename;
  final SpeechDomain domain;
  final String rawText;
}

const List<SampleIndianDocument> kSampleIndianDocuments = <SampleIndianDocument>[
  SampleIndianDocument(
    id: 'opd_rx',
    title: 'Hospital OPD Prescription',
    subtitle: 'Vitals, dosage table & masked patient PII',
    filename: 'apollo_opd_prescription.txt',
    domain: SpeechDomain.medical,
    rawText: '''# District General Hospital — OPD Prescription
Patient Name: Rajeshwari Devi
OPD Reg No: OPD-2026-4418
Contact Phone: +91-9810012345
Aadhaar ID: 1234 5678 9012
BP: 138/86 mmHg
SpO2: 98% on room air
| Medicine | Dosage | Timing | Duration |
| --- | --- | --- | --- |
| Tab Paracetamol 650mg | 1 Tablet | SOS for Fever | 5 Days |
| Cap Amoxicillin 500mg | 1 Capsule | 1-0-1 After Food | 5 Days |
| ORS Sachet | 1 Packet in 1L water | Sip through day | 3 Days |
- Drink 3 litres of clean boiled water daily and rest indoors.
- Return to Emergency Counter 2 immediately if fever exceeds 102 F.''',
  ),
  SampleIndianDocument(
    id: 'gst_invoice',
    title: 'GST Logistics Invoice',
    subtitle: 'HSN freight table, GST & UPI masking',
    filename: 'gst_freight_invoice.txt',
    domain: SpeechDomain.banking,
    rawText: '''# BharatFreight Logistics — Tax Invoice (GST)
Invoice No: BF-INV-88412
Route: Kanpur Hub -> Chennai Port
UPI Settlement: billing@okhdfcbank
Accounts Email: dispatch@bharatfreight.in
PAN No: ABCDE1234F
| Item Description | HSN | Qty | Taxable INR |
| --- | --- | --- | --- |
| Industrial Servo 5kVA | 8504 | 4 Units | 48000 |
| Armoured Copper Cable | 8544 | 120 m | 14400 |
Total Payable (incl. 18% GST): INR 73,632
- Delivery challan must be counter-signed at Gate 3 warehouse.''',
  ),
  SampleIndianDocument(
    id: 'rail_circular',
    title: 'Railway Platform Notice',
    subtitle: 'Station announcement & train reschedule table',
    filename: 'nr_station_circular.txt',
    domain: SpeechDomain.travel,
    rawText: '''# Northern Railway — Passenger Diversion Circular
Circular ID: NR-CNB-2026-19
Station: Kanpur Central (CNB)
Helpline Contact: +91-9810998877
| Train No | Train Name | Old PF | New PF | Departure |
| --- | --- | --- | --- | --- |
| 12004 | Swarna Shatabdi | PF 2 | PF 5 | 06:10 hrs |
| 12451 | Shram Shakti Exp | PF 1 | PF 4 | 23:55 hrs |
- Passengers with senior-citizen assistance should report to Enquiry Counter 1.
- Battery-operated platform buggies depart every 10 minutes near North Footbridge.''',
  ),
  SampleIndianDocument(
    id: 'medicine_strip_photo',
    title: 'Medicine Strip / Sign Photo',
    subtitle: 'Blurry photo CLAHE restore + visual scene + Read Aloud',
    filename: 'dolo650_blister_photo.txt',
    domain: SpeechDomain.medical,
    rawText: '''# Visual Picture Extraction — Blister Strip Photo
Scene Summary: Blue/Silver aluminum blister strip photographed in warm indoor light (glare equalized).
Brand & Strength: DOLO 650 (Paracetamol IP 650 mg)
Batch No: DL-4082 · Expiry: 10/2027 · MRP: INR 33.76
Warning: Taking more than daily dose may cause liver harm; consult doctor for persistent fever.
- Take 1 tablet SOS when body temperature exceeds 100 F after food.''',
  ),
];

/// HTTP + offline local Document AI client mirroring `/v1/documents/*`.
class DocumentAiClient {
  DocumentAiClient({http.Client? httpClient})
      : _httpClient = httpClient ?? http.Client(),
        _ownsClient = httpClient == null;

  final http.Client _httpClient;
  final bool _ownsClient;

  static final RegExp _mangledRedactedRe =
      RegExp(r'\[\s*REDACTED\s*[_\s]+\s*([A-Z0-9_]+)\s*\]', caseSensitive: false);
  static final RegExp _aadhaarRe = RegExp(r'\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b');
  static final RegExp _panRe = RegExp(r'\b[A-Z]{5}[0-9]{4}[A-Z]\b');
  static final RegExp _unionPiiRe = RegExp(
    r'(\[REDACTED_[A-Z0-9_]+\])'
    r'|([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})'
    r'|(\b[A-Za-z0-9._-]{2,}@(?:ok[a-z]+|upi|ybl|ibl|axl|paytm|icici|hdfc|sbi)\b)'
    r'|(\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b)'
    r'|((?:\+91[\s-]?)?\b[6-9]\d{4}[\s-]?\d{5}\b)',
    caseSensitive: false,
  );

  static String normalizeRedactedTags(String input) {
    if (input.isEmpty) return '';
    var norm = input.replaceAllMapped(_mangledRedactedRe, (m) {
      final kind = (m.group(1) ?? 'PII').toUpperCase().replaceAll(' ', '');
      return '[REDACTED_$kind]';
    });
    norm = norm.replaceAllMapped(
      RegExp(r'(\[REDACTED_[A-Z0-9_]+\])\s*(?:@\s*)?\1'),
      (m) => m.group(1)!,
    );
    return norm;
  }

  static const Map<String, Map<String, String>> _sampleTranslations =
      <String, Map<String, String>>{
    'opd_rx': <String, String>{
      'hi':
          'जिला सामान्य अस्पताल — ओपीडी पर्चा: बुखार के लिए टैबलेट पैरासिटामोल 650mg और खाने के बाद कैप्सूल एमोक्सिसिलिन 500mg दिन में दो बार 5 दिन लें। प्रतिदिन 3 लीटर उबला पानी पिएं। तेज बुखार होने पर काउंटर 2 पर आएं।',
      'ta':
          'மாவட்ட பொது மருத்துவமனை — OPD மருந்துச்சீட்டு: காய்ச்சலுக்கு பாராசிட்டமால் 650mg மாத்திரையும், உணவுக்குப் பின் அமோக்ஸிசிலின் 500mg காலை-மாலை 5 நாட்களும் எடுத்துக் கொள்ளவும். தினமும் 3 லிட்டர் கொதித்த நீர் குடிக்கவும்.',
      'te':
          'జిల్లా సాధారణ ఆసుపత్రి — OPD చీటీ: జ్వరానికి పారాసిటమాల్ 650mg మాత్ర, భోజనం తర్వాత అమోక్సిసిలిన్ 500mg రోజుకు రెండు సార్లు 5 రోజులు వేసుకోండి. రోజూ 3 లీటర్ల కాచిన నీరు త్రాగండి.',
      'bn':
          'জেলা সাধারণ হাসপাতাল — ওপিডি প্রেসক্রিপশন: জ্বরের জন্য প্যারাসিটামল ৬৫০ মিগ্রা এবং খাবারের পর অ্যামক্সিসিলিন ৫০০ মিগ্রা দিনে দুবার ৫ দিন খান। প্রতিদিন ৩ লিটার ফুটানো জল পান করুন।',
      'mr':
          'जिल्हा सामान्य रुग्णालय — ओपीडी प्रिस्क्रिप्शन: तापासाठी पॅरासिटामॉल ६५० मिग्रॅ गोळी आणि जेवणानंतर अमोक्सिसिलिन ५०० मिग्रॅ दिवसातून दोनदा ५ दिवस घ्या. दररोज ३ लिटर उकळलेले पाणी प्या.',
    },
    'gst_invoice': <String, String>{
      'hi':
          'भारतफ्रेट लॉजिस्टिक्स जीएसटी चालान (BF-INV-88412): कानपुर हब से चेन्नई पोर्ट। कुल देय राशि (18% जीएसटी सहित): INR 73,632। गेट 3 गोदाम पर डिलीवरी चालान पर हस्ताक्षर कराएं।',
      'ta':
          'பாரத்ஃபிரைட் லாஜிஸ்டிக்ஸ் GST விலைப்பட்டியல் (BF-INV-88412): கான்பூர் முதல் சென்னை துறைமுகம். மொத்தத் தொகை (18% GST உட்பட): INR 73,632. கேட் 3 கிடங்கில் ஒப்புதல் பெறவும்.',
      'te':
          'భారత్‌ఫ్రైట్ లాజిస్టిక్స్ GST బిల్లు (BF-INV-88412): కాన్పూర్ నుండి చెన్నై పోర్ట్. మొత్తం చెల్లింపు (18% GST తో): INR 73,632.',
      'bn':
          'ভারতফ্রেইট লজিস্টিকস জিএসটি চালান (BF-INV-88412): কানপুর থেকে চেন্নাই পোর্ট। মোট প্রদেয় (১৮% জিএসটি সহ): INR 73,632।',
      'mr':
          'भारतफ्रेट लॉजिस्टिक्स जीएसटी बीजक (BF-INV-88412): कानपूर ते चेन्नई पोर्ट. एकूण देय रक्कम (१८% जीएसटी सह): INR 73,632.',
    },
    'rail_circular': <String, String>{
      'hi':
          'उत्तर रेलवे यात्री सूचना (कानपुर सेंट्रल CNB): 12004 स्वर्ण शताब्दी अब प्लेटफॉर्म 2 के बजाय प्लेटफॉर्म 5 से 06:10 बजे और 12451 श्रम शक्ति एक्सप्रेस प्लेटफॉर्म 1 के बजाय प्लेटफॉर्म 4 से 23:55 बजे रवाना होगी।',
      'ta':
          'வடக்கு ரயில்வே அறிவிப்பு (கான்பூர் CNB): 12004 ஸ்வர்ண சதாப்தி பிளாட்பாரம் 5-இல் இருந்தும், 12451 சிரம் சக்தி எக்ஸ்பிரஸ் பிளாட்பாரம் 4-இல் இருந்தும் புறப்படும்.',
      'te':
          'ఉత్తర రైల్వే ప్రకటన (కాన్పూర్ CNB): 12004 స్వర్ణ శతాబ్ది ప్లాట్‌ఫారమ్ 5 నుండి మరియు 12451 శ్రమ్ శక్తి ఎక్స్‌ప్రెస్ ప్లాట్‌ఫారమ్ 4 నుండి బయలుదేరును.',
      'bn':
          'উত্তর রেলওয়ে বিজ্ঞপ্তি (কানপুর CNB): ১২০০৪ স্বর্ণ শতাব্দী ৫ নম্বর প্ল্যাটফর্ম থেকে ০৬:১০টায় এবং ১২৪৫১ শ্রম শক্তি ৪ নম্বর প্ল্যাটফর্ম থেকে ২৩:৫৫টায় ছাড়বে।',
      'mr':
          'उत्तर रेल्वे प्रवासी सूचना (कानपूर CNB): १२००४ स्वर्ण शताब्दी प्लॅटफॉर्म ५ वरून ०६:१० वाजता आणि १२४५१ श्रम शक्ती एक्सप्रेस प्लॅटफॉर्म ४ वरून २३:५५ वाजता सुटेल.',
    },
    'medicine_strip_photo': <String, String>{
      'hi':
          'तस्वीर विवरण (डोलो 650 टैबलेट स्ट्रिप): पैरासिटामोल IP 650 मिलीग्राम। समाप्ति तिथि 10/2027, अधिकतम खुदरा मूल्य 33.76 रुपये। बुखार 100 F से अधिक होने पर भोजन के बाद 1 गोली लें।',
      'ta':
          'புகைப்பட விவரம் (Dolo 650 மாத்திரை): பாராசிட்டமால் IP 650 mg. காலாவதி: 10/2027, MRP ₹33.76. 100 F காய்ச்சலுக்கு உணவுக்குப் பின் 1 மாத்திரை எடுத்துக் கொள்ளவும்.',
      'te':
          'ఫోటో వివరాలు (Dolo 650 మాత్ర): పారాసిటమాల్ IP 650 mg. గడువు 10/2027, MRP ₹33.76. జ్వరం ఉన్నప్పుడు భోజనం తర్వాత 1 మాత్ర వేసుకోండి.',
      'bn':
          'ছবির বিবরণ (ডোলো ৬৫০ ট্যাবলেট): প্যারাসিটামল IP ৬৫০ মিগ্রা। মেয়াদ ১০/২০২৭, দাম ৩৩.৭৬ টাকা। জ্বর হলে খাবারের পর ১টি ট্যাবলেট খান।',
      'mr':
          'फोटो तपशील (डोलो ६५० गोळी): पॅरासिटामॉल IP ६५० मिग्रॅ. कालबाह्यता १०/२०२७, किंमत ₹३३.७६. ताप असल्यास जेवणानंतर १ गोळी घ्या.',
    },
  };

  void dispose() {
    if (_ownsClient) {
      _httpClient.close();
    }
  }

  Future<DocumentAiResult> processDocument({
    required String backendUrl,
    required Uint8List bytes,
    required String filename,
    required LanguageInfo targetLanguage,
    SpeechDomain domain = SpeechDomain.general,
    DocSchemaMode schemaMode = DocSchemaMode.auto,
    bool redactPii = true,
    bool translate = true,
    bool generateAudio = false,
    bool forceOfflineLocal = false,
    String? apiKey,
    String? sampleId,
  }) async {
    final trimmedBackend = backendUrl.trim();
    final isTextUpload = _isUtf8TextFilename(filename);

    if (forceOfflineLocal || trimmedBackend.isEmpty) {
      if (!isTextUpload) {
        throw StateError(
          'Live RTX / Cloud Server is required for scanned PDF & image OCR ($filename). Paste text or tap a Sample Doc for offline mode.',
        );
      }
      final rawText = utf8.decode(bytes, allowMalformed: true);
      return processLocalTextFallback(
        rawText: rawText,
        filename: filename,
        targetLanguage: targetLanguage,
        domain: domain,
        redactPii: redactPii,
        translate: translate,
        sampleId: sampleId,
      );
    }

    final baseUri = S2SWebSocketClient.normalizeHttpBaseUri(trimmedBackend);
    if (baseUri == null) {
      if (!isTextUpload) {
        throw StateError('Invalid backend server URL for Document AI upload.');
      }
      return processLocalTextFallback(
        rawText: utf8.decode(bytes, allowMalformed: true),
        filename: filename,
        targetLanguage: targetLanguage,
        domain: domain,
        redactPii: redactPii,
        translate: translate,
        sampleId: sampleId,
      );
    }

    final processUri = baseUri.replace(path: '/v1/documents/process');
    final request = http.MultipartRequest('POST', processUri);
    if (apiKey != null && apiKey.trim().isNotEmpty) {
      request.headers['X-API-Key'] = apiKey.trim();
    }
    request.fields['target_lang'] = targetLanguage.code;
    request.fields['domain'] = domain.apiValue;
    request.fields['schema_mode'] = schemaMode.apiValue;
    request.fields['output_format'] = 'all';
    request.fields['redact_pii'] = redactPii ? 'true' : 'false';
    request.fields['translate'] = translate ? 'true' : 'false';
    request.fields['generate_audio'] = generateAudio ? 'true' : 'false';
    request.files.add(
      http.MultipartFile.fromBytes(
        'file',
        bytes,
        filename: filename.trim().isEmpty ? 'document.txt' : filename.trim(),
      ),
    );

    final streamed = await _httpClient.send(request).timeout(const Duration(seconds: 90));
    final resp = await http.Response.fromStream(streamed);
    if (resp.statusCode != 200) {
      var detail = 'Document AI server returned HTTP ${resp.statusCode}';
      try {
        final decoded = jsonDecode(resp.body) as Map<String, dynamic>;
        final rawDetail = decoded['detail'];
        if (rawDetail != null && rawDetail.toString().isNotEmpty) {
          detail = rawDetail.toString();
        }
      } catch (_) {
        // Keep HTTP code message
      }
      throw StateError(detail);
    }

    final decoded = jsonDecode(resp.body) as Map<String, dynamic>;
    return DocumentAiResult.fromJson(decoded);
  }

  Future<Uint8List> synthesizeSpeechWav({
    required String backendUrl,
    required String text,
    required String targetLangCode,
    String speaker = 'auto',
    String? apiKey,
  }) async {
    final trimmed = text.trim();
    if (trimmed.isEmpty) {
      throw ArgumentError('Cannot read empty text aloud.');
    }
    final baseUri = S2SWebSocketClient.normalizeHttpBaseUri(backendUrl);
    if (baseUri == null) {
      throw StateError('No live Document AI server URL configured.');
    }
    final speakUri = baseUri.replace(path: '/v1/documents/speak');
    final headers = <String, String>{
      'Content-Type': 'application/json',
    };
    if (apiKey != null && apiKey.trim().isNotEmpty) {
      headers['X-API-Key'] = apiKey.trim();
    }
    final cappedText = trimmed.length > 1400 ? trimmed.substring(0, 1400) : trimmed;
    final resp = await _httpClient
        .post(
          speakUri,
          headers: headers,
          body: jsonEncode(<String, dynamic>{
            'text': cappedText,
            'target_lang': targetLangCode,
            'speaker': speaker,
          }),
        )
        .timeout(const Duration(seconds: 30));

    if (resp.statusCode != 200) {
      throw StateError('Read Aloud failed (HTTP ${resp.statusCode})');
    }
    return resp.bodyBytes;
  }

  Future<Uint8List> exportDocument({
    required String backendUrl,
    required DocumentAiResult result,
    required String exportFormat,
    bool preferTranslated = true,
    bool forceOfflineLocal = false,
    String? apiKey,
  }) async {
    final fmt = exportFormat.trim().toLowerCase();
    final activeMd = preferTranslated && result.translatedMarkdown.trim().isNotEmpty
        ? result.translatedMarkdown
        : (result.markdown.trim().isNotEmpty ? result.markdown : result.rawText);
    final activeHtml = preferTranslated && result.translatedHtml.trim().isNotEmpty
        ? result.translatedHtml
        : result.html;
    final activeCsv = preferTranslated && result.translatedCsv.trim().isNotEmpty
        ? result.translatedCsv
        : result.csv;
    final activeFields =
        preferTranslated && result.translatedFields.isNotEmpty ? result.translatedFields : result.fields;

    final baseUri =
        forceOfflineLocal ? null : S2SWebSocketClient.normalizeHttpBaseUri(backendUrl);
    if (baseUri != null) {
      final exportUri = baseUri.replace(path: '/v1/documents/export');
      final headers = <String, String>{'Content-Type': 'application/json'};
      if (apiKey != null && apiKey.trim().isNotEmpty) {
        headers['X-API-Key'] = apiKey.trim();
      }
      final resp = await _httpClient
          .post(
            exportUri,
            headers: headers,
            body: jsonEncode(<String, dynamic>{
              'export_format': fmt,
              'filename': result.filename,
              'target_lang': result.targetLang,
              'target_language_name': result.targetLanguageName,
              'doc_category': result.docCategory,
              'markdown': activeMd,
              'html': activeHtml,
              'csv': activeCsv,
              'fields': activeFields,
              if (result.validationReport != null)
                'validation_report': result.validationReport!.toJson(),
            }),
          )
          .timeout(const Duration(seconds: 30));
      if (resp.statusCode == 200) {
        return resp.bodyBytes;
      }
      throw StateError('Export $fmt failed (HTTP ${resp.statusCode})');
    }

    if (fmt == 'md') return Uint8List.fromList(utf8.encode('$activeMd\n'));
    if (fmt == 'csv') return Uint8List.fromList(utf8.encode('$activeCsv\n'));
    if (fmt == 'json') {
      return Uint8List.fromList(
        utf8.encode('${const JsonEncoder.withIndent('  ').convert(result.toJson())}\n'),
      );
    }
    if (fmt == 'html') {
      final doc =
          '<!DOCTYPE html><html><head><meta charset="utf-8" />'
          '<title>${_escapeHtml(result.filename)} — VaaniSetu</title>'
          '<style>body{font-family:sans-serif;max-width:860px;margin:28px auto;padding:0 18px;}'
          'table{width:100%;border-collapse:collapse;}th,td{border:1px solid #cbd5e1;padding:6px 10px;}'
          '@media print{body{margin:10mm;}}</style></head><body>'
          '<div><strong>VaaniSetu Document AI</strong> · ${_escapeHtml(result.docCategory)} · 0 B Stored on Disk</div>'
          '$activeHtml</body></html>';
      return Uint8List.fromList(utf8.encode(doc));
    }
    throw StateError('Connect Live RTX / Cloud Server to generate binary .docx packages.');
  }

  Future<DocumentQaResult> askDocumentQuestion({
    required String backendUrl,
    required DocumentAiResult result,
    required String question,
    required LanguageInfo targetLanguage,
    bool speakAnswer = false,
    bool forceOfflineLocal = false,
    String? apiKey,
  }) async {
    final trimmedQ = question.trim();
    if (trimmedQ.length < 2) {
      throw ArgumentError('Enter a short question about this document.');
    }

    final baseUri =
        forceOfflineLocal ? null : S2SWebSocketClient.normalizeHttpBaseUri(backendUrl);
    if (baseUri != null) {
      final qaUri = baseUri.replace(path: '/v1/documents/qa');
      final headers = <String, String>{'Content-Type': 'application/json'};
      if (apiKey != null && apiKey.trim().isNotEmpty) {
        headers['X-API-Key'] = apiKey.trim();
      }
      final resp = await _httpClient
          .post(
            qaUri,
            headers: headers,
            body: jsonEncode(<String, dynamic>{
              'extracted_markdown':
                  result.markdown.isNotEmpty ? result.markdown : result.rawText,
              'translated_markdown': result.translatedMarkdown,
              'question': trimmedQ,
              'target_lang': targetLanguage.code,
              'speak_answer': speakAnswer,
            }),
          )
          .timeout(const Duration(seconds: 45));
      if (resp.statusCode != 200) {
        throw StateError('Document Q&A failed (HTTP ${resp.statusCode})');
      }
      final decoded = jsonDecode(resp.body) as Map<String, dynamic>;
      return DocumentQaResult.fromJson(decoded);
    }

    // Grounded local offline Q&A over extracted + translated lines cleanly in RAM
    final lines = <String>[
      ...result.markdown.split('\n'),
      ...result.translatedMarkdown.split('\n'),
    ].map((e) => e.replaceFirst(RegExp(r'^#{1,4}\s*'), '').trim()).where((e) => e.isNotEmpty);
    final qTokens = RegExp(r'\w{2,}')
        .allMatches(trimmedQ.toLowerCase())
        .map((m) => m.group(0)!)
        .toSet();
    final scored = <({double score, String line})>[];
    for (final ln in lines.take(180)) {
      final lTokens = RegExp(r'\w{2,}')
          .allMatches(ln.toLowerCase())
          .map((m) => m.group(0)!)
          .toSet();
      final overlap = qTokens.intersection(lTokens).length.toDouble();
      if (overlap > 0) {
        scored.add((score: overlap, line: ln));
      }
    }
    scored.sort((a, b) => b.score.compareTo(a.score));
    final quotes = scored.isNotEmpty
        ? scored.take(3).map((e) => e.line).toList(growable: false)
        : lines.take(2).toList(growable: false);
    final grounded = scored.isNotEmpty;
    final cleanAnswer = redactIndianPii(quotes.join(' | ')).cleanText;
    return DocumentQaResult(
      question: trimmedQ,
      targetLang: targetLanguage.code,
      targetLanguageName: targetLanguage.name,
      grounded: grounded,
      answer: grounded
          ? 'Based on this document: $cleanAnswer'
          : 'Document highlights: $cleanAnswer',
      answerSource: cleanAnswer,
      quotes: quotes,
      isOfflineFallback: true,
    );
  }

  static bool _isUtf8TextFilename(String filename) {
    final lower = filename.toLowerCase().trim();
    return lower.endsWith('.txt') || lower.endsWith('.md') || !lower.contains('.');
  }

  static ({String cleanText, int count}) redactIndianPii(String input) {
    var count = 0;
    var text = input.replaceAllMapped(_unionPiiRe, (match) {
      if (match.group(1) != null) {
        return match.group(1)!;
      }
      count += 1;
      if (match.group(2) != null) return '[REDACTED_EMAIL]';
      if (match.group(3) != null) return '[REDACTED_UPI]';
      if (match.group(4) != null) return '[REDACTED_AADHAAR]';
      return '[REDACTED_PHONE]';
    });

    text = text.replaceAllMapped(
      RegExp(r'(\[REDACTED_[A-Z0-9_]+\])|(\b[A-Z]{5}[0-9]{4}[A-Z]\b)'),
      (match) {
        if (match.group(1) != null) return match.group(1)!;
        count += 1;
        return '[REDACTED_PAN]';
      },
    );
    return (cleanText: text, count: count);
  }

  static DocumentAiResult processLocalTextFallback({
    required String rawText,
    required String filename,
    required LanguageInfo targetLanguage,
    SpeechDomain domain = SpeechDomain.general,
    bool redactPii = true,
    bool translate = true,
    String? sampleId,
  }) {
    final sw = Stopwatch()..start();
    final unredactedRaw = rawText.replaceAll('\r\n', '\n').trim();
    final localValidation = _buildLocalValidation(unredactedRaw);
    var workingText = unredactedRaw;
    var redactedCount = 0;
    if (redactPii) {
      final redacted = redactIndianPii(workingText);
      workingText = redacted.cleanText;
      redactedCount = redacted.count;
    }

    final lines = workingText.split('\n');
    final fields = <String, String>{};
    final tables = <ExtractedDocTable>[];
    final mdLines = <String>[];
    final htmlParts = <String>['<article class="vaanisetu-doc">'];
    final csvBuffer = StringBuffer();

    var idx = 0;
    while (idx < lines.length) {
      final line = lines[idx].trimRight();
      final trimmed = line.trim();
      if (trimmed.isEmpty) {
        idx += 1;
        continue;
      }

      if (trimmed.startsWith('|') && trimmed.contains('|')) {
        final rawRows = <List<String>>[];
        while (idx < lines.length && lines[idx].trim().startsWith('|')) {
          final cells = lines[idx]
              .trim()
              .replaceAll(RegExp(r'^\|+|\|+$'), '')
              .split('|')
              .map((c) => c.trim())
              .toList(growable: false);
          final isSeparator = cells.isNotEmpty &&
              cells.every((c) => RegExp(r'^:?-{2,}:?$').hasMatch(c));
          if (!isSeparator && cells.isNotEmpty) {
            rawRows.add(cells);
          }
          idx += 1;
        }
        if (rawRows.isNotEmpty) {
          final headers = rawRows.first;
          final dataRows = rawRows.length > 1 ? rawRows.sublist(1) : <List<String>>[];
          final mdTable = StringBuffer()
            ..writeln('| ${headers.join(' | ')} |')
            ..writeln('| ${List<String>.filled(headers.length, '---').join(' | ')} |');
          for (final row in dataRows) {
            final padded = List<String>.generate(
              headers.length,
              (c) => c < row.length ? row[c] : '',
            );
            mdTable.writeln('| ${padded.join(' | ')} |');
          }
          final mdStr = mdTable.toString().trimRight();
          tables.add(ExtractedDocTable(headers: headers, rows: dataRows, markdown: mdStr));
          mdLines.add(mdStr);
          csvBuffer.writeln(headers.map(_csvEscape).join(','));
          for (final row in dataRows) {
            csvBuffer.writeln(row.map(_csvEscape).join(','));
          }
          htmlParts.add('<table><thead><tr>');
          for (final h in headers) {
            htmlParts.add('<th>${_escapeHtml(h)}</th>');
          }
          htmlParts.add('</tr></thead><tbody>');
          for (final row in dataRows) {
            htmlParts.add('<tr>');
            for (final cell in row) {
              htmlParts.add('<td>${_escapeHtml(cell)}</td>');
            }
            htmlParts.add('</tr>');
          }
          htmlParts.add('</tbody></table>');
        }
        continue;
      }

      final headingMatch = RegExp(r'^(#{1,4})\s+(.+)$').firstMatch(trimmed);
      if (headingMatch != null) {
        final level = headingMatch.group(1)!.length;
        final text = headingMatch.group(2)!.trim();
        mdLines.add('${'#' * level} $text');
        htmlParts.add('<h$level>${_escapeHtml(text)}</h$level>');
        idx += 1;
        continue;
      }

      final bulletMatch = RegExp(r'^(?:[-*•]|\d+[.)])\s+(.+)$').firstMatch(trimmed);
      if (bulletMatch != null) {
        final item = bulletMatch.group(1)!.trim();
        mdLines.add('- $item');
        htmlParts.add('<p>• ${_escapeHtml(item)}</p>');
        idx += 1;
        continue;
      }

      final kvMatch = RegExp(r'^([^:\n|]{2,48})\s*:\s+(.+?)$').firstMatch(trimmed);
      if (kvMatch != null) {
        fields[kvMatch.group(1)!.trim()] = kvMatch.group(2)!.trim();
      }
      mdLines.add(trimmed);
      htmlParts.add('<p>${_escapeHtml(trimmed)}</p>');
      idx += 1;
    }

    htmlParts.add('</article>');
    final markdown = mdLines.join('\n\n');
    final html = htmlParts.join('\n');
    final csv = csvBuffer.toString().trim();

    var translatedSummary = workingText;
    if (translate && targetLanguage.code != 'en') {
      final sampleMap = sampleId != null ? _sampleTranslations[sampleId] : null;
      final preset = sampleMap != null ? sampleMap[targetLanguage.code] : null;
      if (preset != null) {
        translatedSummary = preset;
      } else {
        translatedSummary =
            '[${targetLanguage.nativeName} · Offline Summary Preview — connect Live RTX server for full IndicTrans2 22×22 translation]\n\n$markdown';
      }
    }

    final translatedMd = translate ? '$translatedSummary\n\n${tables.map((t) => t.markdown).join('\n\n')}'.trim() : markdown;
    final speechText = translatedSummary.length > 600
        ? '${translatedSummary.substring(0, 600)}...'
        : translatedSummary;

    final category = sampleId == 'medicine_strip_photo'
        ? 'GENERAL_PICTURE'
        : (domain == SpeechDomain.medical || workingText.toLowerCase().contains('opd')
            ? 'MEDICAL_PRESCRIPTION'
            : (workingText.toLowerCase().contains('gst') ? 'GST_INVOICE' : 'DIGITAL_DOC'));

    final sampleQuality = sampleId == 'medicine_strip_photo'
        ? const ImageQualitySummary(
            sharpnessScore: 24.5,
            postSharpnessScore: 71.2,
            brightness: 168.0,
            blurDetected: true,
            glareDetected: true,
            lowDpiDetected: false,
            autoEnhanced: true,
            needsRetakeWarning: false,
            enhancementsApplied: <String>['upscale_300dpi', 'clahe_glare_fix', 'unsharp_mask'],
          )
        : null;

    final sampleScene = sampleId == 'medicine_strip_photo'
        ? <String, dynamic>{
            'mode': 'general_picture',
            'scene_summary':
                'Aluminum medicine blister strip (Dolo 650 Paracetamol IP 650 mg, Expiry 10/2027, MRP ₹33.76)',
            'labels_and_brands': <String>['DOLO 650', 'Paracetamol IP 650 mg', 'Batch DL-4082'],
            'actionable_details':
                '1 tablet SOS above 100 F after food · Expiry 10/2027 · Keep away from children',
          }
        : const <String, dynamic>{};

    final sampleBoxes = _buildSyntheticBoxesFromLines(
      lines,
      redactPii: redactPii,
      sampleId: sampleId,
    );
    final previewBytes = buildSyntheticDocumentPreviewBmp(sampleBoxes, width: 320, height: 240);
    final previewList = <DocumentPagePreview>[
      DocumentPagePreview(
        page: 1,
        width: 320,
        height: 240,
        mime: 'image/bmp',
        imageBytes: previewBytes,
      ),
    ];
    final pageIndex = <PageIndexEntry>[
      PageIndexEntry(
        page: 1,
        detectedCategory: category,
        relevanceScore: 0.94,
        hasTables: tables.isNotEmpty,
        charCount: workingText.length,
      ),
    ];

    sw.stop();
    return DocumentAiResult(
      filename: filename,
      detectedFormat: 'text_offline',
      pageCount: 1,
      sourceFlores: 'eng_Latn',
      targetLang: targetLanguage.code,
      targetLanguageName: targetLanguage.name,
      domain: domain.apiValue,
      documentType: _inferDocType(workingText, domain),
      docCategory: category,
      ocrEngine: 'local-layout-offline',
      redactedPii: redactPii,
      redactedCount: redactedCount,
      bytesStoredOnDisk: 0,
      processingMs: sw.elapsedMicroseconds / 1000.0,
      rawText: workingText,
      markdown: markdown,
      html: html,
      csv: csv,
      tables: tables,
      fields: fields,
      translatedText: translatedSummary,
      translatedMarkdown: translatedMd,
      translatedHtml: html,
      translatedCsv: csv,
      translatedTables: tables,
      translatedFields: fields,
      summaryForSpeech: speechText,
      imageQuality: sampleQuality,
      validationReport: localValidation,
      sceneDetails: sampleScene,
      pageIndexSummary: pageIndex,
      boundingBoxes: sampleBoxes,
      pagePreviews: previewList,
      isOfflineFallback: true,
    );
  }

  static List<DocumentBoundingBox> _buildSyntheticBoxesFromLines(
    List<String> lines, {
    required bool redactPii,
    String? sampleId,
  }) {
    final cleanLines = lines.map((l) => l.trim()).where((l) => l.isNotEmpty).take(16).toList();
    if (cleanLines.isEmpty) return const <DocumentBoundingBox>[];
    final boxes = <DocumentBoundingBox>[];
    final step = 0.84 / cleanLines.length;
    for (var i = 0; i < cleanLines.length; i++) {
      final raw = cleanLines[i];
      final y0 = (0.06 + i * step).clamp(0.02, 0.94);
      final y1 = (y0 + step * 0.78).clamp(y0 + 0.02, 0.98);
      final kv = RegExp(r'^([^:\n|]{2,48})\s*:\s+(.+?)$').firstMatch(raw);
      final cleanText = redactPii ? redactIndianPii(raw).cleanText : raw;
      final conf = i == 0 ? 0.98 : (sampleId == 'medicine_strip_photo' ? 0.82 : 0.93);
      boxes.add(
        DocumentBoundingBox(
          page: 1,
          bbox: <double>[0.06, y0, raw.startsWith('|') ? 0.94 : 0.88, y1],
          text: cleanText,
          confidence: conf,
          confidenceTier: conf >= 0.85 ? 'high' : 'medium',
          kind: raw.startsWith('#')
              ? 'heading'
              : (raw.startsWith('|') ? 'table' : (kv != null ? 'field' : 'line')),
          fieldKey: kv?.group(1)?.trim() ?? '',
        ),
      );
    }
    return boxes;
  }

  /// Generate a clean uncompressed 24-bit RGB BMP sheet showing box stripes in RAM (0 B disk).
  static Uint8List buildSyntheticDocumentPreviewBmp(
    List<DocumentBoundingBox> boxes, {
    int width = 320,
    int height = 240,
  }) {
    final rowStride = (width * 3 + 3) & ~3;
    final pixelBytes = rowStride * height;
    final fileSize = 54 + pixelBytes;
    final out = Uint8List(fileSize);
    final bd = ByteData.sublistView(out);
    out[0] = 0x42; // 'B'
    out[1] = 0x4D; // 'M'
    bd.setUint32(2, fileSize, Endian.little);
    bd.setUint32(10, 54, Endian.little);
    bd.setUint32(14, 40, Endian.little);
    bd.setInt32(18, width, Endian.little);
    bd.setInt32(22, height, Endian.little);
    bd.setUint16(26, 1, Endian.little);
    bd.setUint16(28, 24, Endian.little);
    bd.setUint32(34, pixelBytes, Endian.little);

    // Fill warm ivory paper background (R=248, G=249, B=252) -> BMP stores BGR
    for (var y = 0; y < height; y++) {
      final rowOff = 54 + y * rowStride;
      for (var x = 0; x < width; x++) {
        final px = rowOff + x * 3;
        final isBorder = x < 4 || x >= width - 4 || y < 4 || y >= height - 4;
        out[px] = isBorder ? 215 : 252;
        out[px + 1] = isBorder ? 222 : 249;
        out[px + 2] = isBorder ? 232 : 247;
      }
    }

    // Paint subtle slate ink bars inside each box band (flipped vertically for BMP bottom-up)
    for (final box in boxes.where((b) => b.page == 1)) {
      final px0 = (box.x0 * width).round().clamp(8, width - 10);
      final px1 = (box.x1 * width).round().clamp(px0 + 4, width - 8);
      final topPx = (box.y0 * height).round().clamp(8, height - 10);
      final botPx = ((topPx + 4).clamp(topPx + 2, (box.y1 * height).round())).clamp(topPx + 2, height - 8);
      for (var yTop = topPx; yTop <= botPx; yTop++) {
        final bmpY = height - 1 - yTop;
        final rowOff = 54 + bmpY * rowStride;
        for (var x = px0; x < px1; x++) {
          final px = rowOff + x * 3;
          final isHeader = box.kind == 'heading';
          out[px] = isHeader ? 98 : 145; // B
          out[px + 1] = isHeader ? 42 : 118; // G
          out[px + 2] = isHeader ? 16 : 95; // R
        }
      }
    }
    return out;
  }

  static DocumentValidationSummary? _buildLocalValidation(String rawText) {
    final checks = <ValidationCheckItem>[];
    final panMatch = _panRe.firstMatch(rawText.toUpperCase());
    if (panMatch != null) {
      final p = panMatch.group(0)!;
      checks.add(ValidationCheckItem(
        id: 'pan_format',
        label: 'PAN Format ✓',
        passed: true,
        detail: 'Masked ${p.substring(0, 2)}***${p.substring(8)}',
      ));
    }
    final aadhaarMatch = _aadhaarRe.firstMatch(rawText);
    if (aadhaarMatch != null) {
      final d = aadhaarMatch.group(0)!.replaceAll(RegExp(r'[\s-]'), '');
      checks.add(ValidationCheckItem(
        id: 'verhoeff_id',
        label: '12-Digit ID Masked ✓',
        passed: true,
        detail: 'XXXX XXXX ${d.substring(d.length - 4)}',
      ));
    }
    if (checks.isEmpty) return null;
    return DocumentValidationSummary(
      checks: checks,
      needsHumanReview: false,
      checksPassed: checks.length,
      checksTotal: checks.length,
    );
  }

  static String _inferDocType(String text, SpeechDomain domain) {
    final lower = text.toLowerCase();
    if (domain == SpeechDomain.medical || lower.contains('opd') || lower.contains('spo2')) {
      return 'medical_prescription';
    }
    if (domain == SpeechDomain.banking || lower.contains('invoice') || lower.contains('gst')) {
      return 'invoice_financial';
    }
    if (domain == SpeechDomain.travel || lower.contains('circular') || lower.contains('train')) {
      return 'travel_circular';
    }
    return 'structured_document';
  }

  static String _escapeHtml(String raw) => raw
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#39;');

  static String _csvEscape(String cell) {
    if (cell.contains(',') || cell.contains('"') || cell.contains('\n')) {
      return '"${cell.replaceAll('"', '""')}"';
    }
    return cell;
  }
}
