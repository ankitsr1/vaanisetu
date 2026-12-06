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
  detectedObjects: Array<{ object_id: string; label: string; confidence: number; bbox: [number, number, number, number] }>;
  anchors: PreviewAnchorItem[];
  backdropAccent: string;
}

export const SMART_FRAME_SCENARIOS: SmartFrameScenarioSpec[] = [
  {
    id: 'industrial',
    shortLabel: 'Industrial Panel v4',
    badge: 'INDUSTRIAL · SAFETY SOP',
    title: 'Industrial Maintenance & Safety Copilot',
    subtitle:
      'Q-Vision locks onto breaker panels & pressure gauges while Q-AR Nexus overlays safety SOP warnings and spoken instructions in Gujarati, Hindi, Marathi, or Tamil.',
    defaultLang: 'gu',
    hometownHint: 'Ahmedabad',
    quickQuestion: 'Is this 415V panel safe to reset right now?',
    subtitleTurnSample: 'Main breaker isolated; wait thirty seconds before resetting relay B2.',
    backdropAccent: '#F59E0B',
    detectedObjects: [
      { object_id: 'obj_1', label: 'control_panel', confidence: 0.94, bbox: [0.06, 0.14, 0.9, 0.72] },
      { object_id: 'obj_2', label: 'safety_warning_zone', confidence: 0.91, bbox: [0.1, 0.18, 0.84, 0.36] },
    ],
    anchors: [
      {
        anchor_id: 'anc_01',
        bbox: [0.1, 0.19, 0.84, 0.33],
        source_text: 'CAUTION: 415V 3-PHASE MAIN BREAKER · ISOLATE LOCKOUT',
        translations: {
          hi: 'सावधानी: 415V 3-फ़ेज़ मेन ब्रेकर · लॉकआउट अलग करें',
          gu: 'સાવચેતી: 415V 3-ફેઝ મેઈન બ્રેકર · લોકઆઉટ અલગ કરો',
          ta: 'எச்சரிக்கை: 415V 3-கட்ட பிரேக்கர் · லாக்அவுட் செய்யவும்',
          mr: 'सावधान: 415V 3-फेज मेन ब्रेकर · लॉकआउट वेगळे करा',
        },
        z_depth_m: 1.25,
      },
      {
        anchor_id: 'anc_02',
        bbox: [0.1, 0.43, 0.62, 0.56],
        source_text: 'VALVE PRESSURE: 4.8 BAR (SAFE < 5.5)',
        translations: {
          hi: 'वाल्व दबाव: 4.8 BAR (सुरक्षित < 5.5)',
          gu: 'વાલ્વ દબાણ: 4.8 BAR (સુરક્ષિત < 5.5)',
          ta: 'வால்வு அழுத்தம்: 4.8 BAR (பாதுகாப்பு < 5.5)',
          mr: 'व्हॉल्व्ह दाब: 4.8 BAR (सुरक्षित < 5.5)',
        },
        z_depth_m: 1.48,
      },
    ],
  },
  {
    id: 'medical_opd',
    shortLabel: 'Hospital OPD Rounds',
    badge: 'HEALTHCARE · 0 B DPDP',
    title: 'Hands-Free Hospital OPD & Surgical Rounds',
    subtitle:
      'Projects live subtitles across regional patient dialects while masking Aadhaar/phone numbers BEFORE scanning Rx slips & medication bottles in the doctor’s FOV.',
    defaultLang: 'ta',
    hometownHint: 'Madurai',
    quickQuestion: 'What tablet dosage and frequency is prescribed on this slip?',
    subtitleTurnSample: 'Take Paracetamol 650 mg twice daily after meals for three days.',
    backdropAccent: '#10B981',
    detectedObjects: [
      { object_id: 'obj_1', label: 'rx_label_region', confidence: 0.93, bbox: [0.08, 0.16, 0.88, 0.74] },
    ],
    anchors: [
      {
        anchor_id: 'anc_01',
        bbox: [0.1, 0.2, 0.8, 0.34],
        source_text: 'OPD WARD 4 · TAB PARACETAMOL 650 MG BD',
        translations: {
          hi: 'ओपीडी वार्ड 4 · टैब पैरासिटामोल 650 मिलीग्राम दिन में दो बार',
          ta: 'OPD வார்டு 4 · பாராசிட்டமால் 650 மி.கி தினமும் இருமுறை',
          te: 'OPD వార్డు 4 · పారాసిటమాల్ 650 మి.గ్రా రోజుకు రెండుసార్లు',
          bn: 'OPD ওয়ার্ড 4 · প্যারাসিটামল ৬৫০ মিগ্রা দিনে দুবার',
        },
        z_depth_m: 1.12,
      },
      {
        anchor_id: 'anc_02',
        bbox: [0.1, 0.44, 0.76, 0.56],
        source_text: 'PATIENT HELPLINE: [REDACTED_PHONE] (DPDP SHIELD)',
        translations: {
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
    shortLabel: 'Railway & Highway Sign',
    badge: 'WAYFINDING · 22 LANGS',
    title: 'Smart Railway, Airport & Highway Signage Translator',
    subtitle:
      'Translates station boards, toll gantries, and metro directions inline over real geometry into the traveler’s hometown script with spoken turn-by-turn cues.',
    defaultLang: 'te',
    hometownHint: 'Hyderabad',
    quickQuestion: 'Which platform is Chennai Express departing from?',
    subtitleTurnSample: 'Proceed to Platform 4 via the northern foot overbridge toward coach B3.',
    backdropAccent: '#3B82F6',
    detectedObjects: [
      { object_id: 'obj_1', label: 'station_signboard', confidence: 0.95, bbox: [0.08, 0.15, 0.89, 0.66] },
    ],
    anchors: [
      {
        anchor_id: 'anc_01',
        bbox: [0.1, 0.19, 0.85, 0.34],
        source_text: 'PLATFORM 4 · CHENNAI EXPRESS 12622 ON TIME',
        translations: {
          hi: 'प्लेटफ़ॉर्म 4 · चेन्नई एक्सप्रेस 12622 समय पर',
          te: 'ప్లాట్‌ఫారమ్ 4 · చెన్నై ఎక్స్‌ప్రెస్ 12622 సమయానికి వస్తోంది',
          ta: 'நடைமேடை 4 · சென்னை எக்ஸ்பிரஸ் 12622 சரியான நேரம்',
          kn: 'ಪ್ಲಾಟ್‌ಫಾರ್ಮ್ 4 · ಚೆನ್ನೈ ಎಕ್ಸ್‌ಪ್ರೆಸ್ 12622 ಸಮಯಕ್ಕೆ ಸರಿಯಾಗಿ',
        },
        z_depth_m: 2.1,
      },
      {
        anchor_id: 'anc_02',
        bbox: [0.1, 0.42, 0.72, 0.54],
        source_text: 'EXIT → METRO SHUTTLE & BUS BAY GATE 2',
        translations: {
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
    shortLabel: 'Medicine / Price Strip',
    badge: 'ACCESSIBILITY · RPWD VOICE',
    title: 'Live Counter, Medicine Strip & Expiry Inspector',
    subtitle:
      'Instant edge OCR + MRP/expiry verification + 24 kHz voice read-aloud built for low-vision citizens, pharmacies, and village banking counters.',
    defaultLang: 'hi',
    hometownHint: 'Kanpur',
    quickQuestion: 'What is the expiry date and MRP on this medicine strip?',
    subtitleTurnSample: 'Amoxicillin 500 mg strip costs 148 rupees and expires November 2027.',
    backdropAccent: '#F26419',
    detectedObjects: [
      { object_id: 'obj_1', label: 'price_expiry_band', confidence: 0.92, bbox: [0.09, 0.2, 0.86, 0.64] },
    ],
    anchors: [
      {
        anchor_id: 'anc_01',
        bbox: [0.11, 0.22, 0.82, 0.36],
        source_text: 'AMOXICILLIN 500 MG · MRP RS 148.00 · EXP 11/2027',
        translations: {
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
          hi: 'खुराक: रात के खाने के बाद एक कैप्सूल · शेड्यूल H',
          ta: 'அளவு: இரவு உணவிற்குப் பிறகு ஒரு காப்ஸ்யூல்',
        },
        z_depth_m: 0.84,
      },
    ],
  },
  {
    id: 'logistics_warehouse',
    shortLabel: 'Logistics GST Picking',
    badge: 'WAREHOUSE · GSTIN CHECK',
    title: 'Wearable AI Agent Mesh for Field Logistics',
    subtitle:
      'Hands-free GST invoice & lorry receipt (LR) verification with automatic Mod-36 GSTIN validation and regional voice dispatch confirmation.',
    defaultLang: 'mr',
    hometownHint: 'Pune',
    quickQuestion: 'Validate the GSTIN and dispatch bay on this waybill.',
    subtitleTurnSample: 'Supplier GSTIN verified; move pallet 88412 to Pune dispatch bay B7.',
    backdropAccent: '#8B5CF6',
    detectedObjects: [
      { object_id: 'obj_1', label: 'waybill_barcode_zone', confidence: 0.93, bbox: [0.08, 0.16, 0.88, 0.68] },
    ],
    anchors: [
      {
        anchor_id: 'anc_01',
        bbox: [0.1, 0.2, 0.84, 0.35],
        source_text: 'GSTIN 27AAACM1234F1Z5 · LR NO MUM-88412 · BAY B7',
        translations: {
          hi: 'GSTIN 27AAACM1234F1Z5 · LR सं MUM-88412 · बे B7',
          mr: 'GSTIN 27AAACM1234F1Z5 · LR क्र MUM-88412 · बे B7',
          ta: 'GSTIN 27AAACM1234F1Z5 · LR எண் MUM-88412 · பே B7',
        },
        z_depth_m: 1.05,
      },
      {
        anchor_id: 'anc_02',
        bbox: [0.1, 0.43, 0.72, 0.55],
        source_text: 'SKU COLD-CHAIN-40 · PUNE HUB DISPATCH 18:00',
        translations: {
          hi: 'SKU कोल्ड-चेन-40 · पुणे हब डिस्पैच 18:00',
          mr: 'SKU कोल्ड-चेन-40 · पुणे हब रवानगी 18:00',
        },
        z_depth_m: 1.18,
      },
    ],
  },
  {
    id: 'conference_captions',
    shortLabel: 'Conference AR Captions',
    badge: 'BRIDGE ROOM · 8 SPEAKERS',
    title: 'Multilingual Diplomatic & Conference Glass Captioning',
    subtitle:
      'Pairs Smart AI Frame with VaaniSetu QR Bridge Rooms (`VS-XXXX`) to render speaker-diarized live HUD subtitles for up to 8 speakers with O(1) language dedup.',
    defaultLang: 'hi',
    hometownHint: 'New Delhi',
    quickQuestion: 'Summarize the active speaker action items in Hindi.',
    subtitleTurnSample: 'Ministry delegates approved open-weights sovereign edge deployment for Q3.',
    backdropAccent: '#06B6D4',
    detectedObjects: [
      { object_id: 'obj_1', label: 'conference_podium_hud', confidence: 0.9, bbox: [0.1, 0.18, 0.85, 0.62] },
    ],
    anchors: [
      {
        anchor_id: 'anc_01',
        bbox: [0.12, 0.22, 0.82, 0.36],
        source_text: 'PLENARY SESSION B · BRIDGE ROOM VS-K9CN LIVE',
        translations: {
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
          hi: 'प्रतिनिधि चैनल · 22 अनुसूचित भाषाएँ सक्रिय',
          ta: 'பிரதிநிதி அலைவரிசை · 22 இந்திய மொழிகள் செயல்பாட்டில்',
        },
        z_depth_m: 2.8,
      },
    ],
  },
];

export function getSmartFrameScenario(id: string): SmartFrameScenarioSpec {
  return SMART_FRAME_SCENARIOS.find((s) => s.id === id) ?? SMART_FRAME_SCENARIOS[0];
}

export function drawScenarioCanvas(canvas: HTMLCanvasElement, scenario: SmartFrameScenarioSpec): void {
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
  ctx.fillStyle = '#070c1a';
  ctx.fillRect(0, 0, w, h);

  const grad = ctx.createRadialGradient(w * 0.5, h * 0.45, 30, w * 0.5, h * 0.45, w * 0.7);
  grad.addColorStop(0, 'rgba(30, 58, 138, 0.35)');
  grad.addColorStop(1, 'rgba(5, 8, 20, 0.95)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, w, h);

  // Subtle calibration grid so OpenCV/RapidOCR sees crisp physical sign contrast
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.14)';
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

  // Crisp bright physical signboard card in FOV so real RapidOCR extracts real text cleanly!
  ctx.fillStyle = '#f8fafc';
  ctx.strokeStyle = scenario.backdropAccent;
  ctx.lineWidth = 4;
  const cardX = Math.round(w * 0.08);
  const cardY = Math.round(h * 0.15);
  const cardW = Math.round(w * 0.84);
  const cardH = Math.round(h * 0.52);
  ctx.fillRect(cardX, cardY, cardW, cardH);
  ctx.strokeRect(cardX, cardY, cardW, cardH);

  ctx.fillStyle = '#0f172a';
  ctx.font = 'bold 20px "Plus Jakarta Sans", Arial, sans-serif';
  scenario.anchors.forEach((anc, idx) => {
    const ty = Math.round(h * anc.bbox[1]) + 28 + idx * 4;
    const tx = Math.round(w * anc.bbox[0]) + 14;
    ctx.fillText(anc.source_text, tx, ty, cardW - 28);
  });

  ctx.fillStyle = '#475569';
  ctx.font = '600 13px "JetBrains Mono", monospace';
  ctx.fillText(`QMN SMART AI FRAME POV · ${scenario.badge}`, cardX + 16, cardY + cardH - 18);
}
