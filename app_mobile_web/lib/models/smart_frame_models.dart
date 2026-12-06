/// Pure domain models, 6 scenarios, 3 pillars & bilingual grounding datasets for Smart AI Frame™.
class SmartFrameQuickChip {
  const SmartFrameQuickChip({
    required this.label,
    required this.question,
    required this.previewReply,
  });

  final String label;
  final String question;
  final String previewReply;
}

class SmartFrameAnchorData {
  const SmartFrameAnchorData({
    required this.anchorId,
    required this.sourceText,
    required this.indicSourceForEn,
    required this.translations,
    required this.zDepthMeters,
  });

  final String anchorId;
  final String sourceText;
  final String indicSourceForEn;
  final Map<String, String> translations;
  final double zDepthMeters;

  String resolveTarget(String langCode, String langDisplay) {
    final code = langCode.trim().toLowerCase();
    final direct = translations[code];
    if (direct != null && direct.trim().isNotEmpty) return direct;
    if (code == 'en') return translations['en'] ?? sourceText;
    return '$langDisplay: $sourceText';
  }
}

class SmartFrameScenarioSpec {
  const SmartFrameScenarioSpec({
    required this.id,
    required this.shortLabel,
    required this.badge,
    required this.title,
    required this.defaultLang,
    required this.contextualInsight,
    required this.subtitleEn,
    required this.spokenIndicSourceLabel,
    required this.spokenIndicSourceText,
    required this.subtitleTranslations,
    required this.detectedObjectLabel,
    required this.anchors,
    required this.quickChips,
  });

  final String id;
  final String shortLabel;
  final String badge;
  final String title;
  final String defaultLang;
  final String contextualInsight;
  final String subtitleEn;
  final String spokenIndicSourceLabel;
  final String spokenIndicSourceText;
  final Map<String, String> subtitleTranslations;
  final String detectedObjectLabel;
  final List<SmartFrameAnchorData> anchors;
  final List<SmartFrameQuickChip> quickChips;

  ({String sourceLabel, String sourceText, String translatedText}) resolveSubtitlePair(
    String langCode,
    String langDisplay,
  ) {
    final code = langCode.trim().toLowerCase();
    if (code == 'en') {
      return (
        sourceLabel: spokenIndicSourceLabel,
        sourceText: spokenIndicSourceText,
        translatedText: subtitleTranslations['en'] ?? subtitleEn,
      );
    }
    return (
      sourceLabel: 'English · Auto-LID',
      sourceText: subtitleEn,
      translatedText: subtitleTranslations[code] ?? '$langDisplay: $subtitleEn',
    );
  }
}

