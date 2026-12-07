import { DocBBoxField } from '../components/doc/DocResultAndExportPanel';

export type DocPillar = 'parse' | 'extract' | 'classify' | 'split' | 'translate';

export interface DocSampleTemplate {
  name: string;
  templateId: string;
  domain: string;
  title: string;
  raw: string;
  unredactedRaw: string;
  translatedHi: string;
  translatedTa: string;
  fields: DocBBoxField[];
  classification: {
    predictedType: string;
    confidence: number;
    reasoning: string;
    signals: string[];
  };
  qaHint: string;
}

export const TEMPLATES_12 = [
  'OPD Prescription',
  'Discharge Summary',
  'GST Tax Invoice',
  'Lorry Receipt (LR)',
  'Aadhaar / PAN KYC',
  'Bank Passbook',
  'Railway Ticket / PNR',
  'Court Circular',
  'Lab Diagnostic Report',
  'Insurance Claim Form',
  'Utility Electricity Bill',
  'Rental / Lease Deed',
] as const;

export const DOC_SAMPLES: Record<string, DocSampleTemplate> = {
  'OPD Prescription': {
    name: 'OPD Prescription',
    templateId: 'medical_rx',
    domain: 'medical',
    title: 'CITY CARE MULTI-SPECIALTY HOSPITAL · OPD PRESCRIPTION',
    raw: 'Patient: Rajesh Sharma | Phone: [REDACTED_PHONE] | ID: [REDACTED_ID]\nDiagnosis: Viral Fever & Mild Hypertension (BP: 138/86 mmHg)\nRx 1: Paracetamol 500mg — Twice daily after meals (5 days)\nFee: ₹500.00 | Counter #4 | Follow-up: 12 Dec 2026',
    unredactedRaw:
      'Patient: Rajesh Sharma | Phone: +91-9811044210 | ABHA ID: 44-9102-3318-8821\nDiagnosis: Viral Fever & Mild Hypertension (BP: 138/86 mmHg)\nRx 1: Paracetamol 500mg — Twice daily after meals (5 days)\nFee: ₹500.00 | Counter #4 | Follow-up: 12 Dec 2026',
    translatedHi:
      'सिटी केयर हॉस्पिटल · ओपीडी पर्ची\nरोगी: राजेश शर्मा | फ़ोन: [REDACTED_PHONE] | पहचान: [REDACTED_ID]\nनिदान: वायरल बुखार और हल्का उच्च रक्तचाप (BP: 138/86 mmHg)\nदवा: पैरासिटामोल 500mg — भोजन के बाद दिन में दो बार (5 दिन)\nशुल्क: ₹500.00 | काउंटर #4 | अगली जांच: 12 दिसम्बर 2026',
    translatedTa:
      'சிட்டி கேர் மருத்துவமனை · OPD மருந்துச் சீட்டு\nநோயாளி: ராஜேஷ் சர்மா | தொலைபேசி: [REDACTED_PHONE]\nநோய்: வைரஸ் காய்ச்சல் & லேசான உயர் இரத்த அழுத்தம் (BP: 138/86)\nமருந்து: பாராசிட்டமால் 500mg — உணவுக்குப் பின் தினம் இருமுறை (5 நாட்கள்)\nகட்டணம்: ₹500.00 | கவுண்டர் #4 | மறுபரிசோதனை: 12 டிசம்பர் 2026',
    fields: [
      { id: 'patient', label: 'Patient Name', value: 'Rajesh Sharma', confidence: 0.98, box: { top: '19%', left: '4%', width: '40%', height: '10%' } },
      { id: 'pii', label: 'DPDP Redacted PII', value: '[REDACTED_PHONE] · [REDACTED_ID]', confidence: 1.0, checksumBadge: 'Verhoeff Validated · Masked ✓', box: { top: '19%', left: '46%', width: '49%', height: '10%' } },
      { id: 'diagnosis', label: 'Clinical Diagnosis', value: 'Viral Fever & Mild Hypertension (BP: 138/86 mmHg)', confidence: 0.96, box: { top: '34%', left: '4%', width: '82%', height: '10%' } },
      { id: 'rx', label: 'Prescription & Dosage', value: 'Paracetamol 500mg — Twice daily after meals (5 days)', confidence: 0.97, box: { top: '49%', left: '4%', width: '84%', height: '10%' } },
      { id: 'gst', label: 'Tax / Counter Summary', value: 'Fee ₹500.00 · Counter #4 · Follow-up 12 Dec 2026', confidence: 0.95, checksumBadge: 'Fee Arithmetic Match ✓', box: { top: '65%', left: '4%', width: '78%', height: '10%' } },
    ],
    classification: { predictedType: 'medical_prescription', confidence: 0.98, reasoning: 'Matched Rx dosage, vitals (BP), patient header, and OPD follow-up markers.', signals: ['Rx', 'Paracetamol', 'BP', 'OPD'] },
    qaHint: 'Take Paracetamol 500mg twice daily after meals for 5 days; Counter #4 follow-up is 12 Dec 2026.',
  },
  'Discharge Summary': {
    name: 'Discharge Summary',
    templateId: 'medical_rx',
    domain: 'medical',
    title: 'KING GEORGE MEDICAL CENTRE · DISCHARGE SUMMARY',
    raw: 'Patient: Sunita Devi | IPD No: KGMU-2026-9914 | Ward: Medicine-B\nPrimary Diagnosis: Dengue Fever (Recovered, Platelets 1.65L/cumm)\nDischarge Meds: Oral Hydration Salts + Tab. Paracetamol 650mg SOS\nTotal Billed: ₹18,450.00 | Review: Dr. A. Verma after 7 days',
    unredactedRaw:
      'Patient: Sunita Devi | Phone: +91-9415022319 | IPD No: KGMU-2026-9914\nPrimary Diagnosis: Dengue Fever (Recovered, Platelets 1.65L/cumm)\nDischarge Meds: Oral Hydration Salts + Tab. Paracetamol 650mg SOS\nTotal Billed: ₹18,450.00 | Review: Dr. A. Verma after 7 days',
    translatedHi:
      'किंग जॉर्ज मेडिकल सेंटर · डिस्चार्ज सारांश\nरोगी: सुनीता देवी | आईपीडी: KGMU-2026-9914 | वार्ड: मेडिसिन-B\nनिदान: डेंगू बुखार (स्वस्थ, प्लेटलेट्स 1.65 लाख)\nदवाइयाँ: ओआरएस घोल और पैरासिटामोल 650mg आवश्यकतानुसार\nकुल बिल: ₹18,450.00 | डॉक्टर परामर्श: 7 दिन बाद',
    translatedTa:
      'கிங் ஜார்ஜ் மருத்துவ மையம் · டிஸ்சார்ஜ் சுருக்கம்\nநோயாளி: சுனிதா தேவி | IPD: KGMU-2026-9914\nநோய்: டெங்கு காய்ச்சல் (குணமடைந்தது, பிளேட்லெட் 1.65L)\nமருந்துகள்: ORS கரைசல் + பாராசிட்டமால் 650mg தேவைப்படும்போது\nமொத்த கட்டணம்: ₹18,450.00 | மறு ஆய்வு: 7 நாட்களுக்குப் பிறகு',
    fields: [
      { id: 'patient', label: 'Patient Name', value: 'Sunita Devi', confidence: 0.98, box: { top: '18%', left: '4%', width: '40%', height: '10%' } },
      { id: 'pii', label: 'IPD Registration ID', value: 'KGMU-2026-9914 · Ward Medicine-B', confidence: 0.99, checksumBadge: 'ABDM Format Valid ✓', box: { top: '18%', left: '46%', width: '48%', height: '10%' } },
      { id: 'diagnosis', label: 'Final Diagnosis', value: 'Dengue Fever (Recovered, Platelets 1.65L/cumm)', confidence: 0.97, box: { top: '34%', left: '4%', width: '82%', height: '10%' } },
      { id: 'rx', label: 'Discharge Medication', value: 'ORS + Tab. Paracetamol 650mg SOS', confidence: 0.96, box: { top: '49%', left: '4%', width: '84%', height: '10%' } },
      { id: 'gst', label: 'Summary Bill & Review', value: 'Total ₹18,450.00 · Dr. A. Verma after 7 days', confidence: 0.95, checksumBadge: 'Hospital Ledger Match ✓', box: { top: '65%', left: '4%', width: '78%', height: '10%' } },
    ],
    classification: { predictedType: 'medical_discharge', confidence: 0.97, reasoning: 'Detected IPD admission token, recovery biomarkers, and post-discharge schedule.', signals: ['IPD', 'Discharge', 'Platelets'] },
    qaHint: 'Platelets recovered to 1.65L/cumm; continue ORS and Paracetamol 650mg SOS with follow-up after 7 days.',
  },
  'GST Tax Invoice': {
    name: 'GST Tax Invoice',
    templateId: 'gst_invoice',
    domain: 'banking',
    title: 'BHARAT FREIGHT LOGISTICS · GST TAX INVOICE',
    raw: 'GSTIN: 09AABCU9603R1ZM | Invoice: INV-2026-88219 | Route: Kanpur → Chennai\nHSN Code: 996511 (Road Freight Transport Service)\nTaxable Value: ₹10,000.00 | CGST (9%): ₹900.00 | SGST (9%): ₹900.00\nGrand Total: ₹11,800.00 (Eleven Thousand Eight Hundred Rupees Only)',
    unredactedRaw:
      'Supplier: Bharat Freight Logistics Pvt Ltd | GSTIN: 09AABCU9603R1ZM | Contact: +91-9839011220\nInvoice: INV-2026-88219 | Kanpur → Chennai | HSN: 996511\nTaxable Value: ₹10,000.00 + CGST ₹900 + SGST ₹900 = ₹11,800.00',
    translatedHi:
      'भारत फ्रेट लॉजिस्टिक्स · GST कर चालान\nGSTIN: 09AABCU9603R1ZM (सत्यापित ✓) | चालान: INV-2026-88219\nHSN कोड: 996511 (सड़क माल परिवहन सेवा) | कानपुर → चेन्नई\nकर योग्य राशि: ₹10,000.00 + CGST ₹900 + SGST ₹900 = कुल ₹11,800.00',
    translatedTa:
      'பாரத் சரக்கு போக்குவரத்து · GST வரி பில்\nGSTIN: 09AABCU9603R1ZM (சரிபார்க்கப்பட்டது ✓) | பில்: INV-2026-88219\nHSN: 996511 (சரக்கு போக்குவரத்து) | கான்பூர் → சென்னை\nமொத்த தொகை: ₹11,800.00 (CGST ₹900 + SGST ₹900 உட்பட)',
    fields: [
      { id: 'patient', label: 'Supplier Entity', value: 'Bharat Freight Logistics Pvt Ltd', confidence: 0.99, box: { top: '19%', left: '4%', width: '40%', height: '10%' } },
      { id: 'pii', label: 'GSTIN Checksum', value: '09AABCU9603R1ZM', confidence: 1.0, checksumBadge: 'Mod-36 Checksum Valid ✓', box: { top: '19%', left: '46%', width: '49%', height: '10%' } },
      { id: 'diagnosis', label: 'HSN & Route', value: 'HSN 996511 · Road Freight (Kanpur → Chennai)', confidence: 0.96, box: { top: '34%', left: '4%', width: '82%', height: '10%' } },
      { id: 'rx', label: 'CGST + SGST Split', value: 'Base ₹10,000 + CGST ₹900 (9%) + SGST ₹900 (9%)', confidence: 0.98, box: { top: '49%', left: '4%', width: '84%', height: '10%' } },
      { id: 'gst', label: 'Invoice Grand Total', value: '₹11,800.00 · INV-2026-88219', confidence: 0.99, checksumBadge: 'Tax Arithmetic Match ✓', box: { top: '65%', left: '4%', width: '78%', height: '10%' } },
    ],
    classification: { predictedType: 'gst_invoice', confidence: 0.99, reasoning: '15-character GSTIN mod-36 verified with CGST/SGST tax breakdown.', signals: ['GSTIN', 'CGST', 'SGST', 'HSN'] },
    qaHint: 'GSTIN 09AABCU9603R1ZM passed Mod-36 checksum; taxable base is ₹10,000 and grand total is ₹11,800.',
  },
  'Lorry Receipt (LR)': {
    name: 'Lorry Receipt (LR)',
    templateId: 'purchase_order',
    domain: 'travel',
    title: 'EXPRESS HIGHWAY CARRIERS · LORRY RECEIPT (BILTY)',
    raw: 'LR Number: LR-88412 | Vehicle: UP-78-HT-4491 (20T Closed Container)\nConsignor: Kanpur Leather Exports | Consignee: Ambattur Footwear Hub, Chennai\nPackages: 42 Cartons (Weight: 1,840 kg) | Freight Status: To-Pay ₹24,600',
    unredactedRaw:
      'LR Number: LR-88412 | Driver Ph: +91-9918442100 | Vehicle: UP-78-HT-4491\nConsignor: Kanpur Leather Exports | Consignee: Ambattur Hub, Chennai\n42 Cartons · 1,840 kg · Freight To-Pay ₹24,600',
    translatedHi:
      'एक्सप्रेस हाईवे कैरियर्स · लॉरी रसीद (बिल्टी)\nएलआर संख्या: LR-88412 | वाहन: UP-78-HT-4491\nप्रेषक: कानपुर लेदर एक्सपोर्ट्स → प्राप्तकर्ता: अंबत्तूर फुटवियर हब, चेन्नई\nकुल पैकेज: 42 कार्टन (1,840 किग्रा) | भाड़ा बकाया (To-Pay): ₹24,600',
    translatedTa:
      'எக்ஸ்பிரஸ் ஹைவே கேரியர்ஸ் · லாரி ரசீது (LR)\nLR எண்: LR-88412 | வாகனம்: UP-78-HT-4491\nஅனுப்புநர்: கான்பூர் லெதர் எக்ஸ்போர்ட்ஸ் → பெறுநர்: அம்பத்தூர், சென்னை\n42 பெட்டிகள் (1,840 கிலோ) | சரக்கு கட்டணம் (To-Pay): ₹24,600',
    fields: [
      { id: 'patient', label: 'Consignor → Consignee', value: 'Kanpur Leather Exports → Ambattur, Chennai', confidence: 0.96, box: { top: '19%', left: '4%', width: '40%', height: '10%' } },
      { id: 'pii', label: 'LR & Vehicle Number', value: 'LR-88412 · UP-78-HT-4491', confidence: 0.98, checksumBadge: 'VAHAN Plate Pattern ✓', box: { top: '19%', left: '46%', width: '49%', height: '10%' } },
      { id: 'diagnosis', label: 'Cargo Manifest', value: '42 Cartons · 1,840 kg Net Weight', confidence: 0.97, box: { top: '34%', left: '4%', width: '82%', height: '10%' } },
      { id: 'rx', label: 'Container Class', value: '20T Closed Container · Insured', confidence: 0.94, box: { top: '49%', left: '4%', width: '84%', height: '10%' } },
      { id: 'gst', label: 'Freight Payable', value: 'To-Pay ₹24,600.00 at Chennai Hub', confidence: 0.97, checksumBadge: 'Waybill Matched ✓', box: { top: '65%', left: '4%', width: '78%', height: '10%' } },
    ],
    classification: { predictedType: 'lorry_receipt', confidence: 0.97, reasoning: 'Found LR/Bilty waybill ID, RTO vehicle plate, consignor/consignee, and carton weight.', signals: ['LR', 'Consignor', 'To-Pay'] },
    qaHint: 'Shipment LR-88412 carries 42 cartons (1,840 kg) on truck UP-78-HT-4491 with To-Pay freight ₹24,600.',
  },
  'Aadhaar / PAN KYC': {
    name: 'Aadhaar / PAN KYC',
    templateId: 'aadhaar_kyc',
    domain: 'general',
    title: 'UIDAI / INCOME TAX · E-KYC VERIFICATION PACK',
    raw: 'Applicant: Meenakshi Sundaram | DOB: 14/08/1991 | Address: [REDACTED_ADDRESS]\nAadhaar (Masked): [REDACTED_ID] (Verhoeff Checksum Validated ✓)\nPAN Card: ABCPS8421K (Individual · Status: Active & Linked)',
    unredactedRaw:
      'Applicant: Meenakshi Sundaram | DOB: 14/08/1991 | Addr: 12 Anna Nagar, Madurai\nAadhaar: 4912 8821 7742 | PAN: ABCPS8421K (Active & Linked)',
    translatedHi:
      'यूआईडीएआई / आयकर विभाग · ई-केवाईसी सत्यापन\nआवेदक: मीनाक्षी सुंदरम | जन्मतिथि: 14/08/1991\nआधार (मास्क्ड): [REDACTED_ID] (वेरहोफ चेकसम सत्यापित ✓)\nपैन नंबर: ABCPS8421K (सक्रिय एवं लिंक्ड)',
    translatedTa:
      'UIDAI / வருமான வரி · e-KYC சரிபார்ப்பு\nவிண்ணப்பதாரர்: மீனாட்சி சுந்தரம் | பிறந்த தேதி: 14/08/1991\nஆதார் (மறைக்கப்பட்டது): [REDACTED_ID] (Verhoeff சரிபார்க்கப்பட்டது ✓)\nபான் எண்: ABCPS8421K (செயலில் உள்ளது)',
    fields: [
      { id: 'patient', label: 'KYC Holder Name', value: 'Meenakshi Sundaram', confidence: 0.99, box: { top: '19%', left: '4%', width: '40%', height: '10%' } },
      { id: 'pii', label: 'DPDP Masked UIDAI/Addr', value: '[REDACTED_ID] · [REDACTED_ADDRESS]', confidence: 1.0, checksumBadge: 'Verhoeff Checksum ✓', box: { top: '19%', left: '46%', width: '49%', height: '10%' } },
      { id: 'diagnosis', label: 'PAN Identifier', value: 'ABCPS8421K (4th Char P = Individual)', confidence: 0.98, box: { top: '34%', left: '4%', width: '82%', height: '10%' } },
      { id: 'rx', label: 'Date of Birth', value: '14/08/1991 · Adult KYC Compliant', confidence: 0.97, box: { top: '49%', left: '4%', width: '84%', height: '10%' } },
      { id: 'gst', label: 'DPDP Compliance Status', value: 'PII Masked Zero-Storage ✓', confidence: 1.0, checksumBadge: 'DPDP Redacted ✓', box: { top: '65%', left: '4%', width: '78%', height: '10%' } },
    ],
    classification: { predictedType: 'kyc_identity', confidence: 0.99, reasoning: 'Detected PAN structure [A-Z]{5}[0-9]{4}[A-Z] and Aadhaar Verhoeff validation.', signals: ['Aadhaar', 'PAN', 'Verhoeff'] },
    qaHint: 'Applicant Meenakshi Sundaram has an active linked PAN ABCPS8421K with DPDP-masked Aadhaar.',
  },
  'Bank Passbook': {
    name: 'Bank Passbook',
    templateId: 'bank_statement',
    domain: 'banking',
    title: 'STATE BANK KIOSK · RURAL PASSBOOK STATEMENT',
    raw: 'Account Holder: Harish Chandra Yadav | IFSC: SBIN0004192 (Kanpur Rural)\n01 Dec 2026 | UPI/PM-KISAN Direct Credit | +₹2,000.00 | Bal: ₹14,820.50\n03 Dec 2026 | Fertilizers Co-op PACS Debit | -₹1,250.00 | Bal: ₹13,570.50',
    unredactedRaw:
      'Holder: Harish Chandra Yadav | Acct: 38910022914 | IFSC: SBIN0004192\n01 Dec Credit +₹2,000 -> ₹14,820.50 | 03 Dec Debit -₹1,250 -> ₹13,570.50',
    translatedHi:
      'स्टेट बैंक कियोस्क · ग्रामीण पासबुक विवरण\nखाताधारक: हरीश चंद्र यादव | IFSC: SBIN0004192 (कानपुर ग्रामीण)\n01 दिसम्बर: पीएम-किसान जमा +₹2,000.00 (शेष: ₹14,820.50)\n03 दिसम्बर: खाद समिति निकासी -₹1,250.00 (शेष: ₹13,570.50)',
    translatedTa:
      'ஸ்டேட் பாங்க் · கிராமப்புற பாஸ்புக் அறிக்கை\nகணக்குதாரர்: ஹரிஷ் சந்திர யாதவ் | IFSC: SBIN0004192\n01 டிசம்பர்: PM-KISAN வரவு +₹2,000.00 (இருப்பு: ₹14,820.50)\n03 டிசம்பர்: உர கூட்டுறவு பற்று -₹1,250.00 (இருப்பு: ₹13,570.50)',
    fields: [
      { id: 'patient', label: 'Account Holder', value: 'Harish Chandra Yadav', confidence: 0.98, box: { top: '19%', left: '4%', width: '40%', height: '10%' } },
      { id: 'pii', label: 'IFSC & Branch', value: 'SBIN0004192 · Kanpur Rural', confidence: 0.99, checksumBadge: 'IFSC RBI Pattern ✓', box: { top: '19%', left: '46%', width: '49%', height: '10%' } },
      { id: 'diagnosis', label: 'Latest Credit Entry', value: '+₹2,000.00 · UPI / PM-KISAN Credit', confidence: 0.97, box: { top: '34%', left: '4%', width: '82%', height: '10%' } },
      { id: 'rx', label: 'Latest Debit Entry', value: '-₹1,250.00 · Fertilizers Co-op PACS', confidence: 0.97, box: { top: '49%', left: '4%', width: '84%', height: '10%' } },
      { id: 'gst', label: 'Closing Balance', value: '₹13,570.50 (Ledger Reconciled)', confidence: 0.99, checksumBadge: 'Running Balance Match ✓', box: { top: '65%', left: '4%', width: '78%', height: '10%' } },
    ],
    classification: { predictedType: 'bank_statement', confidence: 0.98, reasoning: 'IFSC code, debit/credit ledger rows, and running balance matched.', signals: ['IFSC', 'Debit', 'Credit', 'Bal'] },
    qaHint: 'Closing passbook balance is ₹13,570.50 after a ₹2,000 PM-KISAN credit and ₹1,250 co-op debit.',
  },
  'Railway Ticket / PNR': {
    name: 'Railway Ticket / PNR',
    templateId: 'upi_receipt',
    domain: 'travel',
    title: 'INDIAN RAILWAYS / IRCTC · ELECTRONIC RESERVATION SLIP',
    raw: 'PNR: 2841905521 | Train: 12004 LUCKNOW SHATABDI | Date: 14 Dec 2026\nBoarding: Kanpur Central (CNB) 06:15 → Destination: New Delhi (NDLS) 11:25\nPassenger: A. Srivastava | Coach: C4 Seat 32 (Window) | Total Fare: ₹1,185.00',
    unredactedRaw:
      'PNR: 2841905521 | Train: 12004 SHATABDI | Ph: +91-9810011223\nCNB 06:15 -> NDLS 11:25 | Coach C4 Seat 32 (W) | Fare ₹1,185.00',
    translatedHi:
      'भारतीय रेल / IRCTC · आरक्षित ई-टिकट\nपीएनआर: 2841905521 | ट्रेन: 12004 लखनऊ शताब्दी (14 दिसम्बर 2026)\nकानपुर सेंट्रल (06:15) → नई दिल्ली (11:25) | कोच C4, सीट 32 (खिड़की)\nकुल किराया: ₹1,185.00',
    translatedTa:
      'இந்திய ரயில்வே / IRCTC · மின்னணு டிக்கெட்\nPNR: 2841905521 | ரயில்: 12004 சதாப்தி (14 டிசம்பர் 2026)\nகான்பூர் (06:15) → புது தில்லி (11:25) | பெட்டி C4 இருக்கை 32\nமொத்த கட்டணம்: ₹1,185.00',
    fields: [
      { id: 'patient', label: 'Passenger & Train', value: 'A. Srivastava · 12004 Shatabdi Express', confidence: 0.98, box: { top: '19%', left: '4%', width: '40%', height: '10%' } },
      { id: 'pii', label: '10-Digit PNR', value: 'PNR 2841905521 · Confirmed (CNF)', confidence: 0.99, checksumBadge: '10-Digit PNR Valid ✓', box: { top: '19%', left: '46%', width: '49%', height: '10%' } },
      { id: 'diagnosis', label: 'Station Sector', value: 'Kanpur Central (CNB) 06:15 → New Delhi (NDLS) 11:25', confidence: 0.98, box: { top: '34%', left: '4%', width: '82%', height: '10%' } },
      { id: 'rx', label: 'Berth Assignment', value: 'Coach C4 · Seat 32 (Window)', confidence: 0.97, box: { top: '49%', left: '4%', width: '84%', height: '10%' } },
      { id: 'gst', label: 'Ticket Fare', value: '₹1,185.00 (IRCTC Fee Included)', confidence: 0.98, checksumBadge: 'Fare Verified ✓', box: { top: '65%', left: '4%', width: '78%', height: '10%' } },
    ],
    classification: { predictedType: 'railway_ticket', confidence: 0.99, reasoning: 'Detected 10-digit IRCTC PNR, 5-digit train number, station codes (CNB/NDLS), and berth.', signals: ['PNR', 'IRCTC', 'Coach'] },
    qaHint: 'Coach C4 Seat 32 (Window) on 12004 Shatabdi departing Kanpur Central at 06:15; total fare ₹1,185.',
  },
  'Court Circular': {
    name: 'Court Circular',
    templateId: 'govt_circular',
    domain: 'general',
    title: 'HIGH COURT ADMINISTRATIVE GAZETTE · DIGITAL ORDER',
    raw: 'Case Reference: W.P.(C) 4421/2026 | Bench: Division Bench-II\nOrder Summary: Commercial Arbitration Mediation timelines standardized to 45 days for MSME receivables under Section 18 MSMED Act.\nRegistrar Signature: Verified Digital Gazette Notification',
    unredactedRaw:
      'Case Reference: W.P.(C) 4421/2026 | Bench: Division Bench-II | Timeline: 45 Days (Sec 18 MSMED Act)',
    translatedHi:
      'उच्च न्यायालय प्रशासनिक राजपत्र · डिजिटल आदेश\nवाद संख्या: W.P.(C) 4421/2026 | पीठ: डिवीजन बेंच-II\nआदेश सार: एमएसएमई बकाया विवादों में मध्यस्थता अवधि MSMED अधिनियम की धारा 18 के तहत 45 दिन तय की गई।',
    translatedTa:
      'உயர் நீதிமன்ற நிர்வாக அரசிதழ் · டிஜிட்டல் உத்தரவு\nவழக்கு எண்: W.P.(C) 4421/2026 | அமர்வு: Division Bench-II\nஉத்தரவு: MSME நிலுவைத் தொகை சமரசக் காலக்கெடு பிரிவு 18-ன் கீழ் 45 நாட்களாக நிர்ணயம்.',
    fields: [
      { id: 'patient', label: 'Case Docket', value: 'W.P.(C) 4421/2026', confidence: 0.98, box: { top: '19%', left: '4%', width: '40%', height: '10%' } },
      { id: 'pii', label: 'Issuing Authority', value: 'Division Bench-II · Digital Gazette', confidence: 0.97, checksumBadge: 'Gazette Seal ✓', box: { top: '19%', left: '46%', width: '49%', height: '10%' } },
      { id: 'diagnosis', label: 'Statutory Citation', value: 'Section 18, MSMED Act Commercial Mediation', confidence: 0.96, box: { top: '34%', left: '4%', width: '82%', height: '10%' } },
      { id: 'rx', label: 'Mandated SLA', value: '45-Day Arbitration & Conciliation Window', confidence: 0.97, box: { top: '49%', left: '4%', width: '84%', height: '10%' } },
      { id: 'gst', label: 'Attestation', value: 'Registrar Digital Notification ✓', confidence: 0.96, box: { top: '65%', left: '4%', width: '78%', height: '10%' } },
    ],
    classification: { predictedType: 'legal_circular', confidence: 0.97, reasoning: 'Detected writ petition docket format, bench citation, and statutory section reference.', signals: ['W.P.(C)', 'Bench', 'Section 18'] },
    qaHint: 'Division Bench-II fixed MSME Section 18 mediation timelines to 45 days in W.P.(C) 4421/2026.',
  },
  'Lab Diagnostic Report': {
    name: 'Lab Diagnostic Report',
    templateId: 'lab_report',
    domain: 'medical',
    title: 'NABL ACCREDITED PATHOLOGY LAB · CBC & HBA1C PANEL',
    raw: 'Patient: Kavita Nair | Sample Barcode: LAB-908412 | NABL Cert: MC-3109\nHemoglobin: 12.8 g/dL (Ref: 12.0–15.5) | Platelets: 2,40,000 /cumm\nHbA1c (HPLC): 6.1% (Borderline — Suggest Dietary Follow-up)',
    unredactedRaw:
      'Patient: Kavita Nair | Ph: +91-9845099812 | Sample: LAB-908412 | Hb 12.8 | Platelets 2.4L | HbA1c 6.1%',
    translatedHi:
      'एनएबीएल प्रमाणित पैथोलॉजी लैब · रक्त एवं मधुमेह रिपोर्ट\nरोगी: कविता नायर | सैंपल कोड: LAB-908412\nहीमोग्लोबिन: 12.8 g/dL (सामान्य) | प्लेटलेट्स: 2,40,000\nHbA1c: 6.1% (सीमांत — आहार नियंत्रण एवं परामर्श आवश्यक)',
    translatedTa:
      'NABL அங்கீகரிக்கப்பட்ட ஆய்வகம் · இரத்த & HbA1c அறிக்கை\nநோயாளி: கவிதா நாயர் | மாதிரி: LAB-908412\nஹீமோகுளோபின்: 12.8 g/dL | பிளேட்லெட்: 2,40,000\nHbA1c: 6.1% (எல்லை நிலை — உணவுக் கட்டுப்பாடு பரிந்துரை)',
    fields: [
      { id: 'patient', label: 'Patient Name', value: 'Kavita Nair', confidence: 0.98, box: { top: '19%', left: '4%', width: '40%', height: '10%' } },
      { id: 'pii', label: 'NABL Lab Sample', value: 'LAB-908412 · NABL MC-3109', confidence: 0.99, checksumBadge: 'NABL Barcode ✓', box: { top: '19%', left: '46%', width: '49%', height: '10%' } },
      { id: 'diagnosis', label: 'Hemogram Values', value: 'Hb 12.8 g/dL · Platelets 2,40,000 /cumm', confidence: 0.98, box: { top: '34%', left: '4%', width: '82%', height: '10%' } },
      { id: 'rx', label: 'HbA1c (HPLC)', value: '6.1% — Borderline Glycemic Range', confidence: 0.97, box: { top: '49%', left: '4%', width: '84%', height: '10%' } },
      { id: 'gst', label: 'Advisory Flag', value: 'Clinical Dietary Review Suggested', confidence: 0.95, box: { top: '65%', left: '4%', width: '78%', height: '10%' } },
    ],
    classification: { predictedType: 'lab_report', confidence: 0.98, reasoning: 'Biomarker units (g/dL, HPLC), reference intervals, and NABL accreditation matched.', signals: ['NABL', 'Hemoglobin', 'HbA1c'] },
    qaHint: 'Hemoglobin (12.8 g/dL) and platelets (2,40,000) are normal; HbA1c is 6.1% (borderline).',
  },
  'Insurance Claim Form': {
    name: 'Insurance Claim Form',
    templateId: 'medical_rx',
    domain: 'medical',
    title: 'IRDAI CASHLESS HEALTH CLAIM · PART-A DISCHARGE BILL',
    raw: 'Policy ID: POL-HLTH-772104 | Claim Ref: CLM-2026-5501\nHospital: Apollo Regional Centre | Admitted: 01 Dec → Discharged: 04 Dec 2026\nClaimed Amount: ₹64,200.00 | Approved Cashless Payable: ₹59,800.00',
    unredactedRaw:
      'Policy: POL-HLTH-772104 | Claim: CLM-2026-5501 | Claimed ₹64,200 -> Approved ₹59,800',
    translatedHi:
      'IRDAI कैशलेस स्वास्थ्य बीमा दावा प्रपत्र\nपॉलिसी संख्या: POL-HLTH-772104 | दावा क्रमांक: CLM-2026-5501\nअस्पताल: अपोलो रीजनल सेंटर (01–04 दिसम्बर 2026)\nदावा राशि: ₹64,200.00 | स्वीकृत कैशलेस भुगतान: ₹59,800.00',
    translatedTa:
      'IRDAI பணமில்லா மருத்துவக் காப்பீட்டு விண்ணப்பம்\nபாலிசி: POL-HLTH-772104 | கோரிக்கை: CLM-2026-5501\nமருத்துவமனை: அப்போலோ மையம் (01–04 டிசம்பர் 2026)\nகோரிய தொகை: ₹64,200.00 | அனுமதிக்கப்பட்டது: ₹59,800.00',
    fields: [
      { id: 'patient', label: 'Policy & Claim ID', value: 'POL-HLTH-772104 · CLM-2026-5501', confidence: 0.99, box: { top: '19%', left: '4%', width: '40%', height: '10%' } },
      { id: 'pii', label: 'Network Hospital', value: 'Apollo Regional Centre · Cashless', confidence: 0.97, box: { top: '19%', left: '46%', width: '49%', height: '10%' } },
      { id: 'diagnosis', label: 'Hospitalization Window', value: '01 Dec 2026 → 04 Dec 2026 (3 Days)', confidence: 0.98, box: { top: '34%', left: '4%', width: '82%', height: '10%' } },
      { id: 'rx', label: 'Total Billed Claim', value: '₹64,200.00 (Room + Pharmacy + OT)', confidence: 0.96, box: { top: '49%', left: '4%', width: '84%', height: '10%' } },
      { id: 'gst', label: 'Approved Payout', value: '₹59,800.00 (Co-pay ₹4,400 deducted)', confidence: 0.97, checksumBadge: 'Claim Reconciliation ✓', box: { top: '65%', left: '4%', width: '78%', height: '10%' } },
    ],
    classification: { predictedType: 'insurance_claim', confidence: 0.98, reasoning: 'IRDAI policy prefix, claim reference, admission dates, and approved co-pay delta matched.', signals: ['IRDAI', 'Policy', 'Claim'] },
    qaHint: 'Out of ₹64,200 claimed for Dec 1–4 admission, ₹59,800 is approved as cashless payable.',
  },
  'Utility Electricity Bill': {
    name: 'Utility Electricity Bill',
    templateId: 'upi_receipt',
    domain: 'banking',
    title: 'UTTAR PRADESH POWER CORP (UPPCL) · SMART METER BILL',
    raw: 'Consumer No: 7429100881 | Meter ID: SM-KNP-88412 | Cycle: Nov 2026\nUnits Consumed: 412 kWh | Energy Charge: ₹2,884.00 + Fixed ₹220.00\nNet Payable by 18 Dec 2026: ₹3,104.00 (BBPS QR Enabled)',
    unredactedRaw:
      'Consumer: 7429100881 | Meter: SM-KNP-88412 | 412 kWh | Energy ₹2,884 + Fixed ₹220 = ₹3,104',
    translatedHi:
      'उत्तर प्रदेश पावर कॉर्पोरेशन (UPPCL) · स्मार्ट मीटर बिजली बिल\nउपभोक्ता संख्या: 7429100881 | मीटर: SM-KNP-88412 (नवंबर 2026)\nकुल खपत: 412 यूनिट (kWh) | ऊर्जा शुल्क: ₹2,884 + नियत शुल्क: ₹220\nदेय राशि (18 दिसम्बर तक): ₹3,104.00',
    translatedTa:
      'உத்தர பிரதேச மின் வாரியம் (UPPCL) · மின் கட்டண பில்\nநுகர்வோர் எண்: 7429100881 | மீட்டர்: SM-KNP-88412\nபயன்பாடு: 412 kWh | மொத்த கட்டணம் (18 டிசம்பருக்குள்): ₹3,104.00',
    fields: [
      { id: 'patient', label: 'Consumer Account', value: 'Consumer #7429100881 (UPPCL)', confidence: 0.99, box: { top: '19%', left: '4%', width: '40%', height: '10%' } },
      { id: 'pii', label: 'Smart Meter ID', value: 'SM-KNP-88412 · Nov 2026 Cycle', confidence: 0.98, box: { top: '19%', left: '46%', width: '49%', height: '10%' } },
      { id: 'diagnosis', label: 'Metered Units', value: '412 kWh · Domestic LMV-1 Tariff', confidence: 0.98, box: { top: '34%', left: '4%', width: '82%', height: '10%' } },
      { id: 'rx', label: 'Tariff Breakdown', value: 'Energy ₹2,884.00 + Fixed ₹220.00', confidence: 0.97, box: { top: '49%', left: '4%', width: '84%', height: '10%' } },
      { id: 'gst', label: 'Total Net Payable', value: '₹3,104.00 Due 18 Dec 2026', confidence: 0.99, checksumBadge: 'Tariff Sum Match ✓', box: { top: '65%', left: '4%', width: '78%', height: '10%' } },
    ],
    classification: { predictedType: 'utility_bill', confidence: 0.98, reasoning: 'Consumer ID, kWh consumption, tariff breakdown, and BBPS due date detected.', signals: ['kWh', 'Meter', 'Consumer No'] },
    qaHint: '412 kWh consumed in Nov 2026; total net bill ₹3,104 due by 18 Dec 2026.',
  },
  'Rental / Lease Deed': {
    name: 'Rental / Lease Deed',
    templateId: 'rent_agreement',
    domain: 'general',
    title: 'REGISTERED LEAVE & LICENSE AGREEMENT · 11 MONTHS',
    raw: 'Lessor: R. Venkataraman | Lessee: Quantum Mind Labs Pvt Ltd\nPremises: Unit 402, Cyber Corridor, Bengaluru | Monthly Rent: ₹48,000.00\nSecurity Deposit: ₹2,40,000.00 | Lock-in: 6 Months | Escalation: 5% YoY',
    unredactedRaw:
      'Lessor: R. Venkataraman | Lessee: Quantum Mind Labs | Unit 402 Bengaluru | Rent ₹48,000 | Deposit ₹2,40,000',
    translatedHi:
      'पंजीकृत किराया एवं लीव-लाइसेंस अनुबंध (11 माह)\nमकान मालिक: आर. वेंकटरमण | किरायेदार: क्वांटम माइंड लैब्स प्रा. लि.\nपरिसर: यूनिट 402, बेंगलुरु | मासिक किराया: ₹48,000.00\nसुरक्षा जमा: ₹2,40,000.00 | लॉक-इन: 6 माह | वार्षिक वृद्धि: 5%',
    translatedTa:
      'பதிவு செய்யப்பட்ட வாடகை ஒப்பந்தம் (11 மாதங்கள்)\nஉரிமையாளர்: R. வெங்கடராமன் | வாடகையாளர்: குவாண்டம் மைண்ட் லேப்ஸ்\nஇடம்: Unit 402, பெங்களூரு | மாத வாடகை: ₹48,000.00\nபாதுகாப்பு வைப்பு: ₹2,40,000.00 | 6 மாத லாக்-இன் | 5% உயர்வு',
    fields: [
      { id: 'patient', label: 'Lessor → Lessee', value: 'R. Venkataraman → Quantum Mind Labs', confidence: 0.98, box: { top: '19%', left: '4%', width: '40%', height: '10%' } },
      { id: 'pii', label: 'Agreement Term', value: '11-Month Leave & License (Bengaluru)', confidence: 0.97, box: { top: '19%', left: '46%', width: '49%', height: '10%' } },
      { id: 'diagnosis', label: 'Monthly Rent & Escalation', value: '₹48,000.00 / month · 5% YoY', confidence: 0.98, box: { top: '34%', left: '4%', width: '82%', height: '10%' } },
      { id: 'rx', label: 'Security Deposit', value: '₹2,40,000.00 (5× Monthly Rent Refundable)', confidence: 0.97, box: { top: '49%', left: '4%', width: '84%', height: '10%' } },
      { id: 'gst', label: 'Lock-In Clause', value: '6-Month Mutual Notice Lock-In ✓', confidence: 0.96, box: { top: '65%', left: '4%', width: '78%', height: '10%' } },
    ],
    classification: { predictedType: 'lease_deed', confidence: 0.98, reasoning: 'Detected lessor/lessee parties, monthly rent, security deposit, and lock-in period.', signals: ['Lessor', 'Lessee', 'Deposit'] },
    qaHint: 'Monthly rent is ₹48,000 with ₹2,40,000 refundable deposit, 6-month lock-in, and 5% annual escalation.',
  },
};

