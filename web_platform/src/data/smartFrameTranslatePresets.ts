import type { SmartFrameScenarioId } from './smartFrameScenarios';

export interface TranslateDemoForEnglish {
  label: string;
  srcLang: string;
  text: string;
  enFallback: string;
}

export interface TranslateDemoForIndic {
  label: string;
  text: string;
  previewByLang: Partial<Record<string, string>>;
}

export interface ScenarioEnrichment {
  insight: string;
  indicSources: [string, string];
  chips: Array<{ label: string; question: string; previewReply: string }>;
}

export const DEMO_TURNS_FOR_ENGLISH: TranslateDemoForEnglish[] = [
  {
    label: 'Hindi · Breaker Safety',
    srcLang: 'hi',
    text: 'मेन ब्रेकर बंद कर दिया गया है; रिले B2 रीसेट करने से पहले तीस सेकंड रुकें।',
    enFallback: 'Main breaker isolated; wait thirty seconds before resetting relay B2.',
  },
  {
    label: 'Tamil · OPD Dosage',
    srcLang: 'ta',
    text: 'மூன்று நாட்களுக்கு உணவுக்குப் பிறகு தினமும் இருமுறை பாராசிட்டமால் 650 மி.கி சாப்பிடுங்கள்.',
    enFallback: 'Take Paracetamol 650 mg twice daily after meals for three days.',
  },
  {
    label: 'Gujarati · Valve Check',
    srcLang: 'gu',
    text: 'વાલ્વનું દબાણ 4.8 બાર છે અને સુરક્ષિત મર્યાદાની અંદર છે.',
    enFallback: 'Valve pressure is 4.8 BAR and within safe operating limits.',
  },
];

export const DEMO_TURNS_FOR_INDIC: TranslateDemoForIndic[] = [
  {
    label: 'OPD Guidance',
    text: 'Take Paracetamol 650 mg twice daily after meals for three days.',
    previewByLang: {
      hi: 'तीन दिनों तक भोजन के बाद दिन में दो बार पैरासिटामोल 650 मिग्रा लें।',
      ta: 'மூன்று நாட்களுக்கு உணவுக்குப் பிறகு தினமும் இருமுறை பாராசிட்டமால் 650 மி.கி எடுக்கவும்.',
      te: 'మూడు రోజుల పాటు భోజనం తర్వాత రోజుకు రెండుసార్లు పారాసిటమాల్ 650 మి.గ్రా తీసుకోండి.',
      gu: 'ત્રણ દિવસ ભોજન પછી દિવસમાં બે વાર પેરાસિટામોલ 650 મિગ્રા લો.',
      mr: 'तीन दिवस जेवणानंतर दिवसातून दोनदा पॅरासिटामॉल ६५० मिग्रॅ घ्या.',
    },
  },
  {
    label: 'Platform Wayfinding',
    text: 'Proceed to Platform 4 via the northern foot overbridge toward coach B3.',
    previewByLang: {
      hi: 'कोच B3 के लिए उत्तरी फुट ओवरब्रिज से प्लेटफ़ॉर्म 4 पर जाएं।',
      te: 'కోచ్ B3 వైపు ఉత్తర ఫుట్ ఓవర్‌బ్రిడ్జ్ మీదుగా ప్లాట్‌ఫారమ్ 4 కు వెళ్లండి.',
      ta: 'பெட்டி B3 நோக்கி வடக்கு நடைமேம்பாலம் வழியாக நடைமேடை 4 க்குச் செல்லவும்.',
    },
  },
  {
    label: 'Lockout Alert',
    text: 'Main breaker isolated; wait thirty seconds before resetting relay B2.',
    previewByLang: {
      hi: 'मेन ब्रेकर अलग है; रिले B2 रीसेट करने से पहले तीस सेकंड रुकें।',
      gu: 'મેઇન બ્રેકર અલગ છે; રિલે B2 રીસેટ કરતાં પહેલાં ત્રીસ સેકન્ડ રાહ જુઓ.',
      ta: 'பிரதான பிரேக்கர் பிரிக்கப்பட்டது; ரிலே B2 மீட்டமைக்க 30 வினாடிகள் காத்திருக்கவும்.',
    },
  },
];

