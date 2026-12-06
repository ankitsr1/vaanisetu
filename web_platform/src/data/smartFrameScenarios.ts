import { LanguageMeta, formatLanguageDisplayName } from './languages';

export type SmartFrameScenarioId =
  | 'industrial'
  | 'medical_opd'
  | 'railway_signage'
  | 'retail_accessibility'
  | 'logistics_warehouse'
  | 'conference_captions';

export interface PreviewAnchorItem {
  anchor_id: string;
  bbox: [number, number, number, number];
  source_text: string;
  translations: Partial<Record<string, string>>;
  z_depth_m: number;
}

export interface SmartFrameScenarioSpec {
  id: SmartFrameScenarioId;
  shortLabel: string;
  badge: string;
  title: string;
  subtitle: string;
  defaultLang: string;
  hometownHint: string;
  quickQuestion: string;
  subtitleTurnSample: string;
  spokenIndicSourceForEn: { langTag: string; text: string };
  subtitleTranslations: Partial<Record<string, string>>;
  detectedObjects: Array<{ object_id: string; label: string; confidence: number; bbox: [number, number, number, number] }>;
  anchors: PreviewAnchorItem[];
  backdropAccent: string;
  lensTint: string;
}

export const WEARABLE_QUICK_CHIPS: Array<{ label: string; question: string }> = [
  { label: 'Is this panel safe?', question: 'Is this 415V panel safe to reset right now?' },
  { label: 'Read dosage & expiry', question: 'What tablet dosage and expiry is shown?' },
  { label: 'Which platform?', question: 'Which platform and gate route is displayed?' },
];

