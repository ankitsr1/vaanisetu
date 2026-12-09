import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../models/s2s_models.dart';
import '../storage/app_settings.dart';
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

enum DocStudioTask {
  parse('parse', 'Parse'),
  extract('extract', 'Extract'),
  classify('classify', 'Classify'),
  split('split', 'Split'),
  translate('translate', 'Translate');

  const DocStudioTask(this.apiValue, this.label);
  final String apiValue;
  final String label;
}

class DocSchemaFieldSpec {
  const DocSchemaFieldSpec({
    required this.name,
    this.description = '',
    this.type = 'string',
    this.required = false,
  });

  final String name;
  final String description;
  final String type;
  final bool required;

  factory DocSchemaFieldSpec.fromJson(Map<String, dynamic> json) {
    return DocSchemaFieldSpec(
      name: (json['name'] as String?) ?? '',
      description: (json['description'] as String?) ?? '',
      type: (json['type'] as String?) ?? 'string',
      required: json['required'] == true,
    );
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
        'name': name,
        'description': description,
        'type': type,
        'required': required,
      };
}

class DocWorkflowTemplate {
  const DocWorkflowTemplate({
    required this.id,
    required this.name,
    required this.category,
    required this.schemaMode,
    required this.description,
    required this.fields,
  });

  final String id;
  final String name;
  final String category;
  final String schemaMode;
  final String description;
  final List<DocSchemaFieldSpec> fields;