const List<SmartFrameScenarioSpec> kSmartFrameScenarios = <SmartFrameScenarioSpec>[
  SmartFrameScenarioSpec(
    id: 'industrial',
    shortLabel: 'Industrial',
    badge: 'INDUSTRIAL · SAFETY SOP',
    title: 'Industrial Maintenance & Safety Copilot',
    defaultLang: 'gu',
    contextualInsight:
        'Safety Summary: Isolate 415V lockout before service; valve pressure 4.8 BAR is within the safe < 5.5 limit.',
    subtitleEn: 'Main breaker isolated; wait thirty seconds before resetting relay B2.',
    spokenIndicSourceLabel: 'Hindi · Auto-LID',
    spokenIndicSourceText:
        'मेन ब्रेकर बंद कर दिया गया है; रिले B2 रीसेट करने से पहले तीस सेकंड रुकें।',
    subtitleTranslations: <String, String>{
      'en': 'Main breaker isolated; wait thirty seconds before resetting relay B2.',
      'hi': 'मेन ब्रेकर अलग है; रिले B2 रीसेट करने से पहले तीस सेकंड रुकें।',
      'gu': 'મેઇન બ્રેકર અલગ છે; રિલે B2 રીસેટ કરતાં પહેલાં ત્રીસ સેકન્ડ રાહ જુઓ.',
      'ta': 'பிரதான பிரேக்கர் பிரிக்கப்பட்டது; ரிலே B2 மீட்டமைக்க 30 வினாடிகள் காத்திருக்கவும்.',
      'te': 'మెయిన్ బ్రేకర్ వేరు చేయబడింది; రిలే B2 రీసెట్ చేసే ముందు 30 సెకన్లు వేచి ఉండండి.',
    },
    detectedObjectLabel: 'control panel · 94%',
    anchors: <SmartFrameAnchorData>[
      SmartFrameAnchorData(
        anchorId: 'anc_01',
        sourceText: 'CAUTION: 415V 3-PHASE MAIN BREAKER · ISOLATE LOCKOUT',
        indicSourceForEn: 'सावधानी: 415V 3-फ़ेज़ मेन ब्रेकर · लॉकआउट अलग करें',
        translations: <String, String>{
          'en': 'Caution: 415V 3-phase main breaker · isolate lockout before service',
          'hi': 'सावधानी: 415V 3-फ़ेज़ मेन ब्रेकर · लॉकआउट अलग करें',
          'gu': 'સાવચેતી: 415V 3-ફેઝ મેઈન બ્રેકર · લોકઆઉટ અલગ કરો',
          'ta': 'எச்சரிக்கை: 415V 3-கட்ட பிரேக்கர் · லாக்அவுட் செய்யவும்',
        },
        zDepthMeters: 1.25,
      ),
      SmartFrameAnchorData(
        anchorId: 'anc_02',
        sourceText: 'VALVE PRESSURE: 4.8 BAR (SAFE < 5.5)',
        indicSourceForEn: 'वाल्व दबाव: 4.8 BAR (सुरक्षित < 5.5)',
        translations: <String, String>{
          'en': 'Valve pressure: 4.8 BAR (within safe limit < 5.5)',
          'hi': 'वाल्व दबाव: 4.8 BAR (सुरक्षित < 5.5)',
          'gu': 'વાલ્વ દબાણ: 4.8 BAR (સુરક્ષિત < 5.5)',
          'ta': 'வால்வு அழுத்தம்: 4.8 BAR (பாதுகாப்பு < 5.5)',
        },
        zDepthMeters: 1.48,
      ),
    ],
    quickChips: <SmartFrameQuickChip>[
      SmartFrameQuickChip(
        label: 'Is this panel safe?',
        question: 'Is this 415V panel safe to reset right now?',
        previewReply:
            'Wait 30 seconds after lockout isolation before touching relay B2 on the 415V panel.',
      ),
      SmartFrameQuickChip(
        label: 'Is 4.8 BAR normal?',
        question: 'Is valve pressure 4.8 BAR within safe limits?',
        previewReply: 'Yes — 4.8 BAR is safely below the 5.5 BAR ceiling threshold.',
      ),
      SmartFrameQuickChip(
        label: 'Lockout steps',
        question: 'What lockout steps apply before servicing?',
        previewReply: 'Confirm main 415V breaker off, verify zero voltage, tag relay B2, wait 30s.',
      ),
    ],
  ),
  SmartFrameScenarioSpec(
    id: 'medical_opd',
    shortLabel: 'Hospital OPD',
    badge: 'HEALTHCARE · 0 B DPDP',
    title: 'Hands-Free Hospital OPD & Surgical Rounds',
    defaultLang: 'ta',
    contextualInsight:
        'Clinical Grounding: OPD Ward 4 · Paracetamol 650 mg twice daily after meals; patient phone masked under DPDP.',
    subtitleEn: 'Take Paracetamol 650 mg twice daily after meals for three days.',
    spokenIndicSourceLabel: 'Tamil · Auto-LID',
    spokenIndicSourceText:
        'மூன்று நாட்களுக்கு உணவுக்குப் பிறகு தினமும் இருமுறை பாராசிட்டமால் 650 மி.கி சாப்பிடுங்கள்.',
    subtitleTranslations: <String, String>{
      'en': 'Take Paracetamol 650 mg twice daily after meals for three days.',
      'hi': 'तीन दिनों तक भोजन के बाद दिन में दो बार पैरासिटामोल 650 मिग्रा लें।',
      'ta': 'மூன்று நாட்களுக்கு உணவுக்குப் பிறகு தினமும் இருமுறை பாராசிட்டமால் 650 மி.கி எடுக்கவும்.',
    },
    detectedObjectLabel: 'rx label region · 93%',
    anchors: <SmartFrameAnchorData>[
      SmartFrameAnchorData(
        anchorId: 'anc_01',
        sourceText: 'OPD WARD 4 · TAB PARACETAMOL 650 MG BD',
        indicSourceForEn: 'ओपीडी वार्ड 4 · पैरासिटामोल 650 मिग्रा दिन में दो बार',
        translations: <String, String>{
          'en': 'OPD Ward 4 · Tab Paracetamol 650 mg twice daily',
          'hi': 'ओपीडी वार्ड 4 · टैब पैरासिटामोल 650 मिलीग्राम दिन में दो बार',
          'ta': 'OPD வார்டு 4 · பாராசிட்டமால் 650 மி.கி தினமும் இருமுறை',
        },
        zDepthMeters: 1.12,
      ),
      SmartFrameAnchorData(
        anchorId: 'anc_02',
        sourceText: 'PATIENT HELPLINE: [REDACTED_PHONE] (DPDP SHIELD)',
        indicSourceForEn: 'रोगी हेल्पलाइन: [REDACTED_PHONE] (DPDP सुरक्षा)',
        translations: <String, String>{
          'en': 'Patient helpline: [REDACTED_PHONE] (DPDP privacy mask)',
          'hi': 'रोगी हेल्पलाइन: [REDACTED_PHONE] (DPDP सुरक्षा)',
          'ta': 'நோயாளி உதவி எண்: [REDACTED_PHONE] (DPDP பாதுகாப்பு)',
        },
        zDepthMeters: 1.32,
      ),
    ],
    quickChips: <SmartFrameQuickChip>[
      SmartFrameQuickChip(
        label: 'Read dosage & expiry',
        question: 'What tablet dosage and schedule is shown?',
        previewReply: 'Take Tab Paracetamol 650 mg twice daily (BD) after meals at OPD Ward 4.',
      ),
      SmartFrameQuickChip(
        label: 'Any allergy risk?',
        question: 'Should hepatic or paracetamol allergy checks run first?',
        previewReply: 'Confirm patient has no paracetamol sensitivity before dispensing 650 mg BD.',
      ),
      SmartFrameQuickChip(
        label: 'PII shielded?',
        question: 'Was sensitive patient contact data redacted on frame?',
        previewReply: 'Yes — phone numbers are masked as [REDACTED_PHONE] in RAM with 0 B saved.',
      ),
    ],
  ),
  SmartFrameScenarioSpec(
    id: 'railway_signage',
    shortLabel: 'Railway Sign',
    badge: 'WAYFINDING · 22 LANGS',
    title: 'Smart Railway & Metro Signage Translator',
    defaultLang: 'te',
    contextualInsight:
        'Wayfinding Cue: Chennai Express 12622 on time at Platform 4; follow Exit Gate 2 for Metro Shuttle.',
    subtitleEn: 'Proceed to Platform 4 via the northern foot overbridge toward coach B3.',
    spokenIndicSourceLabel: 'Telugu · Auto-LID',
    spokenIndicSourceText:
        'కోచ్ B3 కోసం ఉత్తర ఫుట్ ఓవర్‌బ్రిడ్జ్ మీదుగా ప్లాట్‌ఫారమ్ 4 కి వెళ్లండి.',
    subtitleTranslations: <String, String>{
      'en': 'Proceed to Platform 4 via the northern foot overbridge toward coach B3.',
      'hi': 'कोच B3 के लिए उत्तरी फुट ओवरब्रिज से प्लेटफ़ॉर्म 4 पर जाएं।',
      'te': 'కోచ్ B3 వైపు ఉత్తర ఫుట్ ఓవర్‌బ్రిడ్జ్ మీదుగా ప్లాట్‌ఫారమ్ 4 కు వెళ్లండి.',
      'ta': 'பெட்டி B3 நோக்கி வடக்கு நடைமேம்பாலம் வழியாக நடைமேடை 4 க்குச் செல்லவும்.',
    },
    detectedObjectLabel: 'station signboard · 95%',
    anchors: <SmartFrameAnchorData>[
      SmartFrameAnchorData(
        anchorId: 'anc_01',
        sourceText: 'PLATFORM 4 · CHENNAI EXPRESS 12622 ON TIME',
        indicSourceForEn: 'ప్లాట్‌ఫారమ్ 4 · చెన్నై ఎక్స్‌ప్రెస్ 12622 సమయానికి వస్తోంది',
        translations: <String, String>{
          'en': 'Platform 4 · Chennai Express 12622 on time',
          'hi': 'प्लेटफ़ॉर्म 4 · चेन्नई एक्सप्रेस 12622 समय पर',
          'te': 'ప్లాట్‌ఫారమ్ 4 · చెన్నై ఎక్స్‌ప్రెస్ 12622 సమయానికి వస్తోంది',
        },
        zDepthMeters: 2.1,
      ),
      SmartFrameAnchorData(
        anchorId: 'anc_02',
        sourceText: 'EXIT → METRO SHUTTLE & BUS BAY GATE 2',
        indicSourceForEn: 'నిష్క్రమణ → మెట్రో షటిల్ & బస్ బే గేట్ 2',
        translations: <String, String>{
          'en': 'Exit → Metro shuttle and bus bay gate 2',
          'hi': 'निकास → मेट्रो शटल और बस बे गेट 2',
          'te': 'నిష్క్రమణ → మెట్రో షటిల్ & బస్ బే గేట్ 2',
        },
        zDepthMeters: 2.35,
      ),
    ],
    quickChips: <SmartFrameQuickChip>[
      SmartFrameQuickChip(
        label: 'Which platform?',
        question: 'Which platform is Chennai Express 12622 arriving on?',
        previewReply: 'Chennai Express 12622 is scheduled on time at Platform 4 via foot overbridge.',
      ),
      SmartFrameQuickChip(
        label: 'Train timing?',
        question: 'Is Express 12622 delayed or on schedule?',
        previewReply: 'Station board confirms 12622 Chennai Express is running ON TIME.',
      ),
      SmartFrameQuickChip(
        label: 'Translate notice',
        question: 'Translate the exit shuttle direction board.',
        previewReply: 'Exit toward Gate 2 connects directly to Metro Shuttle and Bus Bay.',
      ),
    ],
  ),
  SmartFrameScenarioSpec(
    id: 'retail_accessibility',
    shortLabel: 'Medicine Strip',
    badge: 'ACCESSIBILITY · RPWD VOICE',
    title: 'Live Counter, Medicine Strip & Expiry Inspector',
    defaultLang: 'hi',
    contextualInsight:
        'Medication Check: Amoxicillin 500 mg (Schedule H), 1 capsule after dinner; MRP Rs 148, valid Nov 2027.',
    subtitleEn: 'Amoxicillin 500 mg strip costs 148 rupees and expires November 2027.',
    spokenIndicSourceLabel: 'Hindi · Auto-LID',
    spokenIndicSourceText:
        'एमोक्सिसिलिन 500 मिग्रा स्ट्रिप 148 रुपये की है और नवंबर 2027 में समाप्त होती है।',
    subtitleTranslations: <String, String>{
      'en': 'Amoxicillin 500 mg strip costs 148 rupees and expires November 2027.',
      'hi': 'एमोक्सिसिलिन 500 मिग्रा स्ट्रिप की कीमत 148 रुपये है और समाप्ति नवंबर 2027 है।',
      'ta': 'அமாக்சிசிலின் 500 மி.கி அட்டை ₹148 மற்றும் காலாவதி நவம்பர் 2027.',
    },
    detectedObjectLabel: 'price expiry band · 92%',
    anchors: <SmartFrameAnchorData>[
      SmartFrameAnchorData(
        anchorId: 'anc_01',
        sourceText: 'AMOXICILLIN 500 MG · MRP RS 148.00 · EXP 11/2027',
        indicSourceForEn: 'एमोक्सिसिलिन 500 मिग्रा · कीमत ₹148.00 · समाप्ति 11/2027',
        translations: <String, String>{
          'en': 'Amoxicillin 500 mg · MRP Rs 148.00 · Expiry Nov 2027',
          'hi': 'एमोक्सिसिलिन 500 MG · MRP ₹148.00 · समाप्ति 11/2027',
          'ta': 'அமாக்சிசிலின் 500 MG · MRP ₹148.00 · காலாவதி 11/2027',
        },
        zDepthMeters: 0.78,
      ),
      SmartFrameAnchorData(
        anchorId: 'anc_02',
        sourceText: 'DOSAGE: ONE CAPSULE AFTER DINNER · SCHEDULE H',
        indicSourceForEn: 'खुराक: रात के खाने के बाद एक कैप्सूल · शेड्यूल H',
        translations: <String, String>{
          'en': 'Dosage: One capsule after dinner · Schedule H',
          'hi': 'खुराक: रात के खाने के बाद एक कैप्सूल · शेड्यूल H',
        },
        zDepthMeters: 0.84,
      ),
    ],
    quickChips: <SmartFrameQuickChip>[
      SmartFrameQuickChip(
        label: 'Read dosage & expiry',
        question: 'Read capsule strength, dosage, MRP and expiry.',
        previewReply: 'Amoxicillin 500 mg: 1 capsule after dinner. MRP Rs 148, expires Nov 2027.',
      ),
      SmartFrameQuickChip(
        label: 'When does it expire?',
        question: 'Is the strip within expiry period?',
        previewReply: 'Valid through November 2027 (EXP 11/2027).',
      ),
      SmartFrameQuickChip(
        label: 'Price check?',
        question: 'What is the printed MRP ceiling?',
        previewReply: 'Printed Maximum Retail Price is Rs 148.00 inclusive of taxes.',
      ),
    ],
  ),
  SmartFrameScenarioSpec(
    id: 'logistics_warehouse',
    shortLabel: 'GST Logistics',
    badge: 'WAREHOUSE · GSTIN CHECK',
    title: 'Wearable AI Agent Mesh for Field Logistics',
    defaultLang: 'mr',
    contextualInsight:
        'Dispatch Verified: Supplier GSTIN 27AAACM1234F1Z5 valid · Route COLD-CHAIN-40 to Pune Bay B7 by 18:00.',
    subtitleEn: 'Supplier GSTIN verified; move pallet 88412 to Pune dispatch bay B7.',
    spokenIndicSourceLabel: 'Marathi · Auto-LID',
    spokenIndicSourceText:
        'पुरवठादार GSTIN तपासले आहे; पॅलेट 88412 पुणे रवानगी बे B7 वर हलवा.',
    subtitleTranslations: <String, String>{
      'en': 'Supplier GSTIN verified; move pallet 88412 to Pune dispatch bay B7.',
      'hi': 'आपूर्तिकर्ता GSTIN सत्यापित; पैलेट 88412 को पुणे डिस्पैच बे B7 पर भेजें।',
      'mr': 'पुरवठादार GSTIN पडताळले; पॅलेट 88412 पुणे रवानगी बे B7 कडे न्या.',
    },
    detectedObjectLabel: 'waybill barcode · 93%',
    anchors: <SmartFrameAnchorData>[
      SmartFrameAnchorData(
        anchorId: 'anc_01',
        sourceText: 'GSTIN 27AAACM1234F1Z5 · LR NO MUM-88412 · BAY B7',
        indicSourceForEn: 'GSTIN 27AAACM1234F1Z5 सत्यापित · LR MUM-88412 · बे B7',
        translations: <String, String>{
          'en': 'GSTIN 27AAACM1234F1Z5 verified · LR MUM-88412 · Dispatch Bay B7',
          'hi': 'GSTIN 27AAACM1234F1Z5 · LR सं MUM-88412 · बे B7',
          'mr': 'GSTIN 27AAACM1234F1Z5 · LR क्र MUM-88412 · बे B7',
        },
        zDepthMeters: 1.05,
      ),
      SmartFrameAnchorData(
        anchorId: 'anc_02',
        sourceText: 'SKU COLD-CHAIN-40 · PUNE HUB DISPATCH 18:00',
        indicSourceForEn: 'SKU कोल्ड-चेन-40 · पुणे हब डिस्पैच 18:00',
        translations: <String, String>{
          'en': 'SKU COLD-CHAIN-40 · Pune Hub Dispatch 18:00',
          'hi': 'SKU कोल्ड-चेन-40 · पुणे हब डिस्पैच 18:00',
        },
        zDepthMeters: 1.18,
      ),
    ],
    quickChips: <SmartFrameQuickChip>[
      SmartFrameQuickChip(
        label: 'Is GSTIN valid?',
        question: 'Verify the supplier GSTIN checksum.',
        previewReply: 'GSTIN 27AAACM1234F1Z5 passes Mod-36 checksum validation.',
      ),
      SmartFrameQuickChip(
        label: 'Which dispatch bay?',
        question: 'Which bay receives LR MUM-88412?',
        previewReply: 'Move COLD-CHAIN-40 pallet under LR MUM-88412 to Pune Bay B7.',
      ),
      SmartFrameQuickChip(
        label: 'Dispatch time?',
        question: 'When does Pune Hub dispatch close?',
        previewReply: 'Scheduled Pune Hub cold-chain cutoff is 18:00 IST.',
      ),
    ],
  ),
  SmartFrameScenarioSpec(
    id: 'conference_captions',
    shortLabel: 'Conference',
    badge: 'BRIDGE ROOM · 8 SPEAKERS',
    title: 'Multilingual Conference Glass Captioning',
    defaultLang: 'hi',
    contextualInsight:
        'Bridge Live: Plenary Session B synced on Room VS-K9CN across all 22 scheduled Indian languages.',
    subtitleEn: 'Ministry delegates approved open-weights sovereign edge deployment for Q3.',
    spokenIndicSourceLabel: 'Hindi · Auto-LID',
    spokenIndicSourceText:
        'मंत्रालय के प्रतिनिधियों ने तीसरी तिमाही के लिए स्वदेशी एज परिनियोजन को स्वीकृति दी है।',
    subtitleTranslations: <String, String>{
      'en': 'Ministry delegates approved open-weights sovereign edge deployment for Q3.',
      'hi': 'मंत्रालय के प्रतिनिधियों ने तीसरी तिमाही के लिए ओपन-वेट्स एज परिनियोजन को मंजूरी दी।',
    },
    detectedObjectLabel: 'conference podium · 90%',
    anchors: <SmartFrameAnchorData>[
      SmartFrameAnchorData(
        anchorId: 'anc_01',
        sourceText: 'PLENARY SESSION B · BRIDGE ROOM VS-K9CN LIVE',
        indicSourceForEn: 'पूर्ण सत्र B · ब्रिज रूम VS-K9CN लाइव',
        translations: <String, String>{
          'en': 'Plenary Session B · Bridge Room VS-K9CN Live',
          'hi': 'पूर्ण सत्र B · ब्रिज रूम VS-K9CN लाइव',
        },
        zDepthMeters: 2.6,
      ),
      SmartFrameAnchorData(
        anchorId: 'anc_02',
        sourceText: 'DELEGATE CHANNEL · 22 SCHEDULED LANGUAGES ACTIVE',
        indicSourceForEn: 'प्रतिनिधि चैनल · 22 भारतीय भाषाएँ सक्रिय',
        translations: <String, String>{
          'en': 'Delegate Channel · 22 scheduled Indian languages active',
          'hi': 'प्रतिनिधि चैनल · 22 अनुसूचित भाषाएँ सक्रिय',
        },
        zDepthMeters: 2.8,
      ),
    ],
    quickChips: <SmartFrameQuickChip>[
      SmartFrameQuickChip(
        label: 'Which bridge room?',
        question: 'Which Bridge Room code is active?',
        previewReply: 'Bridge Room VS-K9CN is live for Plenary Session B.',
      ),
      SmartFrameQuickChip(
        label: 'Active languages?',
        question: 'How many languages run simultaneously?',
        previewReply: 'All 22 scheduled Indian languages + English run concurrently with O(1) dedup.',
      ),
      SmartFrameQuickChip(
        label: 'Key resolution?',
        question: 'Summarize the resolution on stage.',
        previewReply: 'Delegates approved open-weights sovereign edge deployment for Q3.',
      ),
    ],
  ),
];

String cleanLanguageDisplayName(String nativeName, String name) {
  final cleanName = name.trim();
  final cleanNative = nativeName.trim();
  if (cleanNative.isEmpty || cleanNative.toLowerCase() == cleanName.toLowerCase()) {
    return cleanName;
  }
  return '$cleanName · $cleanNative';
}