export const SMART_FRAME_SCENARIOS: SmartFrameScenarioSpec[] = [
  {
    id: 'industrial',
    shortLabel: 'Industrial',
    badge: 'INDUSTRIAL · SAFETY SOP',
    title: 'Industrial Maintenance & Safety Copilot',
    subtitle:
      'Q-Vision locks onto breaker panels & pressure gauges while Q-AR Nexus overlays safety SOP warnings and spoken instructions in Gujarati, Hindi, Marathi, or Tamil.',
    defaultLang: 'gu',
    hometownHint: 'Ahmedabad',
    quickQuestion: 'Is this panel safe?',
    subtitleTurnSample: 'Main breaker isolated; wait thirty seconds before resetting relay B2.',
    spokenIndicSourceForEn: {
      langTag: 'Hindi · Auto-LID',
      text: 'मेन ब्रेकर बंद कर दिया गया है; रिले B2 रीसेट करने से पहले तीस सेकंड रुकें।',
    },
    subtitleTranslations: {
      en: 'Main breaker isolated; wait thirty seconds before resetting relay B2.',
      hi: 'मेन ब्रेकर अलग है; रिले B2 रीसेट करने से पहले तीस सेकंड रुकें।',
      gu: 'મેઇન બ્રેકર અલગ છે; રિલે B2 રીસેટ કરતાં પહેલાં ત્રીસ સેકન્ડ રાહ જુઓ.',
      ta: 'பிரதான பிரேக்கர் பிரிக்கப்பட்டது; ரிலே B2 மீட்டமைக்க 30 வினாடிகள் காத்திருக்கவும்.',
      te: 'మెయిన్ బ్రేకర్ వేరు చేయబడింది; రిలే B2 రీసెట్ చేసే ముందు 30 సెకన్లు వేచి ఉండండి.',
      mr: 'मेन ब्रेकर वेगळा केला आहे; रिले B2 रीसेट करण्यापूर्वी तीस सेकंद थांबा.',
      bn: 'মেইন ব্রেকার বিচ্ছিন্ন; রিলে B2 রিসেট করার আগে ত্রিশ সেকেন্ড অপেক্ষা করুন।',
      kn: 'ಮುಖ್ಯ ಬ್ರೇಕರ್ ಪ್ರತ್ಯೇಕವಾಗಿದೆ; ರಿಲೇ B2 ಮರುಹೊಂದಿಸುವ ಮೊದಲು 30 ಸೆಕೆಂಡ್ ಕಾಯಿರಿ.',
      ml: 'മെയിൻ ബ്രേക്കർ വേർതിരിച്ചു; റിലേ B2 റീസെറ്റ് ചെയ്യുന്നതിനുമുമ്പ് 30 സെക്കൻഡ് കാത്തിരിക്കുക.',
    },
    backdropAccent: '#F59E0B',
    lensTint: 'rgba(245, 158, 11, 0.14)',
    detectedObjects: [
      { object_id: 'obj_1', label: 'control_panel', confidence: 0.94, bbox: [0.06, 0.13, 0.88, 0.68] },
      { object_id: 'obj_2', label: 'safety_warning_zone', confidence: 0.91, bbox: [0.09, 0.19, 0.82, 0.38] },
    ],
    anchors: [
      {
        anchor_id: 'anc_01',
        bbox: [0.09, 0.22, 0.82, 0.36],
        source_text: 'CAUTION: 415V 3-PHASE MAIN BREAKER · ISOLATE LOCKOUT',
        translations: {
          en: 'Caution: 415V 3-phase main breaker · isolate lockout before service',
          hi: 'सावधानी: 415V 3-फ़ेज़ मेन ब्रेकर · लॉकआउट अलग करें',
          gu: 'સાવચેતી: 415V 3-ફેઝ મેઈન બ્રેકર · લોકઆઉટ અલગ કરો',
          ta: 'எச்சரிக்கை: 415V 3-கட்ட பிரேக்கர் · லாக்அவுட் செய்யவும்',
          te: 'జాగ్రత్త: 415V 3-ఫేజ్ మెయిన్ బ్రೇಕర్ · లాకౌట్ వేరు చేయండి',
          mr: 'सावधान: 415V 3-फेज मेन ब्रेकर · लॉकआउट वेगळे करा',
          bn: 'সতর্কতা: 415V 3-ফেজ মেইন ব্রেকার · লকআউট আলাদা করুন',
          kn: 'ಎಚ್ಚರಿಕೆ: 415V 3-ಫೇಸ್ ಮೇನ್ ಬ್ರೇಕರ್ · ಲಾಕ್‌ಔಟ್ ಬೇರ್ಪಡಿಸಿ',
          ml: 'മുന്നറിയിപ്പ്: 415V 3-ഫേസ് മെയിൻ ബ്രേക്കർ · ലോക്കൗട്ട് വേർതിരിക്കുക',
        },
        z_depth_m: 1.25,
      },
      {
        anchor_id: 'anc_02',
        bbox: [0.09, 0.44, 0.64, 0.57],
        source_text: 'VALVE PRESSURE: 4.8 BAR (SAFE < 5.5)',
        translations: {
          en: 'Valve pressure: 4.8 BAR (within safe limit < 5.5)',
          hi: 'वाल्व दबाव: 4.8 BAR (सुरक्षित < 5.5)',
          gu: 'વાલ્વ દબાણ: 4.8 BAR (સુરક્ષિત < 5.5)',
          ta: 'வால்வு அழுத்தம்: 4.8 BAR (பாதுகாப்பு < 5.5)',
          te: 'వాల్వ్ ఒత్తిడి: 4.8 BAR (సురక్షితం < 5.5)',
          mr: 'व्हॉल्व्ह दाब: 4.8 BAR (सुरक्षित < 5.5)',
          bn: 'ভালভ চাপ: 4.8 BAR (নিরাপদ < 5.5)',
        },
        z_depth_m: 1.48,
      },
    ],
  },
  {
    id: 'medical_opd',
    shortLabel: 'Hospital OPD',
    badge: 'HEALTHCARE · 0 B DPDP',
    title: 'Hands-Free Hospital OPD & Surgical Rounds',
    subtitle:
      'Projects live subtitles across regional patient dialects while masking Aadhaar/phone numbers BEFORE scanning Rx slips & medication bottles in the doctor’s FOV.',
    defaultLang: 'ta',
    hometownHint: 'Madurai',
    quickQuestion: 'Read dosage & expiry',
    subtitleTurnSample: 'Take Paracetamol 650 mg twice daily after meals for three days.',
    spokenIndicSourceForEn: {
      langTag: 'Tamil · Auto-LID',
      text: 'மூன்று நாட்களுக்கு உணவுக்குப் பிறகு தினமும் இருமுறை பாராசிட்டமால் 650 மி.கி சாப்பிடுங்கள்.',
    },
    subtitleTranslations: {
      en: 'Take Paracetamol 650 mg twice daily after meals for three days.',
      hi: 'तीन दिनों तक भोजन के बाद दिन में दो बार पैरासिटामोल 650 मिग्रा लें।',
      ta: 'மூன்று நாட்களுக்கு உணவுக்குப் பிறகு தினமும் இருமுறை பாராசிட்டமால் 650 மி.கி எடுக்கவும்.',
      te: 'మూడు రోజుల పాటు భోజనం తర్వాత రోజుకు రెండుసార్లు పారాసిటమాల్ 650 మి.గ్రా తీసుకోండి.',
      bn: 'তিন দিন খাবারের পর দিনে দুবার প্যারাসিটামল ৬৫০ মিগ্রা খান।',
      mr: 'तीन दिवस जेवणानंतर दिवसातून दोनदा पॅरासिटामॉल ६५० मिग्रॅ घ्या.',
      gu: 'ત્રણ દિવસ ભોજન પછી દિવસમાં બે વાર પેરાસિટામોલ 650 મિગ્રા લો.',
    },
    backdropAccent: '#10B981',
    lensTint: 'rgba(16, 185, 129, 0.14)',
    detectedObjects: [
      { object_id: 'obj_1', label: 'rx_label_region', confidence: 0.93, bbox: [0.08, 0.13, 0.88, 0.68] },
    ],
    anchors: [
      {
        anchor_id: 'anc_01',
        bbox: [0.1, 0.22, 0.8, 0.36],
        source_text: 'OPD WARD 4 · TAB PARACETAMOL 650 MG BD',
        translations: {
          en: 'OPD Ward 4 · Tab Paracetamol 650 mg twice daily',
          hi: 'ओपीडी वार्ड 4 · टैब पैरासिटामोल 650 मिलीग्राम दिन में दो बार',
          ta: 'OPD வார்டு 4 · பாராசிட்டமால் 650 மி.கி தினமும் இருமுறை',
          te: 'OPD వార్డు 4 · పారాసిటమాల్ 650 మి.గ్రా రోజుకు రెండుసార్లు',
          bn: 'OPD ওয়ার্ড 4 · প্যারাসিটামল ৬৫০ মিগ্রা দিনে দুবার',
          gu: 'OPD વોર્ડ 4 · પેરાસિટામોલ 650 મિગ્રા દિવસમાં બે વાર',
          mr: 'OPD वॉर्ड 4 · पॅरासिटामॉल 650 मिग्रॅ दिवसातून दोनदा',
        },
        z_depth_m: 1.12,
      },
      {
        anchor_id: 'anc_02',
        bbox: [0.1, 0.44, 0.76, 0.57],
        source_text: 'PATIENT HELPLINE: [REDACTED_PHONE] (DPDP SHIELD)',
        translations: {
          en: 'Patient helpline: [REDACTED_PHONE] (DPDP privacy mask)',
          hi: 'रोगी हेल्पलाइन: [REDACTED_PHONE] (DPDP सुरक्षा)',
          ta: 'நோயாளி உதவி எண்: [REDACTED_PHONE] (DPDP பாதுகாப்பு)',
          te: 'రోగి హెల్ప్‌లైన్: [REDACTED_PHONE] (DPDP రక్షణ)',
        },
        z_depth_m: 1.32,
      },
    ],
  },
  {
    id: 'railway_signage',
    shortLabel: 'Railway Sign',
    badge: 'WAYFINDING · 22 LANGS',
    title: 'Smart Railway, Airport & Highway Signage Translator',
    subtitle:
      'Translates station boards, toll gantries, and metro directions inline over real geometry into the traveler’s hometown script with spoken turn-by-turn cues.',
    defaultLang: 'te',
    hometownHint: 'Hyderabad',
    quickQuestion: 'Which platform?',
    subtitleTurnSample: 'Proceed to Platform 4 via the northern foot overbridge toward coach B3.',
    spokenIndicSourceForEn: {
      langTag: 'Telugu · Auto-LID',
      text: 'కోచ్ B3 కోసం ఉత్తర ఫుట్ ఓవర్‌బ్రిడ్జ్ మీదుగా ప్లాట్‌ఫారమ్ 4 కి వెళ్లండి.',
    },
    subtitleTranslations: {
      en: 'Proceed to Platform 4 via the northern foot overbridge toward coach B3.',
      hi: 'कोच B3 के लिए उत्तरी फुट ओवरब्रिज से प्लेटफ़ॉर्म 4 पर जाएं।',
      te: 'కోచ్ B3 వైపు ఉత్తర ఫుట్ ఓవర్‌బ్రిడ్జ్ మీదుగా ప్లాట్‌ఫారమ్ 4 కు వెళ్లండి.',
      ta: 'பெட்டி B3 நோக்கி வடக்கு நடைமேம்பாலம் வழியாக நடைமேடை 4 க்குச் செல்லவும்.',
      kn: 'ಬೋಗಿ B3 ಕಡೆಗೆ ಉತ್ತರ ಪಾದಚಾರಿ ಸೇತುವೆ ಮೂಲಕ ಪ್ಲಾಟ್‌ಫಾರ್ಮ್ 4 ಕ್ಕೆ ತೆರಳಿ.',
      mr: 'कोच B3 कडे उत्तर पादचारी पुलावरून प्लॅटफॉर्म 4 वर जा.',
    },
    backdropAccent: '#3B82F6',
    lensTint: 'rgba(59, 130, 246, 0.14)',
    detectedObjects: [
      { object_id: 'obj_1', label: 'station_signboard', confidence: 0.95, bbox: [0.08, 0.13, 0.88, 0.66] },
    ],
    anchors: [
      {
        anchor_id: 'anc_01',
        bbox: [0.1, 0.22, 0.84, 0.36],
        source_text: 'PLATFORM 4 · CHENNAI EXPRESS 12622 ON TIME',
        translations: {
          en: 'Platform 4 · Chennai Express 12622 on time',
          hi: 'प्लेटफ़ॉर्म 4 · चेन्नई एक्सप्रेस 12622 समय पर',
          te: 'ప్లాట్‌ఫారమ్ 4 · చెన్నై ఎక్స్‌ప్రెస్ 12622 సమయానికి వస్తోంది',
          ta: 'நடைமேடை 4 · சென்னை எக்ஸ்பிரஸ் 12622 சரியான நேரம்',
          kn: 'ಪ್ಲಾಟ್‌ಫಾರ್ಮ್ 4 · ಚೆನ್ನೈ ಎಕ್ಸ್‌ಪ್ರೆಸ್ 12622 ಸಮಯಕ್ಕೆ ಸರಿಯಾಗಿ',
        },
        z_depth_m: 2.1,
      },
      {
        anchor_id: 'anc_02',
        bbox: [0.1, 0.44, 0.72, 0.56],
        source_text: 'EXIT → METRO SHUTTLE & BUS BAY GATE 2',
        translations: {
          en: 'Exit → Metro shuttle and bus bay gate 2',
          hi: 'निकास → मेट्रो शटल और बस बे गेट 2',
          te: 'నిష్క్రమణ → మెట్రో షటిల్ & బస్ బే గేట్ 2',
          ta: 'வெளியேறும் வழி → மெட்ரோ ஷட்டில் & பேருந்து வாயில் 2',
        },
        z_depth_m: 2.35,
      },
    ],
  },
  {
    id: 'retail_accessibility',
    shortLabel: 'Medicine Strip',
    badge: 'ACCESSIBILITY · RPWD VOICE',
    title: 'Live Counter, Medicine Strip & Expiry Inspector',
    subtitle:
      'Instant edge OCR + MRP/expiry verification + 24 kHz voice read-aloud built for low-vision citizens, pharmacies, and village banking counters.',
    defaultLang: 'hi',
    hometownHint: 'Kanpur',
    quickQuestion: 'Read dosage & expiry',
    subtitleTurnSample: 'Amoxicillin 500 mg strip costs 148 rupees and expires November 2027.',
    spokenIndicSourceForEn: {
      langTag: 'Hindi · Auto-LID',
      text: 'एमोक्सिसिलिन 500 मिग्रा स्ट्रिप 148 रुपये की है और नवंबर 2027 में समाप्त होती है।',
    },
    subtitleTranslations: {
      en: 'Amoxicillin 500 mg strip costs 148 rupees and expires November 2027.',
      hi: 'एमोक्सिसिलिन 500 मिग्रा स्ट्रिप की कीमत 148 रुपये है और समाप्ति नवंबर 2027 है।',
      ta: 'அமாக்சிசிலின் 500 மி.கி அட்டை ₹148 மற்றும் காலாவதி நவம்பர் 2027.',
      bn: 'অ্যামোক্সিসিলিন ৫০০ মিগ্রা স্ট্রিপের দাম ১৪৮ টাকা এবং মেয়াদ নভেম্বর ২০২৭।',
      mr: 'अॅमॉक्सिसिलिन 500 मिग्रॅ स्ट्रिपची किंमत ₹148 असून मुदत नोव्हेंबर 2027 आहे.',
    },
    backdropAccent: '#F26419',
    lensTint: 'rgba(242, 100, 25, 0.14)',
    detectedObjects: [
      { object_id: 'obj_1', label: 'price_expiry_band', confidence: 0.92, bbox: [0.09, 0.14, 0.86, 0.64] },
    ],
    anchors: [
      {
        anchor_id: 'anc_01',
        bbox: [0.11, 0.22, 0.82, 0.36],
        source_text: 'AMOXICILLIN 500 MG · MRP RS 148.00 · EXP 11/2027',
        translations: {
          en: 'Amoxicillin 500 mg · MRP Rs 148.00 · Expiry Nov 2027',
          hi: 'एमोक्सिसिलिन 500 MG · MRP ₹148.00 · समाप्ति 11/2027',
          ta: 'அமாக்சிசிலின் 500 MG · MRP ₹148.00 · காலாவதி 11/2027',
          bn: 'অ্যামোক্সিসিলিন 500 MG · MRP ₹148.00 · মেয়াদ 11/2027',
        },
        z_depth_m: 0.78,
      },
      {
        anchor_id: 'anc_02',
        bbox: [0.11, 0.44, 0.74, 0.56],
        source_text: 'DOSAGE: ONE CAPSULE AFTER DINNER · SCHEDULE H',
        translations: {
          en: 'Dosage: One capsule after dinner · Schedule H',
          hi: 'खुराक: रात के खाने के बाद एक कैप्सूल · शेड्यूल H',
          ta: 'அளவு: இரவு உணவிற்குப் பிறகு ஒரு காப்ஸ்யூல்',
        },
        z_depth_m: 0.84,
      },
    ],
  },
  {
    id: 'logistics_warehouse',
    shortLabel: 'GST Logistics',
    badge: 'WAREHOUSE · GSTIN CHECK',
    title: 'Wearable AI Agent Mesh for Field Logistics',
    subtitle:
      'Hands-free GST invoice & lorry receipt (LR) verification with automatic Mod-36 GSTIN validation and regional voice dispatch confirmation.',
    defaultLang: 'mr',
    hometownHint: 'Pune',
    quickQuestion: 'Check GSTIN & dispatch bay',
    subtitleTurnSample: 'Supplier GSTIN verified; move pallet 88412 to Pune dispatch bay B7.',
    spokenIndicSourceForEn: {
      langTag: 'Marathi · Auto-LID',
      text: 'पुरवठादार GSTIN तपासले आहे; पॅलेट 88412 पुणे रवानगी बे B7 वर हलवा.',
    },
    subtitleTranslations: {
      en: 'Supplier GSTIN verified; move pallet 88412 to Pune dispatch bay B7.',
      hi: 'आपूर्तिकर्ता GSTIN सत्यापित; पैलेट 88412 को पुणे डिस्पैच बे B7 पर भेजें।',
      mr: 'पुरवठादार GSTIN पडताळले; पॅलेट 88412 पुणे रवानगी बे B7 कडे न्या.',
      ta: 'சப்ளையர் GSTIN சரிபார்க்கப்பட்டது; பேலட் 88412 புனே பே B7 க்கு நகர்த்தவும்.',
    },
    backdropAccent: '#8B5CF6',
    lensTint: 'rgba(139, 92, 246, 0.14)',
    detectedObjects: [
      { object_id: 'obj_1', label: 'waybill_barcode_zone', confidence: 0.93, bbox: [0.08, 0.13, 0.88, 0.66] },
    ],
    anchors: [
      {
        anchor_id: 'anc_01',
        bbox: [0.1, 0.22, 0.84, 0.36],
        source_text: 'GSTIN 27AAACM1234F1Z5 · LR NO MUM-88412 · BAY B7',
        translations: {
          en: 'GSTIN 27AAACM1234F1Z5 verified · LR MUM-88412 · Dispatch Bay B7',
          hi: 'GSTIN 27AAACM1234F1Z5 · LR सं MUM-88412 · बे B7',
          mr: 'GSTIN 27AAACM1234F1Z5 · LR क्र MUM-88412 · बे B7',
          ta: 'GSTIN 27AAACM1234F1Z5 · LR எண் MUM-88412 · பே B7',
        },
        z_depth_m: 1.05,
      },
      {
        anchor_id: 'anc_02',
        bbox: [0.1, 0.44, 0.72, 0.56],
        source_text: 'SKU COLD-CHAIN-40 · PUNE HUB DISPATCH 18:00',
        translations: {
          en: 'SKU COLD-CHAIN-40 · Pune Hub Dispatch 18:00',
          hi: 'SKU कोल्ड-चेन-40 · पुणे हब डिस्पैच 18:00',
          mr: 'SKU कोल्ड-चेन-40 · पुणे हब रवानगी 18:00',
        },
        z_depth_m: 1.18,
      },
    ],
  },
  {
    id: 'conference_captions',
    shortLabel: 'Conference',
    badge: 'BRIDGE ROOM · 8 SPEAKERS',
    title: 'Multilingual Diplomatic & Conference Glass Captioning',
    subtitle:
      'Pairs Smart AI Frame with VaaniSetu QR Bridge Rooms (VS-XXXX) to render speaker-diarized live HUD subtitles for up to 8 speakers with O(1) language dedup.',
    defaultLang: 'hi',
    hometownHint: 'New Delhi',
    quickQuestion: 'Summarize action items',
    subtitleTurnSample: 'Ministry delegates approved open-weights sovereign edge deployment for Q3.',
    spokenIndicSourceForEn: {
      langTag: 'Hindi · Auto-LID',
      text: 'मंत्रालय के प्रतिनिधियों ने तीसरी तिमाही के लिए स्वदेशी एज परिनियोजन को स्वीकृति दी है।',
    },
    subtitleTranslations: {
      en: 'Ministry delegates approved open-weights sovereign edge deployment for Q3.',
      hi: 'मंत्रालय के प्रतिनिधियों ने तीसरी तिमाही के लिए ओपन-वेट्स एज परिनियोजन को मंजूरी दी।',
      ta: 'அமைச்சக பிரதிநிதிகள் Q3 க்கான திறந்த-எடை எட்ஜ் பயன்பாட்டை அங்கீகரித்தனர்.',
      bn: 'মন্ত্রণালয়ের প্রতিনিধিরা Q3-এর জন্য ওপেন-ওয়েট এজ ডিপ্লয়মেন্ট অনুমোদন করেছেন।',
    },
    backdropAccent: '#06B6D4',
    lensTint: 'rgba(6, 182, 212, 0.14)',
    detectedObjects: [
      { object_id: 'obj_1', label: 'conference_podium_hud', confidence: 0.9, bbox: [0.1, 0.14, 0.85, 0.62] },
    ],
    anchors: [
      {
        anchor_id: 'anc_01',
        bbox: [0.12, 0.22, 0.82, 0.36],
        source_text: 'PLENARY SESSION B · BRIDGE ROOM VS-K9CN LIVE',
        translations: {
          en: 'Plenary Session B · Bridge Room VS-K9CN Live',
          hi: 'पूर्ण सत्र B · ब्रिज रूम VS-K9CN लाइव',
          ta: 'பொது அமர்வு B · பிரிட்ஜ் அறை VS-K9CN நேரலை',
          bn: 'প্লেনারি সেশন B · ব্রিজ রুম VS-K9CN লাইভ',
        },
        z_depth_m: 2.6,
      },
      {
        anchor_id: 'anc_02',
        bbox: [0.12, 0.44, 0.78, 0.56],
        source_text: 'DELEGATE CHANNEL · 22 SCHEDULED LANGUAGES ACTIVE',
        translations: {
          en: 'Delegate Channel · 22 scheduled Indian languages active',
          hi: 'प्रतिनिधि चैनल · 22 अनुसूचित भाषाएँ सक्रिय',
          ta: 'பிரதிநிதி அலைவரிசை · 22 இந்திய மொழிகள் செயல்பாட்டில்',
        },
        z_depth_m: 2.8,
      },
    ],
  },
];