  factory DocWorkflowTemplate.fromJson(Map<String, dynamic> json) {
    return DocWorkflowTemplate(
      id: (json['id'] as String?) ?? '',
      name: (json['name'] as String?) ?? '',
      category: (json['category'] as String?) ?? 'General',
      schemaMode: (json['schema_mode'] as String?) ?? 'auto',
      description: (json['description'] as String?) ?? '',
      fields: ((json['fields'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => DocSchemaFieldSpec.fromJson(e as Map<String, dynamic>))
          .toList(growable: false),
    );
  }
}

class DocCategoryRule {
  const DocCategoryRule({
    required this.type,
    this.description = '',
  });

  final String type;
  final String description;

  Map<String, dynamic> toJson() => <String, dynamic>{
        'type': type,
        'description': description,
      };

  factory DocCategoryRule.fromJson(Map<String, dynamic> json) {
    return DocCategoryRule(
      type: (json['type'] as String?) ?? '',
      description: (json['description'] as String?) ?? '',
    );
  }
}

class DocExtractedFieldDetail {
  const DocExtractedFieldDetail({
    required this.name,
    this.type = 'string',
    this.required = false,
    this.value,
    required this.found,
    required this.confidence,
    this.page,
    this.bbox,
    this.sourceSnippet = '',
  });

  final String name;
  final String type;
  final bool required;
  final String? value;
  final bool found;
  final double confidence;
  final int? page;
  final List<double>? bbox;
  final String sourceSnippet;

  factory DocExtractedFieldDetail.fromJson(Map<String, dynamic> json) {
    final rawBox = json['bbox'] as List<dynamic>?;
    return DocExtractedFieldDetail(
      name: (json['name'] as String?) ?? '',
      type: (json['type'] as String?) ?? 'string',
      required: json['required'] == true,
      value: json['value']?.toString(),
      found: json['found'] == true,
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0.0,
      page: (json['page'] as num?)?.toInt(),
      bbox: rawBox != null && rawBox.length == 4
          ? rawBox.map((e) => (e as num).toDouble()).toList(growable: false)
          : null,
      sourceSnippet: (json['source_snippet'] as String?) ?? '',
    );
  }

  DocExtractedFieldDetail copyWith({String? value, bool? found}) {
    return DocExtractedFieldDetail(
      name: name,
      type: type,
      required: required,
      value: value,
      found: found ?? (value != null && value.isNotEmpty),
      confidence: confidence,
      page: page,
      bbox: bbox,
      sourceSnippet: sourceSnippet,
    );
  }
}

class DocumentExtractResult {
  const DocumentExtractResult({
    required this.filename,
    required this.docCategory,
    required this.templateId,
    required this.pageCount,
    required this.extracted,
    required this.fieldDetails,
    required this.markdown,
    this.boundingBoxes = const <DocumentBoundingBox>[],
    this.pagePreviews = const <DocumentPagePreview>[],
    this.validationReport,
    this.redactedCount = 0,
    this.processingMs = 0.0,
    this.isOfflineFallback = false,
  });

  final String filename;
  final String docCategory;
  final String templateId;
  final int pageCount;
  final Map<String, String?> extracted;
  final List<DocExtractedFieldDetail> fieldDetails;
  final String markdown;
  final List<DocumentBoundingBox> boundingBoxes;
  final List<DocumentPagePreview> pagePreviews;
  final DocumentValidationSummary? validationReport;
  final int redactedCount;
  final double processingMs;
  final bool isOfflineFallback;

  factory DocumentExtractResult.fromJson(Map<String, dynamic> json) {
    final rawExt = (json['extracted'] as Map<String, dynamic>?) ?? const <String, dynamic>{};
    final rawVal = json['validation_report'] as Map<String, dynamic>?;
    return DocumentExtractResult(
      filename: (json['filename'] as String?) ?? 'document',
      docCategory: (json['doc_category'] as String?) ?? 'DIGITAL_DOC',
      templateId: (json['template_id'] as String?) ?? 'custom',
      pageCount: (json['page_count'] as num?)?.toInt() ?? 1,
      extracted: rawExt.map((k, v) => MapEntry(k, v?.toString())),
      fieldDetails: ((json['field_details'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => DocExtractedFieldDetail.fromJson(e as Map<String, dynamic>))
          .toList(growable: false),
      markdown: (json['markdown'] as String?) ?? '',
      boundingBoxes: ((json['bounding_boxes'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => DocumentBoundingBox.fromJson(e as Map<String, dynamic>))
          .toList(growable: false),
      pagePreviews: ((json['page_previews'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => DocumentPagePreview.fromJson(e as Map<String, dynamic>))
          .where((p) => p.imageBytes.isNotEmpty)
          .toList(growable: false),
      validationReport: (rawVal != null && rawVal.isNotEmpty)
          ? DocumentValidationSummary.fromJson(rawVal)
          : null,
      redactedCount: (json['redacted_count'] as num?)?.toInt() ?? 0,
      processingMs: (json['processing_ms'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

class DocumentClassifyScore {
  const DocumentClassifyScore({
    required this.type,
    required this.confidence,
    this.matchedSignals = const <String>[],
  });

  final String type;
  final double confidence;
  final List<String> matchedSignals;

  factory DocumentClassifyScore.fromJson(Map<String, dynamic> json) {
    return DocumentClassifyScore(
      type: (json['type'] as String?) ?? '',
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0.0,
      matchedSignals: ((json['matched_signals'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => e.toString())
          .toList(growable: false),
    );
  }
}

class DocumentClassifyResult {
  const DocumentClassifyResult({
    required this.filename,
    required this.predictedType,
    required this.confidence,
    required this.reasoning,
    required this.matchedSignals,
    required this.scores,
    this.pageCount = 1,
    this.redactedCount = 0,
    this.processingMs = 0.0,
    this.isOfflineFallback = false,
  });

  final String filename;
  final String predictedType;
  final double confidence;
  final String reasoning;
  final List<String> matchedSignals;
  final List<DocumentClassifyScore> scores;
  final int pageCount;
  final int redactedCount;
  final double processingMs;
  final bool isOfflineFallback;

  factory DocumentClassifyResult.fromJson(Map<String, dynamic> json) {
    return DocumentClassifyResult(
      filename: (json['filename'] as String?) ?? 'document',
      predictedType: (json['predicted_type'] as String?) ?? 'DIGITAL_DOC',
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0.0,
      reasoning: (json['reasoning'] as String?) ?? '',
      matchedSignals: ((json['matched_signals'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => e.toString())
          .toList(growable: false),
      scores: ((json['scores'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => DocumentClassifyScore.fromJson(e as Map<String, dynamic>))
          .toList(growable: false),
      pageCount: (json['page_count'] as num?)?.toInt() ?? 1,
      redactedCount: (json['redacted_count'] as num?)?.toInt() ?? 0,
      processingMs: (json['processing_ms'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

class DocumentSplitSegment {
  const DocumentSplitSegment({
    required this.segmentIndex,
    required this.documentType,
    required this.startPage,
    required this.endPage,
    required this.pageCount,
    required this.confidence,
    required this.reasoning,
    required this.previewText,
    required this.markdown,
  });

  final int segmentIndex;
  final String documentType;
  final int startPage;
  final int endPage;
  final int pageCount;
  final double confidence;
  final String reasoning;
  final String previewText;
  final String markdown;

  factory DocumentSplitSegment.fromJson(Map<String, dynamic> json) {
    return DocumentSplitSegment(
      segmentIndex: (json['segment_index'] as num?)?.toInt() ?? 1,
      documentType: (json['document_type'] as String?) ?? 'GENERAL_DOC',
      startPage: (json['start_page'] as num?)?.toInt() ?? 1,
      endPage: (json['end_page'] as num?)?.toInt() ?? 1,
      pageCount: (json['page_count'] as num?)?.toInt() ?? 1,
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0.0,
      reasoning: (json['reasoning'] as String?) ?? '',
      previewText: (json['preview_text'] as String?) ?? '',
      markdown: (json['markdown'] as String?) ?? '',
    );
  }
}

class DocumentSplitResult {
  const DocumentSplitResult({
    required this.filename,
    required this.totalPages,
    required this.segmentCount,
    required this.segments,
    this.redactedCount = 0,
    this.processingMs = 0.0,
    this.isOfflineFallback = false,
  });

  final String filename;
  final int totalPages;
  final int segmentCount;
  final List<DocumentSplitSegment> segments;
  final int redactedCount;
  final double processingMs;
  final bool isOfflineFallback;

  factory DocumentSplitResult.fromJson(Map<String, dynamic> json) {
    return DocumentSplitResult(
      filename: (json['filename'] as String?) ?? 'bundle.pdf',
      totalPages: (json['total_pages'] as num?)?.toInt() ?? 1,
      segmentCount: (json['segment_count'] as num?)?.toInt() ?? 1,
      segments: ((json['segments'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => DocumentSplitSegment.fromJson(e as Map<String, dynamic>))
          .toList(growable: false),
      redactedCount: (json['redacted_count'] as num?)?.toInt() ?? 0,
      processingMs: (json['processing_ms'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

class DocumentBatchTranslationItem {
  const DocumentBatchTranslationItem({
    required this.targetLang,
    required this.targetLanguageName,
    required this.targetNativeName,
    required this.floresCode,
    required this.translatedText,
    required this.translatedMarkdown,
    required this.translatedHtml,
    required this.translatedCsv,
    this.translatedFields = const <String, String>{},
  });

  final String targetLang;
  final String targetLanguageName;
  final String targetNativeName;
  final String floresCode;
  final String translatedText;
  final String translatedMarkdown;
  final String translatedHtml;
  final String translatedCsv;
  final Map<String, String> translatedFields;

  factory DocumentBatchTranslationItem.fromJson(Map<String, dynamic> json) {
    return DocumentBatchTranslationItem(
      targetLang: (json['target_lang'] as String?) ?? 'hi',
      targetLanguageName: (json['target_language_name'] as String?) ?? 'Hindi',
      targetNativeName: (json['target_native_name'] as String?) ?? '',
      floresCode: (json['flores_code'] as String?) ?? 'hin_Deva',
      translatedText: (json['translated_text'] as String?) ?? '',
      translatedMarkdown: (json['translated_markdown'] as String?) ?? '',
      translatedHtml: (json['translated_html'] as String?) ?? '',
      translatedCsv: (json['translated_csv'] as String?) ?? '',
      translatedFields:
          ((json['translated_fields'] as Map<String, dynamic>?) ?? const <String, dynamic>{})
              .map((k, v) => MapEntry(k, v.toString())),
    );
  }
}

class DocumentBatchTranslateResult {
  const DocumentBatchTranslateResult({
    required this.filename,
    required this.pageCount,
    required this.docCategory,
    required this.sourceMarkdown,
    required this.sourceFields,
    required this.targetLangs,
    required this.translations,
    this.redactedCount = 0,
    this.processingMs = 0.0,
    this.isOfflineFallback = false,
  });

  final String filename;
  final int pageCount;
  final String docCategory;
  final String sourceMarkdown;
  final Map<String, String> sourceFields;
  final List<String> targetLangs;
  final Map<String, DocumentBatchTranslationItem> translations;
  final int redactedCount;
  final double processingMs;
  final bool isOfflineFallback;

  factory DocumentBatchTranslateResult.fromJson(Map<String, dynamic> json) {
    final rawMap = (json['translations'] as Map<String, dynamic>?) ?? const <String, dynamic>{};
    return DocumentBatchTranslateResult(
      filename: (json['filename'] as String?) ?? 'document',
      pageCount: (json['page_count'] as num?)?.toInt() ?? 1,
      docCategory: (json['doc_category'] as String?) ?? 'DIGITAL_DOC',
      sourceMarkdown: (json['source_markdown'] as String?) ?? '',
      sourceFields:
          ((json['source_fields'] as Map<String, dynamic>?) ?? const <String, dynamic>{})
              .map((k, v) => MapEntry(k, v.toString())),
      targetLangs: ((json['target_langs'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => e.toString())
          .toList(growable: false),
      translations: rawMap.map(
        (k, v) => MapEntry(k, DocumentBatchTranslationItem.fromJson(v as Map<String, dynamic>)),
      ),
      redactedCount: (json['redacted_count'] as num?)?.toInt() ?? 0,
      processingMs: (json['processing_ms'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

const List<DocWorkflowTemplate> kBuiltInWorkflowTemplates = <DocWorkflowTemplate>[
  DocWorkflowTemplate(
    id: 'gst_invoice',
    name: 'GST Tax Invoice',
    category: 'Tax & Accounting',
    schemaMode: 'gst_invoice',
    description: 'Invoice No, GSTIN, HSN codes, CGST/SGST & grand total.',
    fields: <DocSchemaFieldSpec>[
      DocSchemaFieldSpec(name: 'invoice_number', description: 'Unique tax invoice or bill number', required: true),
      DocSchemaFieldSpec(name: 'invoice_date', description: 'Invoice issue date', type: 'date', required: true),
      DocSchemaFieldSpec(name: 'gstin_supplier', description: 'Supplier 15-char GSTIN ID', required: true),
      DocSchemaFieldSpec(name: 'gstin_buyer', description: 'Buyer GSTIN'),
      DocSchemaFieldSpec(name: 'total_amount', description: 'Grand total payable in INR', type: 'currency', required: true),
    ],
  ),
  DocWorkflowTemplate(
    id: 'aadhaar_kyc',
    name: 'Aadhaar eKYC Card',
    category: 'Identity & KYC',
    schemaMode: 'id_card',
    description: 'Cardholder name, DOB/YOB, masked Aadhaar UID & PIN code.',
    fields: <DocSchemaFieldSpec>[
      DocSchemaFieldSpec(name: 'full_name', description: 'Cardholder full name', required: true),
      DocSchemaFieldSpec(name: 'dob_or_yob', description: 'Date or year of birth', required: true),
      DocSchemaFieldSpec(name: 'aadhaar_number', description: 'Masked Aadhaar UID', required: true),
      DocSchemaFieldSpec(name: 'pin_code', description: '6-digit Indian PIN code'),
    ],
  ),
  DocWorkflowTemplate(
    id: 'pan_card',
    name: 'PAN Card',
    category: 'Identity & KYC',
    schemaMode: 'id_card',
    description: 'Taxpayer name, father name, DOB & masked PAN identifier.',
    fields: <DocSchemaFieldSpec>[
      DocSchemaFieldSpec(name: 'pan_number', description: '10-character PAN code', required: true),
      DocSchemaFieldSpec(name: 'full_name', description: 'Taxpayer full name', required: true),
      DocSchemaFieldSpec(name: 'dob', description: 'Date of birth', type: 'date', required: true),
    ],
  ),
  DocWorkflowTemplate(
    id: 'bank_statement',
    name: 'Bank Statement',
    category: 'Banking & Finance',
    schemaMode: 'banking_kyc',
    description: 'Account holder, IFSC, period, opening & closing balances.',
    fields: <DocSchemaFieldSpec>[
      DocSchemaFieldSpec(name: 'account_holder', description: 'Account holder name', required: true),
      DocSchemaFieldSpec(name: 'bank_name', description: 'Issuing bank name', required: true),
      DocSchemaFieldSpec(name: 'ifsc_code', description: '11-char IFSC branch code'),
      DocSchemaFieldSpec(name: 'closing_balance', description: 'Closing balance', type: 'currency', required: true),
    ],
  ),
  DocWorkflowTemplate(
    id: 'medical_rx',
    name: 'OPD Prescription',
    category: 'Healthcare',
    schemaMode: 'medical_prescription',
    description: 'Patient, doctor, diagnosis & follow-up instructions.',
    fields: <DocSchemaFieldSpec>[
      DocSchemaFieldSpec(name: 'patient_name', description: 'Patient name', required: true),
      DocSchemaFieldSpec(name: 'diagnosis', description: 'Clinical diagnosis or symptoms', required: true),
      DocSchemaFieldSpec(name: 'doctor_name', description: 'Prescribing physician'),
      DocSchemaFieldSpec(name: 'follow_up_date', description: 'Next consultation date'),
    ],
  ),
  DocWorkflowTemplate(
    id: 'lab_report',
    name: 'Pathology Lab Report',
    category: 'Healthcare',
    schemaMode: 'medical_prescription',
    description: 'Patient, lab name, hemoglobin, HbA1c & fasting glucose.',
    fields: <DocSchemaFieldSpec>[
      DocSchemaFieldSpec(name: 'patient_name', description: 'Patient name', required: true),
      DocSchemaFieldSpec(name: 'report_date', description: 'Sample date', type: 'date', required: true),
      DocSchemaFieldSpec(name: 'hemoglobin', description: 'Hemoglobin g/dL', type: 'number'),
      DocSchemaFieldSpec(name: 'hba1c', description: 'HbA1c %', type: 'number'),
    ],
  ),
  DocWorkflowTemplate(
    id: 'passport_dl',
    name: 'Passport / Driving Licence',
    category: 'Identity & KYC',
    schemaMode: 'id_card',
    description: 'Document number, holder, DOB & expiry date.',
    fields: <DocSchemaFieldSpec>[
      DocSchemaFieldSpec(name: 'document_number', description: 'Passport or DL number', required: true),
      DocSchemaFieldSpec(name: 'full_name', description: 'Holder full name', required: true),
      DocSchemaFieldSpec(name: 'expiry_date', description: 'Valid till date', type: 'date', required: true),
    ],
  ),
  DocWorkflowTemplate(
    id: 'rent_agreement',
    name: 'Rent / Leave & License',
    category: 'Legal & Property',
    schemaMode: 'auto',
    description: 'Landlord, tenant, monthly rent & security deposit.',
    fields: <DocSchemaFieldSpec>[
      DocSchemaFieldSpec(name: 'landlord_name', description: 'Landlord name', required: true),
      DocSchemaFieldSpec(name: 'tenant_name', description: 'Tenant name', required: true),
      DocSchemaFieldSpec(name: 'monthly_rent', description: 'Monthly rent in INR', type: 'currency', required: true),
      DocSchemaFieldSpec(name: 'security_deposit', description: 'Security deposit INR', type: 'currency'),
    ],
  ),
  DocWorkflowTemplate(
    id: 'purchase_order',
    name: 'Purchase Order (PO)',
    category: 'Procurement',
    schemaMode: 'gst_invoice',
    description: 'PO number, vendor legal name, terms & contract value.',
    fields: <DocSchemaFieldSpec>[
      DocSchemaFieldSpec(name: 'po_number', description: 'PO number', required: true),
      DocSchemaFieldSpec(name: 'vendor_name', description: 'Vendor legal name', required: true),
      DocSchemaFieldSpec(name: 'grand_total', description: 'PO total INR', type: 'currency', required: true),
    ],
  ),
  DocWorkflowTemplate(
    id: 'salary_slip',
    name: 'Payslip / Form-16',
    category: 'Payroll & HR',
    schemaMode: 'banking_kyc',
    description: 'Employee ID, pay month, basic pay & net credited pay.',
    fields: <DocSchemaFieldSpec>[
      DocSchemaFieldSpec(name: 'employee_name', description: 'Employee name', required: true),
      DocSchemaFieldSpec(name: 'pay_period', description: 'Salary month', required: true),
      DocSchemaFieldSpec(name: 'net_pay', description: 'Net credited salary INR', type: 'currency', required: true),
    ],
  ),
  DocWorkflowTemplate(
    id: 'govt_circular',
    name: 'Govt Circular / Tender',
    category: 'Public Sector',
    schemaMode: 'govt_circular',
    description: 'Circular ID, department, subject & submission deadline.',
    fields: <DocSchemaFieldSpec>[
      DocSchemaFieldSpec(name: 'notice_number', description: 'Circular notification ID', required: true),
      DocSchemaFieldSpec(name: 'department', description: 'Issuing department', required: true),
      DocSchemaFieldSpec(name: 'subject', description: 'Subject line', required: true),
      DocSchemaFieldSpec(name: 'deadline_date', description: 'Deadline date', type: 'date'),
    ],
  ),
  DocWorkflowTemplate(
    id: 'upi_receipt',
    name: 'UPI / POS Receipt',
    category: 'Banking & Finance',
    schemaMode: 'gst_invoice',
    description: 'Merchant, 12-digit UPI UTR ref ID, status & INR amount.',
    fields: <DocSchemaFieldSpec>[
      DocSchemaFieldSpec(name: 'merchant_name', description: 'Merchant store name', required: true),
      DocSchemaFieldSpec(name: 'upi_ref_id', description: 'UPI UTR reference ID', required: true),
      DocSchemaFieldSpec(name: 'amount_inr', description: 'Paid INR amount', type: 'currency', required: true),
    ],
  ),
];

class DocumentCategorySpec {
  const DocumentCategorySpec({
    required this.slug,
    required this.label,
    this.isBuiltin = true,
    this.usageCount = 0,
    this.isNewlyCreated = false,
    this.schemaFields = const <String>[],
  });

  final String slug;
  final String label;
  final bool isBuiltin;
  final int usageCount;
  final bool isNewlyCreated;
  final List<String> schemaFields;

  factory DocumentCategorySpec.fromJson(Map<String, dynamic> json) {
    final sfRaw = (json['schema_fields'] as List<dynamic>?) ?? const <dynamic>[];
    return DocumentCategorySpec(
      slug: (json['slug'] as String?) ?? '',
      label: (json['label'] as String?) ?? '',
      isBuiltin: json['is_builtin'] != false,
      usageCount: (json['usage_count'] as num?)?.toInt() ?? 0,
      isNewlyCreated: json['is_newly_created'] == true,
      schemaFields: sfRaw.map((e) => e.toString()).where((s) => s.isNotEmpty).toList(growable: false),
    );
  }
}

const List<DocumentCategorySpec> kDefaultDocumentCategories12 = <DocumentCategorySpec>[
  DocumentCategorySpec(slug: 'opd_prescription', label: 'OPD Prescription'),
  DocumentCategorySpec(slug: 'discharge_summary', label: 'Discharge Summary'),
  DocumentCategorySpec(slug: 'gst_tax_invoice', label: 'GST Tax Invoice'),
  DocumentCategorySpec(slug: 'lorry_receipt', label: 'Lorry Receipt (LR)'),
  DocumentCategorySpec(slug: 'aadhaar_pan_kyc', label: 'Aadhaar / PAN KYC'),
  DocumentCategorySpec(slug: 'bank_passbook', label: 'Bank Passbook'),
  DocumentCategorySpec(slug: 'railway_ticket_pnr', label: 'Railway Ticket / PNR'),
  DocumentCategorySpec(slug: 'court_circular', label: 'Court Circular'),
  DocumentCategorySpec(slug: 'lab_diagnostic_report', label: 'Lab Diagnostic Report'),
  DocumentCategorySpec(slug: 'insurance_claim_form', label: 'Insurance Claim Form'),
  DocumentCategorySpec(slug: 'utility_electricity_bill', label: 'Utility Electricity Bill'),
  DocumentCategorySpec(slug: 'rental_lease_deed', label: 'Rental / Lease Deed'),
];

class MissingFieldDetail {
  const MissingFieldDetail({
    required this.field,
    required this.label,
    required this.reason,
  });

  final String field;
  final String label;
  final String reason;

  factory MissingFieldDetail.fromJson(Map<String, dynamic> json) {
    final rawField = (json['field'] as String?) ?? 'field';
    return MissingFieldDetail(
      field: rawField,
      label: (json['label'] as String?) ?? rawField.replaceAll('_', ' '),
      reason: (json['reason'] as String?) ??
          'Unable to read reliably in this capture. Try Auto-Crop & Retry.',
    );
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
        'field': field,
        'label': label,
        'reason': reason,
      };
}

Uint8List? decodeBase64DataUrlBytes(String? raw) {
  final text = (raw ?? '').trim();
  if (text.isEmpty) return null;
  final comma = text.indexOf(',');
  final payload = (text.startsWith('data:') && comma != -1) ? text.substring(comma + 1) : text;
  if (payload.isEmpty) return null;
  try {
    final decoded = base64Decode(payload);
    return decoded.isEmpty ? null : decoded;
  } catch (_) {
    return null;
  }
}

String stripMarkdownSymbolsForCleanText(String text) {
  if (text.trim().isEmpty) return '';
  return text
      .replaceAll(RegExp(r'^\s*(?:#{1,6}\s*|[-*•]+\s+)', multiLine: true), '')
      .replaceAll(RegExp(r'^\s*[-*_]{3,}\s*$', multiLine: true), '')
      .replaceAll(RegExp(r'__|[*`~#]+'), '')
      .replaceAll(RegExp(r'\n{3,}'), '\n\n')
      .trim();
}

const List<DocCategoryRule> kDefaultClassifyCategories = <DocCategoryRule>[
  DocCategoryRule(
    type: 'GST_INVOICE',
    description: 'Tax invoice, GSTIN, HSN code, CGST, SGST, subtotal, grand total',
  ),
  DocCategoryRule(
    type: 'ID_KYC',
    description: 'Aadhaar UIDAI, PAN card, passport, driving licence, DOB, KYC',
  ),
  DocCategoryRule(
    type: 'MEDICAL_PRESCRIPTION',
    description: 'OPD prescription, clinic doctor, hospital diagnosis, tablets, HbA1c',
  ),
  DocCategoryRule(
    type: 'BANK_STATEMENT',
    description: 'Bank statement, IFSC, opening balance, closing balance, UPI UTR',
  ),
  DocCategoryRule(
    type: 'LEGAL_AGREEMENT',
    description: 'Rent agreement, leave and license, landlord, tenant, security deposit',
  ),
  DocCategoryRule(
    type: 'GOVT_CIRCULAR',
    description: 'Government circular, municipal tender, gazette notification, deadline',
  ),
];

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
    this.summaryForSpeech = '',
    this.cleanPlainText = '',
    this.extractedData = const <String, dynamic>{},
    this.missingFields = const <String>[],
    this.missingDetails = const <MissingFieldDetail>[],
    this.resolvedCategory = const <String, dynamic>{},
    this.croppedPreviewBytes,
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
  final String cleanPlainText;
  final Map<String, dynamic> extractedData;
  final List<String> missingFields;
  final List<MissingFieldDetail> missingDetails;
  final Map<String, dynamic> resolvedCategory;
  final Uint8List? croppedPreviewBytes;
  final ImageQualitySummary? imageQuality;
  final DocumentValidationSummary? validationReport;
  final Map<String, dynamic> sceneDetails;
  final List<PageIndexEntry> pageIndexSummary;
  final List<DocumentBoundingBox> boundingBoxes;
  final List<DocumentPagePreview> pagePreviews;
  final Uint8List? audioWavBytes;
  final int sampleRateHz;
  final bool isOfflineFallback;

  String effectiveCleanPlainText({required bool preferTranslated}) {
    if (preferTranslated) {
      final tx = translatedMarkdown.trim().isNotEmpty
          ? translatedMarkdown
          : translatedText;
      final strippedTx = stripMarkdownSymbolsForCleanText(tx);
      if (strippedTx.isNotEmpty) return strippedTx;
    }
    if (cleanPlainText.trim().isNotEmpty) {
      return stripMarkdownSymbolsForCleanText(cleanPlainText);
    }
    final fallback = markdown.trim().isNotEmpty ? markdown : rawText;
    return stripMarkdownSymbolsForCleanText(fallback);
  }

  factory DocumentAiResult.fromJson(Map<String, dynamic> json) {
    final audioB64 = json['audio_wav_b64'] as String?;
    final rawQuality = json['image_quality'] as Map<String, dynamic>?;
    final rawValidation = json['validation_report'] as Map<String, dynamic>?;
    final rawExt =
        (json['extracted_data'] as Map<String, dynamic>?) ?? const <String, dynamic>{};
    final rawMissingFields = (json['missing_fields'] as List<dynamic>?) ?? const <dynamic>[];
    final rawMissingDetails = (json['missing_details'] as List<dynamic>?) ?? const <dynamic>[];
    final rawResolvedCat =
        (json['resolved_category'] as Map<String, dynamic>?) ?? const <String, dynamic>{};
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
      ocrEngine: (json['ocr_engine'] as String?) ?? 'vaani-vision-pro',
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
      cleanPlainText: (json['clean_plain_text'] as String?) ?? '',
      extractedData: rawExt,
      missingFields: rawMissingFields
          .map((e) => e.toString())
          .where((s) => s.isNotEmpty)
          .toList(growable: false),
      missingDetails: rawMissingDetails
          .whereType<Map<String, dynamic>>()
          .map(MissingFieldDetail.fromJson)
          .toList(growable: false),
      resolvedCategory: rawResolvedCat,
      croppedPreviewBytes: decodeBase64DataUrlBytes(json['cropped_preview_b64'] as String?),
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
        if (cleanPlainText.isNotEmpty) 'clean_plain_text': cleanPlainText,
        if (extractedData.isNotEmpty) 'extracted_data': extractedData,
        if (missingFields.isNotEmpty) 'missing_fields': missingFields,
        if (missingDetails.isNotEmpty)
          'missing_details': missingDetails.map((d) => d.toJson()).toList(growable: false),
        if (resolvedCategory.isNotEmpty) 'resolved_category': resolvedCategory,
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
  SampleIndianDocument(
    id: 'bundle_multi_page',
    title: 'Multi-Doc Split Bundle',
    subtitle: 'Invoice + Aadhaar KYC + OPD Rx packet for Split & Extract',
    filename: 'patient_claim_bundle.txt',
    domain: SpeechDomain.general,
    rawText: '''# TAX INVOICE — Metro Diagnostics & Pharmacy
Invoice No: INV-2026-9910
Invoice Date: 12-11-2026
Supplier GSTIN: 09AAACM1234F1Z5
Total Payable: INR 2,450
---
# Aadhaar Card eKYC Copy
Full Name: Anita Verma
DOB: 14-08-1988
Aadhaar Number: 1234 5678 9012
PIN Code: 208001
---
# OPD Medical Prescription
Clinic Name: Kanpur Community PHC
Patient Name: Anita Verma
Doctor Name: Dr. S. Kulkarni
Diagnosis: Acute Seasonal Viral Fever
Follow Up: Review after 3 days''',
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

  static bool _isTunnelTransientStatus(int code) =>
      code == 502 || code == 503 || code == 530;

  Future<Uri?> _tryRefreshBase(Uri failedBase) async {
    if (!_ownsClient || !failedBase.host.contains('trycloudflare.com')) {
      return null;
    }
    final refreshed = await AppSettingsStore.refreshActiveBackendFromKv();
    final retryBase = refreshed == null
        ? null
        : S2SWebSocketClient.normalizeHttpBaseUri(refreshed);
    if (retryBase != null && retryBase.host != failedBase.host) {
      return retryBase;
    }
    return null;
  }

  Future<http.Response> _sendMultipartWithKvSelfHeal({
    required Uri initialBase,
    required http.MultipartRequest Function(Uri base) buildRequest,
    required Duration timeout,
  }) async {
    try {
      final streamed = await _httpClient.send(buildRequest(initialBase)).timeout(timeout);
      final resp = await http.Response.fromStream(streamed).timeout(timeout);
      if (_isTunnelTransientStatus(resp.statusCode)) {
        final retryBase = await _tryRefreshBase(initialBase);
        if (retryBase != null) {
          final streamedRetry = await _httpClient.send(buildRequest(retryBase)).timeout(timeout);
          return await http.Response.fromStream(streamedRetry).timeout(timeout);
        }
      }
      return resp;
    } catch (err) {
      final retryBase = await _tryRefreshBase(initialBase);
      if (retryBase != null) {
        final streamedRetry = await _httpClient.send(buildRequest(retryBase)).timeout(timeout);
        return http.Response.fromStream(streamedRetry).timeout(timeout);
      }
      throw StateError(AppSettingsStore.friendlyNetworkMessage(err));
    }
  }

  Future<http.Response> _postWithKvSelfHeal({
    required Uri initialBase,
    required String path,
    required Map<String, String> headers,
    required Object body,
    required Duration timeout,
  }) async {
    try {
      final resp = await _httpClient
          .post(initialBase.replace(path: path), headers: headers, body: body)
          .timeout(timeout);
      if (_isTunnelTransientStatus(resp.statusCode)) {
        final retryBase = await _tryRefreshBase(initialBase);
        if (retryBase != null) {
          return await _httpClient
              .post(retryBase.replace(path: path), headers: headers, body: body)
              .timeout(timeout);
        }
      }
      return resp;
    } catch (err) {
      final retryBase = await _tryRefreshBase(initialBase);
      if (retryBase != null) {
        return _httpClient
            .post(retryBase.replace(path: path), headers: headers, body: body)
            .timeout(timeout);
      }
      throw StateError(AppSettingsStore.friendlyNetworkMessage(err));
    }
  }

  Future<http.Response> _getWithKvSelfHeal({
    required Uri initialBase,
    required String path,
    required Map<String, String> headers,
    required Duration timeout,
  }) async {
    try {
      final resp = await _httpClient
          .get(initialBase.replace(path: path), headers: headers)
          .timeout(timeout);
      if (_isTunnelTransientStatus(resp.statusCode)) {
        final retryBase = await _tryRefreshBase(initialBase);
        if (retryBase != null) {
          return await _httpClient
              .get(retryBase.replace(path: path), headers: headers)
              .timeout(timeout);
        }
      }
      return resp;
    } catch (err) {
      final retryBase = await _tryRefreshBase(initialBase);
      if (retryBase != null) {
        return _httpClient
            .get(retryBase.replace(path: path), headers: headers)
            .timeout(timeout);
      }
      throw StateError(AppSettingsStore.friendlyNetworkMessage(err));
    }
  }

  Future<DocumentAiResult> processDocument({
    required String backendUrl,
    required Uint8List bytes,
    required String filename,
    required LanguageInfo targetLanguage,
    SpeechDomain domain = SpeechDomain.general,
    DocSchemaMode schemaMode = DocSchemaMode.auto,
    String pageRange = '',
    bool redactPii = false,
    bool translate = false,
    bool generateAudio = false,
    bool forceAutoCrop = true,
    bool forceOfflineLocal = false,
    String? apiKey,
    String? sampleId,
  }) async {
    final trimmedBackend = backendUrl.trim();
    final isTextUpload = _isUtf8TextFilename(filename);

    if (forceOfflineLocal || trimmedBackend.isEmpty) {
      if (!isTextUpload) {
        throw StateError(
          'Live AI Server is required for scanned PDF & image OCR ($filename). Paste text or tap a Sample Doc for offline mode.',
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

    final resp = await _sendMultipartWithKvSelfHeal(
      initialBase: baseUri,
      timeout: const Duration(seconds: 90),
      buildRequest: (base) {
        final request = http.MultipartRequest(
          'POST',
          base.replace(path: '/v1/documents/process'),
        );
        if (apiKey != null && apiKey.trim().isNotEmpty) {
          request.headers['X-API-Key'] = apiKey.trim();
        }
        request.fields['target_lang'] = targetLanguage.code;
        request.fields['domain'] = domain.apiValue;
        request.fields['schema_mode'] = schemaMode.apiValue;
        request.fields['output_format'] = 'all';
        if (pageRange.trim().isNotEmpty) {
          request.fields['page_range'] = pageRange.trim();
        }
        request.fields['redact_pii'] = redactPii ? 'true' : 'false';
        request.fields['translate'] = translate ? 'true' : 'false';
        request.fields['generate_audio'] = generateAudio ? 'true' : 'false';
        request.fields['force_auto_crop'] = forceAutoCrop ? 'true' : 'false';
        request.files.add(
          http.MultipartFile.fromBytes(
            'file',
            bytes,
            filename: filename.trim().isEmpty ? 'document.txt' : filename.trim(),
          ),
        );
        return request;
      },
    );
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
    final headers = <String, String>{
      'Content-Type': 'application/json',
    };
    if (apiKey != null && apiKey.trim().isNotEmpty) {
      headers['X-API-Key'] = apiKey.trim();
    }
    final cappedText = trimmed.length > 1400 ? trimmed.substring(0, 1400) : trimmed;
    final resp = await _postWithKvSelfHeal(
      initialBase: baseUri,
      path: '/v1/documents/speak',
      headers: headers,
      body: jsonEncode(<String, dynamic>{
        'text': cappedText,
        'target_lang': targetLangCode,
        'speaker': speaker,
      }),
      timeout: const Duration(seconds: 30),
    );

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
      final headers = <String, String>{'Content-Type': 'application/json'};
      if (apiKey != null && apiKey.trim().isNotEmpty) {
        headers['X-API-Key'] = apiKey.trim();
      }
      final resp = await _postWithKvSelfHeal(
        initialBase: baseUri,
        path: '/v1/documents/export',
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
        timeout: const Duration(seconds: 30),
      );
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
    throw StateError('Connect Live AI Server to generate binary .$fmt packages.');
  }

  Future<bool> probeHealth({
    required String backendUrl,
    bool forceOfflineLocal = false,
    String? apiKey,
  }) async {
    final baseUri =
        forceOfflineLocal ? null : S2SWebSocketClient.normalizeHttpBaseUri(backendUrl);
    if (baseUri == null) return false;
    try {
      final headers = <String, String>{};
      if (apiKey != null && apiKey.trim().isNotEmpty) {
        headers['X-API-Key'] = apiKey.trim();
      }
      final resp = await _getWithKvSelfHeal(
        initialBase: baseUri,
        path: '/health',
        headers: headers,
        timeout: const Duration(seconds: 5),
      );
      if (resp.statusCode != 200) return false;
      final decoded = jsonDecode(resp.body);
      if (decoded is Map<String, dynamic>) {
        final status = (decoded['status'] as String?)?.toLowerCase() ?? 'ok';
        return status == 'ok' || status == 'warm';
      }
      return true;
    } catch (_) {
      return false;
    }
  }

  Future<List<DocumentCategorySpec>> fetchDocumentCategories({
    required String backendUrl,
    bool forceOfflineLocal = false,
    String? apiKey,
  }) async {
    final baseUri =
        forceOfflineLocal ? null : S2SWebSocketClient.normalizeHttpBaseUri(backendUrl);
    if (baseUri == null) {
      return kDefaultDocumentCategories12;
    }
    try {
      final headers = <String, String>{};
      if (apiKey != null && apiKey.trim().isNotEmpty) {
        headers['X-API-Key'] = apiKey.trim();
      }
      final resp = await _getWithKvSelfHeal(
        initialBase: baseUri,
        path: '/v1/documents/categories',
        headers: headers,
        timeout: const Duration(seconds: 8),
      );
      if (resp.statusCode != 200) {
        return kDefaultDocumentCategories12;
      }
      final decoded = jsonDecode(resp.body) as Map<String, dynamic>;
      final list = ((decoded['categories'] as List<dynamic>?) ?? const <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .map(DocumentCategorySpec.fromJson)
          .where((c) => c.label.isNotEmpty)
          .toList(growable: false);
      return list.isNotEmpty ? list : kDefaultDocumentCategories12;
    } catch (_) {
      return kDefaultDocumentCategories12;
    }
  }

  Future<List<DocWorkflowTemplate>> fetchWorkflowTemplates({
    required String backendUrl,
    bool forceOfflineLocal = false,
    String? apiKey,
  }) async {
    final baseUri =
        forceOfflineLocal ? null : S2SWebSocketClient.normalizeHttpBaseUri(backendUrl);
    if (baseUri == null) {
      return kBuiltInWorkflowTemplates;
    }
    try {
      final headers = <String, String>{};
      if (apiKey != null && apiKey.trim().isNotEmpty) {
        headers['X-API-Key'] = apiKey.trim();
      }
      final resp = await _getWithKvSelfHeal(
        initialBase: baseUri,
        path: '/v1/documents/templates',
        headers: headers,
        timeout: const Duration(seconds: 10),
      );
      if (resp.statusCode != 200) {
        return kBuiltInWorkflowTemplates;
      }
      final decoded = jsonDecode(resp.body) as Map<String, dynamic>;
      final list = ((decoded['templates'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => DocWorkflowTemplate.fromJson(e as Map<String, dynamic>))
          .where((t) => t.id.isNotEmpty)
          .toList(growable: false);
      return list.isNotEmpty ? list : kBuiltInWorkflowTemplates;
    } catch (_) {
      return kBuiltInWorkflowTemplates;
    }
  }

  Future<DocumentExtractResult> extractCustomSchema({
    required String backendUrl,
    required Uint8List bytes,
    required String filename,
    required List<DocSchemaFieldSpec> fieldsSchema,
    String templateId = '',
    required LanguageInfo targetLanguage,
    SpeechDomain domain = SpeechDomain.general,
    String pageRange = '',
    bool redactPii = true,
    bool forceOfflineLocal = false,
    String? apiKey,
  }) async {
    final baseUri =
        forceOfflineLocal ? null : S2SWebSocketClient.normalizeHttpBaseUri(backendUrl);
    if (baseUri != null) {
      final resp = await _sendMultipartWithKvSelfHeal(
        initialBase: baseUri,
        timeout: const Duration(seconds: 90),
        buildRequest: (base) {
          final request = http.MultipartRequest(
            'POST',
            base.replace(path: '/v1/documents/extract'),
          );
          if (apiKey != null && apiKey.trim().isNotEmpty) {
            request.headers['X-API-Key'] = apiKey.trim();
          }
          request.fields['fields_schema'] = jsonEncode(
            fieldsSchema.map((f) => f.toJson()).toList(growable: false),
          );
          if (templateId.trim().isNotEmpty) {
            request.fields['template_id'] = templateId.trim();
          }
          request.fields['target_lang'] = targetLanguage.code;
          request.fields['domain'] = domain.apiValue;
          if (pageRange.trim().isNotEmpty) {
            request.fields['page_range'] = pageRange.trim();
          }
          request.fields['redact_pii'] = redactPii ? 'true' : 'false';
          request.files.add(
            http.MultipartFile.fromBytes(
              'file',
              bytes,
              filename: filename.trim().isEmpty ? 'document.txt' : filename.trim(),
            ),
          );
          return request;
        },
      );
      if (resp.statusCode != 200) {
        throw StateError('Schema Extract failed (HTTP ${resp.statusCode})');
      }
      return DocumentExtractResult.fromJson(jsonDecode(resp.body) as Map<String, dynamic>);
    }

    final rawText = utf8.decode(bytes, allowMalformed: true);
    final local = processLocalTextFallback(
      rawText: rawText,
      filename: filename,
      targetLanguage: targetLanguage,
      domain: domain,
      redactPii: redactPii,
      translate: false,
    );
    final kvNorm = <String, String>{
      for (final e in local.fields.entries) _normFieldKey(e.key): e.value,
    };
    final details = <DocExtractedFieldDetail>[];
    final outMap = <String, String?>{};
    for (final spec in fieldsSchema) {
      final nk = _normFieldKey(spec.name);
      String? val;
      if (kvNorm.containsKey(nk)) {
        val = kvNorm[nk];
      } else {
        for (final entry in kvNorm.entries) {
          if (entry.key.contains(nk) || nk.contains(entry.key)) {
            val = entry.value;
            break;
          }
        }
      }
      if (val != null && val.trim().isEmpty) val = null;
      outMap[spec.name] = val;
      details.add(
        DocExtractedFieldDetail(
          name: spec.name,
          type: spec.type,
          required: spec.required,
          value: val,
          found: val != null,
          confidence: val != null ? 0.92 : 0.0,
          page: val != null ? 1 : null,
        ),
      );
    }
    return DocumentExtractResult(
      filename: local.filename,
      docCategory: local.docCategory,
      templateId: templateId.isEmpty ? 'custom' : templateId,
      pageCount: 1,
      extracted: outMap,
      fieldDetails: details,
      markdown: local.markdown,
      boundingBoxes: local.boundingBoxes,
      pagePreviews: local.pagePreviews,
      validationReport: local.validationReport,
      redactedCount: local.redactedCount,
      processingMs: local.processingMs,
      isOfflineFallback: true,
    );
  }

  Future<DocumentClassifyResult> classifyDocument({
    required String backendUrl,
    required Uint8List bytes,
    required String filename,
    required List<DocCategoryRule> categories,
    String pageRange = '',
    bool redactPii = true,
    bool forceOfflineLocal = false,
    String? apiKey,
  }) async {
    final activeCats = categories.isNotEmpty ? categories : kDefaultClassifyCategories;
    final baseUri =
        forceOfflineLocal ? null : S2SWebSocketClient.normalizeHttpBaseUri(backendUrl);
    if (baseUri != null) {
      final resp = await _sendMultipartWithKvSelfHeal(
        initialBase: baseUri,
        timeout: const Duration(seconds: 60),
        buildRequest: (base) {
          final request = http.MultipartRequest(
            'POST',
            base.replace(path: '/v1/documents/classify'),
          );
          if (apiKey != null && apiKey.trim().isNotEmpty) {
            request.headers['X-API-Key'] = apiKey.trim();
          }
          request.fields['categories'] = jsonEncode(
            activeCats.map((c) => c.toJson()).toList(growable: false),
          );
          if (pageRange.trim().isNotEmpty) {
            request.fields['page_range'] = pageRange.trim();
          }
          request.fields['redact_pii'] = redactPii ? 'true' : 'false';
          request.files.add(
            http.MultipartFile.fromBytes(
              'file',
              bytes,
              filename: filename.trim().isEmpty ? 'document.txt' : filename.trim(),
            ),
          );
          return request;
        },
      );
      if (resp.statusCode != 200) {
        throw StateError('Classify failed (HTTP ${resp.statusCode})');
      }
      return DocumentClassifyResult.fromJson(jsonDecode(resp.body) as Map<String, dynamic>);
    }

    final raw = utf8.decode(bytes, allowMalformed: true);
    final scrubbed = redactPii ? redactIndianPii(raw) : (cleanText: raw, count: 0);
    return _classifyTextLocally(
      text: scrubbed.cleanText,
      filename: filename,
      categories: activeCats,
      redactedCount: scrubbed.count,
    );
  }

  Future<DocumentSplitResult> splitDocument({
    required String backendUrl,
    required Uint8List bytes,
    required String filename,
    List<DocCategoryRule>? categories,
    bool redactPii = true,
    bool forceOfflineLocal = false,
    String? apiKey,
  }) async {
    final activeCats =
        (categories != null && categories.isNotEmpty) ? categories : kDefaultClassifyCategories;
    final baseUri =
        forceOfflineLocal ? null : S2SWebSocketClient.normalizeHttpBaseUri(backendUrl);
    if (baseUri != null) {
      final resp = await _sendMultipartWithKvSelfHeal(
        initialBase: baseUri,
        timeout: const Duration(seconds: 90),
        buildRequest: (base) {
          final request = http.MultipartRequest(
            'POST',
            base.replace(path: '/v1/documents/split'),
          );
          if (apiKey != null && apiKey.trim().isNotEmpty) {
            request.headers['X-API-Key'] = apiKey.trim();
          }
          request.fields['categories'] = jsonEncode(
            activeCats.map((c) => c.toJson()).toList(growable: false),
          );
          request.fields['redact_pii'] = redactPii ? 'true' : 'false';
          request.files.add(
            http.MultipartFile.fromBytes(
              'file',
              bytes,
              filename: filename.trim().isEmpty ? 'bundle.pdf' : filename.trim(),
            ),
          );
          return request;
        },
      );
      if (resp.statusCode != 200) {
        throw StateError('Split failed (HTTP ${resp.statusCode})');
      }
      return DocumentSplitResult.fromJson(jsonDecode(resp.body) as Map<String, dynamic>);
    }

    final raw = utf8.decode(bytes, allowMalformed: true);
    final chunks = raw
        .split(RegExp(r'\n\s*---+\s*\n'))
        .map((s) => s.trim())
        .where((s) => s.isNotEmpty)
        .toList(growable: false);
    final parts = chunks.isNotEmpty ? chunks : <String>[raw.trim()];
    final segments = <DocumentSplitSegment>[];
    var totalRedacted = 0;
    for (var i = 0; i < parts.length; i++) {
      final scrubbed = redactPii ? redactIndianPii(parts[i]) : (cleanText: parts[i], count: 0);
      totalRedacted += scrubbed.count;
      final cls = _classifyTextLocally(
        text: scrubbed.cleanText,
        filename: filename,
        categories: activeCats,
        redactedCount: scrubbed.count,
      );
      segments.add(
        DocumentSplitSegment(
          segmentIndex: i + 1,
          documentType: cls.predictedType,
          startPage: i + 1,
          endPage: i + 1,
          pageCount: 1,
          confidence: cls.confidence,
          reasoning: cls.reasoning,
          previewText: scrubbed.cleanText.length > 220
              ? scrubbed.cleanText.substring(0, 220)
              : scrubbed.cleanText,
          markdown: scrubbed.cleanText,
        ),
      );
    }
    return DocumentSplitResult(
      filename: filename,
      totalPages: parts.length,
      segmentCount: segments.length,
      segments: segments,
      redactedCount: totalRedacted,
      isOfflineFallback: true,
    );
  }

  Future<DocumentBatchTranslateResult> translateBatch({
    required String backendUrl,
    Uint8List? bytes,
    String filename = 'document.txt',
    String extractedMarkdown = '',
    required List<LanguageInfo> targetLanguages,
    SpeechDomain domain = SpeechDomain.general,
    String pageRange = '',
    bool redactPii = true,
    bool forceOfflineLocal = false,
    String? apiKey,
  }) async {
    final limitedTargets = targetLanguages.take(5).toList(growable: false);
    final baseUri =
        forceOfflineLocal ? null : S2SWebSocketClient.normalizeHttpBaseUri(backendUrl);
    if (baseUri != null) {
      final resp = await _sendMultipartWithKvSelfHeal(
        initialBase: baseUri,
        timeout: const Duration(seconds: 90),
        buildRequest: (base) {
          final request = http.MultipartRequest(
            'POST',
            base.replace(path: '/v1/documents/translate-batch'),
          );
          if (apiKey != null && apiKey.trim().isNotEmpty) {
            request.headers['X-API-Key'] = apiKey.trim();
          }
          request.fields['target_langs'] = jsonEncode(
            limitedTargets.map((l) => l.code).toList(growable: false),
          );
          request.fields['domain'] = domain.apiValue;
          if (pageRange.trim().isNotEmpty) {
            request.fields['page_range'] = pageRange.trim();
          }
          if (extractedMarkdown.trim().isNotEmpty) {
            request.fields['extracted_markdown'] = extractedMarkdown.trim();
          }
          request.fields['redact_pii'] = redactPii ? 'true' : 'false';
          if (bytes != null && bytes.isNotEmpty) {
            request.files.add(
              http.MultipartFile.fromBytes(
                'file',
                bytes,
                filename: filename.trim().isEmpty ? 'document.txt' : filename.trim(),
              ),
            );
          }
          return request;
        },
      );
      if (resp.statusCode != 200) {
        throw StateError('Batch Translate failed (HTTP ${resp.statusCode})');
      }
      return DocumentBatchTranslateResult.fromJson(
        jsonDecode(resp.body) as Map<String, dynamic>,
      );
    }

    final srcText = extractedMarkdown.trim().isNotEmpty
        ? extractedMarkdown.trim()
        : utf8.decode(bytes ?? Uint8List(0), allowMalformed: true);
    final outMap = <String, DocumentBatchTranslationItem>{};
    var baseCategory = 'DIGITAL_DOC';
    var baseMd = srcText;
    var baseFields = <String, String>{};
    var redacted = 0;
    for (final lang in limitedTargets) {
      final local = processLocalTextFallback(
        rawText: srcText,
        filename: filename,
        targetLanguage: lang,
        domain: domain,
        redactPii: redactPii,
        translate: true,
      );
      baseCategory = local.docCategory;
      baseMd = local.markdown;
      baseFields = local.fields;
      redacted = local.redactedCount;
      outMap[lang.code] = DocumentBatchTranslationItem(
        targetLang: lang.code,
        targetLanguageName: lang.name,
        targetNativeName: lang.nativeName,
        floresCode: lang.floresCode,
        translatedText: local.translatedText,
        translatedMarkdown: local.translatedMarkdown,
        translatedHtml: local.translatedHtml,
        translatedCsv: local.translatedCsv,
        translatedFields: local.translatedFields,
      );
    }
    return DocumentBatchTranslateResult(
      filename: filename,
      pageCount: 1,
      docCategory: baseCategory,
      sourceMarkdown: baseMd,
      sourceFields: baseFields,
      targetLangs: limitedTargets.map((l) => l.code).toList(growable: false),
      translations: outMap,
      redactedCount: redacted,
      isOfflineFallback: true,
    );
  }

  static String _normFieldKey(String raw) =>
      raw.trim().toLowerCase().replaceAll(RegExp(r'[^a-z0-9]+'), '_').replaceAll(RegExp(r'^_+|_+$'), '');

  static DocumentClassifyResult _classifyTextLocally({
    required String text,
    required String filename,
    required List<DocCategoryRule> categories,
    required int redactedCount,
  }) {
    final tokens = RegExp(r'[a-z0-9]{2,}')
        .allMatches(text.toLowerCase())
        .map((m) => m.group(0)!)
        .toSet();
    final scored = <({String type, double score, List<String> hits})>[];
    for (final cat in categories) {
      final kw = RegExp(r'[a-z0-9]{2,}')
          .allMatches('${cat.type} ${cat.description}'.toLowerCase())
          .map((m) => m.group(0)!)
          .toSet();
      final hits = kw.intersection(tokens).take(6).toList(growable: false);
      scored.add((type: cat.type, score: hits.length.toDouble() + 0.1, hits: hits));
    }
    scored.sort((a, b) => b.score.compareTo(a.score));
    final total = scored.fold<double>(0.0, (acc, e) => acc + e.score);
    final top = scored.first;
    final conf = total > 0 ? (top.score / total).clamp(0.15, 0.99) : 0.5;
    return DocumentClassifyResult(
      filename: filename,
      predictedType: top.type,
      confidence: double.parse(conf.toStringAsFixed(2)),
      reasoning:
          'Classified as ${top.type} (${(conf * 100).round()}%) via matched signals: ${top.hits.isEmpty ? 'layout' : top.hits.join(', ')}.',
      matchedSignals: top.hits,
      scores: scored
          .map(
            (e) => DocumentClassifyScore(
              type: e.type,
              confidence: double.parse((e.score / (total > 0 ? total : 1.0)).toStringAsFixed(2)),
              matchedSignals: e.hits,
            ),
          )
          .toList(growable: false),
      redactedCount: redactedCount,
      isOfflineFallback: true,
    );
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
      final headers = <String, String>{'Content-Type': 'application/json'};
      if (apiKey != null && apiKey.trim().isNotEmpty) {
        headers['X-API-Key'] = apiKey.trim();
      }
      final resp = await _postWithKvSelfHeal(
        initialBase: baseUri,
        path: '/v1/documents/qa',
        headers: headers,
        body: jsonEncode(<String, dynamic>{
          'extracted_markdown':
              result.markdown.isNotEmpty ? result.markdown : result.rawText,
          'translated_markdown': result.translatedMarkdown,
          'question': trimmedQ,
          'target_lang': targetLanguage.code,
          'speak_answer': speakAnswer,
        }),
        timeout: const Duration(seconds: 45),
      );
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
            '[${targetLanguage.nativeName} · Offline Summary Preview — connect Live AI Server for full Vaani-Bridge™ 22×22 translation]\n\n$markdown';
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
      cleanPlainText: stripMarkdownSymbolsForCleanText(markdown),
      extractedData: fields,
      resolvedCategory: <String, dynamic>{
        'slug': category.toLowerCase(),
        'label': category == 'MEDICAL_PRESCRIPTION'
            ? 'OPD Prescription'
            : (category == 'GST_INVOICE' ? 'GST Tax Invoice' : 'Court Circular'),
        'is_builtin': true,
      },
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