export const SCENARIO_ENRICHMENTS: Record<SmartFrameScenarioId, ScenarioEnrichment> = {
  industrial: {
    insight: 'Safety Summary: Isolate 415V lockout before service; valve pressure 4.8 BAR is within the safe < 5.5 limit.',
    indicSources: [
      'सावधानी: 415V 3-फ़ेज़ मेन ब्रेकर · लॉकआउट अलग करें',
      'वाल्व दबाव: 4.8 BAR (सुरक्षित < 5.5)',
    ],
    chips: [
      { label: 'Is this panel safe?', question: 'Is this 415V panel safe to reset right now?', previewReply: 'Wait 30 seconds after lockout isolation before touching relay B2 on the 415V panel.' },
      { label: 'Is 4.8 BAR normal?', question: 'Is valve pressure 4.8 BAR within safe limits?', previewReply: 'Yes — 4.8 BAR is safely below the 5.5 BAR ceiling threshold.' },
      { label: 'Lockout steps', question: 'What lockout steps apply before servicing?', previewReply: 'Confirm main 415V breaker off, verify zero voltage, tag relay B2, wait 30 seconds.' },
    ],
  },
  medical_opd: {
    insight: 'Clinical Grounding: OPD Ward 4 · Paracetamol 650 mg twice daily after meals; patient helpline masked under DPDP privacy.',
    indicSources: [
      'ओपीडी वार्ड 4 · पैरासिटामोल 650 मिग्रा दिन में दो बार',
      'रोगी हेल्पलाइन: [REDACTED_PHONE] (DPDP सुरक्षा)',
    ],
    chips: [
      { label: 'Read dosage & expiry', question: 'What tablet dosage and schedule is shown?', previewReply: 'Take Tab Paracetamol 650 mg twice daily (BD) after meals at OPD Ward 4.' },
      { label: 'Any allergy risk?', question: 'Should hepatic or paracetamol allergy checks run first?', previewReply: 'Confirm patient has no paracetamol sensitivity or active liver warning before dispensing 650 mg BD.' },
      { label: 'PII shielded?', question: 'Was sensitive patient contact data redacted on frame?', previewReply: 'Yes — patient phone numbers are masked as [REDACTED_PHONE] in RAM with 0 B persisted.' },
    ],
  },
  railway_signage: {
    insight: 'Wayfinding Cue: Chennai Express 12622 is on time at Platform 4; follow Exit Gate 2 for Metro Shuttle & Bus Bay.',
    indicSources: [
      'ప్లాట్‌ఫారమ్ 4 · చెన్నై ఎక్స్‌ప్రెస్ 12622 సమయానికి వస్తోంది',
      'నిష్క్రమణ → మెట్రో షటిల్ & బస్ బే గేట్ 2',
    ],
    chips: [
      { label: 'Which platform?', question: 'Which platform is Chennai Express 12622 arriving on?', previewReply: 'Chennai Express 12622 is scheduled on time at Platform 4 via the northern foot overbridge.' },
      { label: 'Train timing?', question: 'Is Express 12622 delayed or on schedule?', previewReply: 'The live station board confirms 12622 Chennai Express is running ON TIME.' },
      { label: 'Translate notice', question: 'Translate the exit shuttle direction board.', previewReply: 'Exit toward Gate 2 connects directly to the Metro Shuttle and inter-city Bus Bay.' },
    ],
  },
  retail_accessibility: {
    insight: 'Medication Check: Amoxicillin 500 mg (Schedule H), 1 capsule after dinner; MRP Rs 148.00, valid until Nov 2027.',
    indicSources: [
      'एमोक्सिसिलिन 500 मिग्रा · कीमत ₹148.00 · समाप्ति 11/2027',
      'खुराक: रात के खाने के बाद एक कैप्सूल · शेड्यूल H',
    ],
    chips: [
      { label: 'Read dosage & expiry', question: 'Read the capsule strength, dosage, MRP and expiry date.', previewReply: 'Amoxicillin 500 mg (Schedule H): take 1 capsule after dinner. MRP Rs 148, expires Nov 2027.' },
      { label: 'When does it expire?', question: 'Is the medicine strip within its expiry period?', previewReply: 'Valid through November 2027 (EXP 11/2027) — safe from expiry date standpoint.' },
      { label: 'Price check?', question: 'What is the printed MRP ceiling for this strip?', previewReply: 'Maximum Retail Price printed on the strip is Rs 148.00 inclusive of taxes.' },
    ],
  },
  logistics_warehouse: {
    insight: 'Dispatch Verified: Supplier GSTIN 27AAACM1234F1Z5 valid · Route COLD-CHAIN-40 (LR MUM-88412) to Pune Bay B7 by 18:00.',
    indicSources: [
      'GSTIN 27AAACM1234F1Z5 सत्यापित · LR MUM-88412 · बे B7',
      'SKU कोल्ड-चेन-40 · पुणे हब डिस्पैच 18:00',
    ],
    chips: [
      { label: 'Is GSTIN valid?', question: 'Verify the supplier GSTIN checksum in view.', previewReply: 'GSTIN 27AAACM1234F1Z5 passes Mod-36 checksum verification for Maharashtra state code 27.' },
      { label: 'Which dispatch bay?', question: 'Which bay receives lorry receipt MUM-88412?', previewReply: 'Move COLD-CHAIN-40 pallet under LR MUM-88412 directly to Pune Dispatch Bay B7.' },
      { label: 'Dispatch time?', question: 'When does the Pune Hub cold-chain dispatch close?', previewReply: 'Scheduled Pune Hub cold-chain dispatch cutoff is 18:00 IST.' },
    ],
  },
  conference_captions: {
    insight: 'Bridge Live: Plenary Session B is connected on Room VS-K9CN across all 22 scheduled Indian languages + English.',
    indicSources: [
      'पूर्ण सत्र B · ब्रिज रूम VS-K9CN लाइव',
      'प्रतिनिधि चैनल · 22 भारतीय भाषाएँ सक्रिय',
    ],
    chips: [
      { label: 'Which bridge room?', question: 'Which Bridge Room code is active for Plenary Session B?', previewReply: 'Bridge Room VS-K9CN is live for multi-speaker translation inside Plenary Session B.' },
      { label: 'Active languages?', question: 'How many languages can delegates follow simultaneously?', previewReply: 'All 22 scheduled Indian languages plus English run concurrently with O(1) translation dedup.' },
      { label: 'Key resolution?', question: 'Summarize the latest speaker turn on stage.', previewReply: 'Delegates approved open-weights sovereign edge deployment for Q3.' },
    ],
  },
};