function cleanSpeechText(raw: string): string {
  return raw
    .replace(/\[REDACTED_[A-Z0-9_]+\]/g, 'redacted')
    .replace(/[\u2713\u2714]\ufe0f?|[•#*_`]+/g, ' ')
    .replace(/\s*\|\s*/g, ', ')
    .replace(/→/g, ' to ')
    .replace(/\n+/g, '. ')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

export function splitSpeechChunks(text: string): string[] {
  const cleaned = cleanSpeechText(text);
  if (!cleaned) return [];
  if (cleaned.length <= 190) return [cleaned];

  const parts = cleaned.split(/(?<=[.!?।])\s+/);
  let firstChunk = '';
  for (let i = 0; i < parts.length; i++) {
    const candidate = firstChunk ? `${firstChunk} ${parts[i]}` : parts[i];
    if (candidate.length <= 190 || firstChunk === '') {
      firstChunk = candidate.slice(0, 190);
    } else {
      break;
    }
  }
  return [firstChunk];
}

const DOC_CATEGORY_TO_TEMPLATE_ID: Readonly<Record<string, string>> = {
  ID_AADHAAR: 'aadhaar_kyc',
  ID_PAN: 'pan_card',
  ID_PASSPORT_DL: 'passport_dl',
  ID_KYC: 'aadhaar_kyc',
  GST_INVOICE: 'gst_invoice',
  RECEIPT: 'upi_receipt',
  MEDICAL_PRESCRIPTION: 'medical_rx',
  LAB_REPORT: 'lab_report',
  BANK_STATEMENT: 'bank_statement',
  LEGAL_AGREEMENT: 'rent_agreement',
  PURCHASE_ORDER: 'purchase_order',
  SALARY_SLIP: 'salary_slip',
  GOVT_CIRCULAR: 'govt_circular',
};

export function resolveTemplateForDocCategory(
  docCategory: unknown,
  fallbackTemplateId: string,
): string {
  const clean = String(docCategory || '').trim().toUpperCase();
  return DOC_CATEGORY_TO_TEMPLATE_ID[clean] ?? fallbackTemplateId;
}

export function resolveUiCategoryForDocument(
  res: Record<string, unknown>,
  fallbackFilename?: string,
): (typeof TEMPLATES_12)[number] | null {
  const docCat = String(res.doc_category || '').trim().toUpperCase();
  const predType = String(res.predicted_type || '').trim().toLowerCase();
  const tplId = String(res.template_id || '').trim().toLowerCase();
  const corpus = [
    res.clean_plain_text,
    res.raw_text,
    res.markdown,
    res.reasoning,
    res.filename,
    fallbackFilename,
    res.extracted_data ? JSON.stringify(res.extracted_data) : '',
  ]
    .filter(Boolean)
    .join(' ');
  const low = corpus.toLowerCase();
  const up = corpus.toUpperCase();

  // 1. Identity / KYC (PAN, Aadhaar, Passport/DL)
  if (
    docCat === 'ID_PAN' ||
    docCat === 'ID_AADHAAR' ||
    docCat === 'ID_KYC' ||
    docCat === 'ID_PASSPORT_DL' ||
    predType === 'kyc_identity' ||
    tplId === 'pan_card' ||
    tplId === 'aadhaar_kyc' ||
    tplId === 'passport_dl' ||
    /\b[A-Z]{5}[0-9]{4}[A-Z]\b/.test(up) ||
    low.includes('income tax department') ||
    low.includes('permanent account number') ||
    low.includes('aadhaar') ||
    low.includes('uidai') ||
    low.includes('driving licence')
  ) {
    return 'Aadhaar / PAN KYC';
  }

  // 2. Logistics / Lorry Receipt (LR / Bilty)
  if (
    predType === 'lorry_receipt' ||
    low.includes('lorry receipt') ||
    low.includes('bilty') ||
    low.includes('consignor') ||
    low.includes('consignee') ||
    /\blr[-_ ]?\d{3,}\b/.test(low)
  ) {
    return 'Lorry Receipt (LR)';
  }

  // 3. Railway Ticket / PNR
  if (
    predType === 'railway_ticket' ||
    low.includes('irctc') ||
    low.includes('indian railways') ||
    low.includes('electronic reservation') ||
    low.includes('shatabdi') ||
    low.includes('rajdhani') ||
    /\bpnr\b/.test(low)
  ) {
    return 'Railway Ticket / PNR';
  }

  // 4. Insurance Claim Form
  if (
    predType === 'insurance_claim' ||
    low.includes('irdai') ||
    low.includes('insurance claim') ||
    low.includes('claim ref') ||
    low.includes('policy id') ||
    (low.includes('cashless') && low.includes('claim'))
  ) {
    return 'Insurance Claim Form';
  }

  // 5. Discharge Summary (check before generic OPD prescription)
  if (
    predType === 'medical_discharge' ||
    low.includes('discharge summary') ||
    low.includes('discharge meds') ||
    low.includes('ipd no') ||
    low.includes('admitted:')
  ) {
    return 'Discharge Summary';
  }

  // 6. Lab Diagnostic Report
  if (
    docCat === 'LAB_REPORT' ||
    predType === 'lab_report' ||
    tplId === 'lab_report' ||
    low.includes('hemoglobin') ||
    low.includes('hba1c') ||
    low.includes('pathology') ||
    low.includes('nabl') ||
    low.includes('diagnostic report') ||
    low.includes('lab report')
  ) {
    return 'Lab Diagnostic Report';
  }

  // 7. OPD Prescription
  if (
    docCat === 'MEDICAL_PRESCRIPTION' ||
    docCat === 'MEDICAL_OPD' ||
    predType === 'medical_prescription' ||
    tplId === 'medical_rx' ||
    low.includes('prescription') ||
    low.includes('paracetamol') ||
    /\bopd\b/.test(low) ||
    /\brx\b/.test(low)
  ) {
    return 'OPD Prescription';
  }

  // 8. Utility Electricity Bill (check before generic invoice/receipt)
  if (
    predType === 'utility_bill' ||
    low.includes('electricity bill') ||
    low.includes('power corp') ||
    low.includes('uppcl') ||
    low.includes('smart meter') ||
    low.includes('units consumed') ||
    /\bkwh\b/.test(low) ||
    low.includes('utility bill')
  ) {
    return 'Utility Electricity Bill';
  }

  // 9. Rental / Lease Deed
  if (
    predType === 'lease_deed' ||
    tplId === 'rent_agreement' ||
    low.includes('leave and license') ||
    low.includes('rent agreement') ||
    low.includes('lease deed') ||
    low.includes('lessor') ||
    low.includes('lessee') ||
    low.includes('landlord') ||
    low.includes('monthly rent')
  ) {
    return 'Rental / Lease Deed';
  }

  // 10. Court Circular
  if (
    docCat === 'GOVT_CIRCULAR' ||
    predType === 'legal_circular' ||
    tplId === 'govt_circular' ||
    low.includes('high court') ||
    low.includes('supreme court') ||
    low.includes('writ petition') ||
    low.includes('w.p.(c)') ||
    low.includes('division bench') ||
    low.includes('gazette') ||
    low.includes('court circular') ||
    low.includes('office memorandum')
  ) {
    return 'Court Circular';
  }

  // 11. Bank Passbook
  if (
    docCat === 'BANK_STATEMENT' ||
    predType === 'bank_statement' ||
    tplId === 'bank_statement' ||
    low.includes('passbook') ||
    low.includes('bank statement') ||
    low.includes('ifsc') ||
    low.includes('opening balance') ||
    low.includes('closing balance')
  ) {
    return 'Bank Passbook';
  }

  // 12. GST Tax Invoice
  if (
    docCat === 'GST_INVOICE' ||
    predType === 'gst_invoice' ||
    tplId === 'gst_invoice' ||
    low.includes('gstin') ||
    low.includes('tax invoice') ||
    low.includes('cgst') ||
    low.includes('sgst')
  ) {
    return 'GST Tax Invoice';
  }

  if (docCat === 'LEGAL_AGREEMENT') return 'Rental / Lease Deed';
  if (tplId === 'purchase_order') return 'Lorry Receipt (LR)';
  return null;
}

export function extractDocQualityBadges(res: Record<string, unknown>): string[] {
  const badges: string[] = [];
  if (res.ocr_engine) {
    badges.push(`Engine: ${String(res.ocr_engine)}`);
  }
  const iq = res.image_quality as Record<string, unknown> | undefined;
  if (iq) {
    if (iq.blur_restored || iq.auto_enhanced || iq.blur_detected) {
      badges.push(iq.blur_detected ? 'Blur Restored ✓' : 'Auto-Enhanced ✓');
    }
    if (iq.glare_detected) {
      badges.push('Glare Dewarped ✓');
    }
  }
  const vr = res.validation_report as Record<string, unknown> | undefined;
  if (vr) {
    if (Array.isArray(vr.checks)) {
      for (const item of vr.checks as Array<Record<string, unknown>>) {
        if (item && item.passed && item.label) {
          badges.push(String(item.label));
        }
      }
    }
    if (vr.gstin_valid === true) badges.push('GSTIN Mod-36 Valid ✓');
    if (vr.aadhaar_verhoeff_valid === true) badges.push('Aadhaar Verhoeff ✓');
    if (vr.pan_format_valid === true) badges.push('PAN Valid ✓');
    if (vr.tax_arithmetic_match === true) badges.push('Tax Math Match ✓');
  }
  return Array.from(new Set(badges)).slice(0, 5);
}

function toCssBoxRect(
  rawCoords: unknown,
  fallbackBox: { top: string; left: string; width: string; height: string },
): { box: { top: string; left: string; width: string; height: string }; hasRealCoords: boolean } {
  if (
    Array.isArray(rawCoords) &&
    rawCoords.length === 4 &&
    rawCoords.every((v) => typeof v === 'number' && Number.isFinite(v))
  ) {
    const [x0, y0, x1, y1] = rawCoords as [number, number, number, number];
    const leftPct = Math.max(0, Math.min(98, x0 * 100));
    const topPct = Math.max(0, Math.min(98, y0 * 100));
    const widthPct = Math.max(4, Math.min(100 - leftPct, (x1 - x0) * 100));
    const heightPct = Math.max(3, Math.min(100 - topPct, (y1 - y0) * 100));
    return {
      box: {
        top: `${topPct.toFixed(2)}%`,
        left: `${leftPct.toFixed(2)}%`,
        width: `${widthPct.toFixed(2)}%`,
        height: `${heightPct.toFixed(2)}%`,
      },
      hasRealCoords: true,
    };
  }
  return { box: fallbackBox, hasRealCoords: false };
}

export function mapBackendFieldsToBBox(
  res: Record<string, unknown>,
  fallbackFields: DocBBoxField[],
  preferFallback = true,
): DocBBoxField[] {
  const boxes = [
    { top: '19%', left: '4%', width: '40%', height: '10%' },
    { top: '19%', left: '46%', width: '49%', height: '10%' },
    { top: '34%', left: '4%', width: '82%', height: '10%' },
    { top: '49%', left: '4%', width: '84%', height: '10%' },
    { top: '65%', left: '4%', width: '78%', height: '10%' },
  ];

  const fieldBoxes = Array.isArray(res.field_boxes) ? (res.field_boxes as Array<Record<string, unknown>>) : null;
  if (fieldBoxes && fieldBoxes.length > 0) {
    return fieldBoxes.slice(0, 8).map((fb, idx) => {
      const rect = toCssBoxRect(fb.bbox, boxes[idx % boxes.length]);
      return {
        id: fallbackFields[idx]?.id || `fbox_${idx}`,
        label: String(fb.label || fb.field_key || `Field ${idx + 1}`),
        value: String(fb.value ?? ''),
        confidence: Number(fb.confidence ?? 0.94),
        page: Number(fb.page ?? 1),
        hasRealCoords: rect.hasRealCoords,
        box: rect.box,
      };
    });
  }

  const cleanData =
    res.extracted_data && typeof res.extracted_data === 'object'
      ? (res.extracted_data as Record<string, unknown>)
      : null;

  const lookupCleanAlias = (fieldKey: string): string | null => {
    if (!cleanData) return null;
    const norm = fieldKey.toLowerCase();
    const aliasCandidates: Record<string, string[]> = {
      fathers_name: ['father_name', 'fathers_name'],
      father_name: ['father_name', 'fathers_name'],
      full_name: ['holder_name', 'full_name', 'patient_name'],
      dob: ['date_of_birth', 'dob'],
      date_of_birth: ['date_of_birth', 'dob'],
      pan_number: ['pan_number'],
    };
    const keysToTry = aliasCandidates[norm] ?? [norm];
    for (const k of keysToTry) {
      const val = cleanData[k];
      if (val !== null && val !== undefined && String(val).trim() !== '') {
        return String(val).trim();
      }
    }
    return null;
  };

  const hasPan = Boolean(cleanData?.pan_number);
  const ignoredDupKeys = new Set(['field', 'value', 'label', 'bbox', 'page', 'confidence']);
  if (hasPan) ignoredDupKeys.add('id');

  const fieldDetails = Array.isArray(res.field_details) ? (res.field_details as Array<Record<string, unknown>>) : null;
  if (fieldDetails && fieldDetails.length > 0) {
    return fieldDetails
      .filter((item) => !ignoredDupKeys.has(String(item.name || '').toLowerCase()))
      .slice(0, 8)
      .map((item, idx) => {
        const fieldName = String(item.name || `Field ${idx + 1}`);
        const fallbackVal = lookupCleanAlias(fieldName);
        const resolvedVal =
          item.value !== null && item.value !== undefined && String(item.value).trim()
            ? String(item.value)
            : fallbackVal ?? 'null (absent)';
        const isPresent = Boolean(item.found || (fallbackVal && fallbackVal.length > 0));
        const rect = toCssBoxRect(item.bbox, boxes[idx % boxes.length]);
        return {
          id: fallbackFields[idx]?.id || `field_${idx}`,
          label: fieldName.replace(/_/g, ' '),
          value: resolvedVal,
          confidence: Number(item.confidence ?? (isPresent ? 0.94 : 0.0)),
          checksumBadge: isPresent ? 'Schema Grounded ✓' : undefined,
          page: Number(item.page ?? 1),
          hasRealCoords: rect.hasRealCoords,
          box: rect.box,
        };
      });
  }

  const bboxes = Array.isArray(res.bounding_boxes) ? (res.bounding_boxes as Array<Record<string, unknown>>) : [];
  const rawFields = (
    res.fields && typeof res.fields === 'object' && Object.keys(res.fields as object).length > 0
      ? res.fields
      : res.extracted_data && typeof res.extracted_data === 'object' && Object.keys(res.extracted_data as object).length > 0
        ? res.extracted_data
        : res.source_fields && typeof res.source_fields === 'object'
          ? res.source_fields
          : null
  ) as Record<string, unknown> | null;
  if (rawFields && Object.keys(rawFields).length > 0) {
    return Object.entries(rawFields)
      .filter(([k]) => !ignoredDupKeys.has(k.toLowerCase()))
      .slice(0, 8)
      .map(([k, v], idx) => {
        const valStr = String(v ?? 'null');
        const matched = bboxes.find(
          (b) =>
            String(b.field_key || '').toLowerCase() === k.toLowerCase() ||
            (valStr.length >= 3 && String(b.text || '').toLowerCase().includes(valStr.toLowerCase())),
        );
        const rect = toCssBoxRect(matched?.bbox, boxes[idx % boxes.length]);
        return {
          id: fallbackFields[idx]?.id || `field_${idx}`,
          label: k.replace(/_/g, ' '),
          value: valStr,
          confidence: Number(matched?.confidence ?? 0.96),
          page: Number(matched?.page ?? 1),
          hasRealCoords: rect.hasRealCoords,
          box: rect.box,
        };
      });
  }

  if (preferFallback) {
    return fallbackFields;
  }

  const scene = res.scene_details as Record<string, unknown> | undefined;
  if (scene && typeof scene === 'object' && Object.keys(scene).length > 0) {
    const entries: DocBBoxField[] = [];
    if (scene.scene_summary) {
      entries.push({ id: 'scene_sum', label: 'Scene Summary', value: String(scene.scene_summary), confidence: 0.92, box: boxes[0] });
    }
    if (Array.isArray(scene.visible_text_lines) && scene.visible_text_lines.length > 0) {
      entries.push({ id: 'scene_txt', label: 'Visible Text', value: scene.visible_text_lines.slice(0, 3).join(' · '), confidence: 0.89, box: boxes[1] });
    }
    if (Array.isArray(scene.labels_and_brands) && scene.labels_and_brands.length > 0) {
      entries.push({ id: 'scene_lbl', label: 'Labels & Brands', value: scene.labels_and_brands.join(', '), confidence: 0.88, box: boxes[2] });
    }
    if (entries.length > 0) return entries;
  }

  if (bboxes.length > 0) {
    return bboxes.slice(0, 6).map((b, idx) => {
      const rect = toCssBoxRect(b.bbox, boxes[idx % boxes.length]);
      return {
        id: `bbox_${idx}`,
        label: String(b.field_key || `Line ${idx + 1}`),
        value: String(b.text || '').slice(0, 140),
        confidence: Number(b.confidence ?? 0.9),
        page: Number(b.page ?? 1),
        hasRealCoords: rect.hasRealCoords,
        box: rect.box,
      };
    });
  }

  if (Array.isArray(res.segments) && res.segments.length > 0) {
    return (res.segments as Array<Record<string, unknown>>).slice(0, 5).map((s, idx) => {
      const segType = String(s.document_type || s.doc_type || 'document');
      const segDesc = String(s.summary || s.reasoning || s.preview_text || '');
      return {
        id: `seg_${idx}`,
        label: `Segment ${idx + 1} (${segType})`,
        value: `Pages ${String(s.start_page ?? 1)}–${String(s.end_page ?? 1)}${segDesc ? ` · ${segDesc}` : ''}`.slice(0, 120),
        confidence: Number(s.confidence ?? 0.92),
        box: boxes[idx % boxes.length],
      };
    });
  }

  if (res.predicted_type) {
    return [
      {
        id: 'cls_type',
        label: 'Predicted Document Type',
        value: String(res.predicted_type),
        confidence: Number(res.confidence ?? 0.9),
        checksumBadge: Array.isArray(res.matched_signals) ? (res.matched_signals as string[]).slice(0, 3).join(', ') : undefined,
        box: boxes[0],
      },
    ];
  }

  const rawLine = String(res.markdown || res.raw_text || '').trim().split('\n')[0] || 'Processed in RAM cleanly';
  return [{ id: 'doc_summary', label: 'Extracted Content', value: rawLine.slice(0, 140), confidence: 0.92, box: boxes[0] }];
}

export function buildPreviewPillarOutput(
  pillar: DocPillar,
  sample: DocSampleTemplate,
  extractedMd: string,
  targetLang: string,
  langName: string,
  translateDoc = false,
  fieldsForPreview?: DocBBoxField[],
): { banner: string; mdOut: string; fields: DocBBoxField[] } {
  const activeFields = fieldsForPreview ?? sample.fields;
  const nativeTx =
    !translateDoc || targetLang === 'en'
      ? extractedMd
      : targetLang === 'ta'
        ? sample.translatedTa
        : sample.translatedHi;
  if (pillar === 'extract') {
    const schemaSummary = activeFields
      .map((f) => `${f.label}: ${f.value} (${Math.round(f.confidence * 100)}%)`)
      .join('\n');
    return {
      banner: `Schema Extraction (${sample.templateId}) · ${activeFields.length}/${activeFields.length} grounded fields · Null on absent ✓`,
      mdOut: `Extracted Schema (${sample.templateId})\n${schemaSummary}\n\n${nativeTx}`,
      fields: activeFields,
    };
  }
  if (pillar === 'classify') {
    const cls = sample.classification;
    return {
      banner: `Classified as ${cls.predictedType} (${Math.round(cls.confidence * 100)}% confidence) · Signals: ${cls.signals.join(', ')}`,
      mdOut: `Classification Verdict: ${cls.predictedType} (${Math.round(cls.confidence * 100)}%)\nReasoning: ${cls.reasoning}\nMatched Signals: ${cls.signals.join(', ')}\n\n${extractedMd}`,
      fields: activeFields,
    };
  }
  if (pillar === 'split') {
    return {
      banner: `Split Bundle Complete · 2 logical segments detected (0 B stored on server)`,
      mdOut: `Multi-Document Bundle Split (2 Segments)\n1. Page 1 — ${sample.classification.predictedType} (${Math.round(sample.classification.confidence * 100)}%)\nSummary: ${activeFields[0]?.value} · ${activeFields[4]?.value || activeFields[2]?.value}\n2. Supporting Annexure / Fee Receipt (92%)\nTax / Total Reconciliation Checked ✓`,
      fields: activeFields,
    };
  }
  if (pillar === 'translate') {
    const translatedPreview =
      targetLang === 'en'
        ? extractedMd
        : targetLang === 'ta'
          ? sample.translatedTa
          : sample.translatedHi;
    return {
      banner: `Batch Translate → ${langName} (${targetLang}) · Own IndicTrans2 1B CT2 INT8`,
      mdOut: translatedPreview,
      fields: activeFields,
    };
  }
  return {
    banner: `Parsed Layout (${sample.domain}) · 0 B Stored`,
    mdOut: nativeTx,
    fields: activeFields,
  };
}