export function resolveScenarioAnchorTranslation(
  anchor: PreviewAnchorItem,
  targetLang: string,
  langMeta: LanguageMeta,
): string {
  const code = targetLang.trim().toLowerCase();
  if (anchor.translations[code]) return anchor.translations[code] as string;
  if (code === 'en') return anchor.source_text;
  return `${formatLanguageDisplayName(langMeta)}: ${anchor.source_text}`;
}

export function resolveScenarioSubtitlePair(
  scenario: SmartFrameScenarioSpec,
  targetLang: string,
  langMeta: LanguageMeta,
): { sourceLangLabel: string; sourceText: string; translatedText: string } {
  const code = targetLang.trim().toLowerCase();
  if (code === 'en') {
    return {
      sourceLangLabel: scenario.spokenIndicSourceForEn.langTag,
      sourceText: scenario.spokenIndicSourceForEn.text,
      translatedText: scenario.subtitleTranslations.en || scenario.subtitleTurnSample,
    };
  }
  const translatedText =
    scenario.subtitleTranslations[code] ||
    `${formatLanguageDisplayName(langMeta)}: ${scenario.subtitleTurnSample}`;
  return {
    sourceLangLabel: 'English · Auto-LID',
    sourceText: scenario.subtitleTurnSample,
    translatedText,
  };
}

export function getSmartFrameScenario(id: string): SmartFrameScenarioSpec {
  return SMART_FRAME_SCENARIOS.find((s) => s.id === id) ?? SMART_FRAME_SCENARIOS[0];
}

export function drawScenarioCanvas(
  canvas: HTMLCanvasElement,
  scenario: SmartFrameScenarioSpec,
  overrideSourceLines?: string[],
): void {
  const ctx = canvas.getContext?.('2d');
  if (
    !ctx ||
    typeof ctx.fillRect !== 'function' ||
    typeof ctx.createRadialGradient !== 'function' ||
    typeof ctx.fillText !== 'function'
  ) {
    return;
  }

  const w = canvas.width;
  const h = canvas.height;
  ctx.fillStyle = '#091122';
  ctx.fillRect(0, 0, w, h);

  const grad = ctx.createRadialGradient(w * 0.5, h * 0.44, 30, w * 0.5, h * 0.44, w * 0.72);
  grad.addColorStop(0, scenario.lensTint || 'rgba(30, 58, 138, 0.28)');
  grad.addColorStop(1, 'rgba(7, 13, 27, 0.96)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, w, h);

  ctx.strokeStyle = 'rgba(148, 163, 184, 0.11)';
  ctx.lineWidth = 1;
  for (let gx = 48; gx < w; gx += 64) {
    ctx.beginPath();
    ctx.moveTo(gx, 0);
    ctx.lineTo(gx, h);
    ctx.stroke();
  }
  for (let gy = 48; gy < h; gy += 64) {
    ctx.beginPath();
    ctx.moveTo(0, gy);
    ctx.lineTo(w, gy);
    ctx.stroke();
  }

  const cardX = Math.round(w * 0.08);
  const cardY = Math.round(h * 0.14);
  const cardW = Math.round(w * 0.80);
  const cardH = Math.round(h * 0.52);
  ctx.fillStyle = '#13203b';
  ctx.fillRect(cardX, cardY, cardW, cardH);
  ctx.strokeStyle = scenario.backdropAccent;
  ctx.lineWidth = 2.5;
  ctx.strokeRect(cardX, cardY, cardW, cardH);

  ctx.fillStyle = '#f8fafc';
  ctx.font = 'bold 20px "Plus Jakarta Sans", Arial, sans-serif';
  scenario.anchors.forEach((anc, idx) => {
    const ty = Math.round(h * anc.bbox[1]) + 28 + idx * 4;
    const tx = Math.round(w * anc.bbox[0]) + 18;
    const lineText = overrideSourceLines?.[idx] ?? anc.source_text;
    ctx.fillText(lineText, tx, ty, cardW - 36);
  });

  ctx.fillStyle = '#94a3b8';
  ctx.font = '600 13px "JetBrains Mono", monospace';
  ctx.fillText(`QMN SMART AI FRAME POV · ${scenario.badge}`, cardX + 18, cardY + cardH - 18);
}
