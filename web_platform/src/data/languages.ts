export interface LanguageMeta {
  code: string;
  name: string;
  nativeName: string;
  floresCode: string;
  script: string;
  rtl: boolean;
  tier: 'production' | 'preview';
  femaleVoice: string;
  maleVoice: string;
  sampleCity: string;
  mithiSupported: boolean;
}

export const LANGUAGES_23: LanguageMeta[] = [
  { code: 'hi', name: 'Hindi', nativeName: 'हिन्दी', floresCode: 'hin_Deva', script: 'Deva', rtl: false, tier: 'production', femaleVoice: 'Kavya', maleVoice: 'Amit', sampleCity: 'Kanpur', mithiSupported: true },
  { code: 'ta', name: 'Tamil', nativeName: 'தமிழ்', floresCode: 'tam_Taml', script: 'Taml', rtl: false, tier: 'production', femaleVoice: 'Anitha', maleVoice: 'Arun', sampleCity: 'Madurai', mithiSupported: true },
  { code: 'te', name: 'Telugu', nativeName: 'తెలుగు', floresCode: 'tel_Telu', script: 'Telu', rtl: false, tier: 'production', femaleVoice: 'Sravani', maleVoice: 'Vamsi', sampleCity: 'Hyderabad', mithiSupported: true },
  { code: 'bn', name: 'Bengali', nativeName: 'বাংলা', floresCode: 'ben_Beng', script: 'Beng', rtl: false, tier: 'production', femaleVoice: 'Ishita', maleVoice: 'Sourav', sampleCity: 'Kolkata', mithiSupported: true },
  { code: 'mr', name: 'Marathi', nativeName: 'मराठी', floresCode: 'mar_Deva', script: 'Deva', rtl: false, tier: 'production', femaleVoice: 'Anagha', maleVoice: 'Chinmay', sampleCity: 'Pune', mithiSupported: true },
  { code: 'kn', name: 'Kannada', nativeName: 'ಕನ್ನಡ', floresCode: 'kan_Knda', script: 'Knda', rtl: false, tier: 'production', femaleVoice: 'Deepika', maleVoice: 'Adarsh', sampleCity: 'Bengaluru', mithiSupported: true },
  { code: 'ml', name: 'Malayalam', nativeName: 'മലയാളം', floresCode: 'mal_Mlym', script: 'Mlym', rtl: false, tier: 'production', femaleVoice: 'Lakshmi', maleVoice: 'Kiran', sampleCity: 'Kochi', mithiSupported: true },
  { code: 'gu', name: 'Gujarati', nativeName: 'ગુજરાતી', floresCode: 'guj_Gujr', script: 'Gujr', rtl: false, tier: 'production', femaleVoice: 'Dhara', maleVoice: 'Parth', sampleCity: 'Ahmedabad', mithiSupported: true },
  { code: 'pa', name: 'Punjabi', nativeName: 'ਪੰਜਾਬੀ', floresCode: 'pan_Guru', script: 'Guru', rtl: false, tier: 'production', femaleVoice: 'Kaur', maleVoice: 'Manpreet', sampleCity: 'Chandigarh', mithiSupported: true },
  { code: 'or', name: 'Odia', nativeName: 'ଓଡ଼ିଆ', floresCode: 'ory_Orya', script: 'Orya', rtl: false, tier: 'production', femaleVoice: 'Itishree', maleVoice: 'Akash', sampleCity: 'Bhubaneswar', mithiSupported: true },
  { code: 'as', name: 'Assamese', nativeName: 'অসমীয়া', floresCode: 'asm_Beng', script: 'Beng', rtl: false, tier: 'production', femaleVoice: 'Prastuti', maleVoice: 'Ankur', sampleCity: 'Guwahati', mithiSupported: false },
  { code: 'ur', name: 'Urdu', nativeName: 'اردو', floresCode: 'urd_Arab', script: 'Arab', rtl: true, tier: 'production', femaleVoice: 'Saba', maleVoice: 'Zaid', sampleCity: 'Lucknow', mithiSupported: false },
  { code: 'en', name: 'English (India)', nativeName: 'English', floresCode: 'eng_Latn', script: 'Latn', rtl: false, tier: 'production', femaleVoice: 'Kavya', maleVoice: 'Amit', sampleCity: 'New Delhi', mithiSupported: true },
  { code: 'ks', name: 'Kashmiri', nativeName: 'کٲشُر', floresCode: 'kas_Arab', script: 'Arab', rtl: true, tier: 'preview', femaleVoice: 'Zoon', maleVoice: 'Ishfaq', sampleCity: 'Srinagar', mithiSupported: false },
  { code: 'kok', name: 'Konkani', nativeName: 'कोंकणी', floresCode: 'gom_Deva', script: 'Deva', rtl: false, tier: 'preview', femaleVoice: 'Anjali', maleVoice: 'Sandeep', sampleCity: 'Panaji', mithiSupported: false },
  { code: 'mai', name: 'Maithili', nativeName: 'मैथिली', floresCode: 'mai_Deva', script: 'Deva', rtl: false, tier: 'preview', femaleVoice: 'Vaidehi', maleVoice: 'Madhukar', sampleCity: 'Darbhanga', mithiSupported: false },
  { code: 'mni', name: 'Manipuri', nativeName: 'মৈতৈলোন্', floresCode: 'mni_Beng', script: 'Beng', rtl: false, tier: 'preview', femaleVoice: 'Thoibi', maleVoice: 'Chaoba', sampleCity: 'Imphal', mithiSupported: false },
  { code: 'brx', name: 'Bodo', nativeName: "बर'", floresCode: 'brx_Deva', script: 'Deva', rtl: false, tier: 'preview', femaleVoice: 'Gwrbw', maleVoice: 'Sansuma', sampleCity: 'Kokrajhar', mithiSupported: false },
  { code: 'doi', name: 'Dogri', nativeName: 'डोगरी', floresCode: 'doi_Deva', script: 'Deva', rtl: false, tier: 'preview', femaleVoice: 'Preeti', maleVoice: 'Sham', sampleCity: 'Jammu', mithiSupported: false },
  { code: 'ne', name: 'Nepali', nativeName: 'नेपाली', floresCode: 'npi_Deva', script: 'Deva', rtl: false, tier: 'preview', femaleVoice: 'Srijana', maleVoice: 'Sagar', sampleCity: 'Gangtok', mithiSupported: false },
  { code: 'sa', name: 'Sanskrit', nativeName: 'संस्कृतम्', floresCode: 'san_Deva', script: 'Deva', rtl: false, tier: 'preview', femaleVoice: 'Bharati', maleVoice: 'Aryaman', sampleCity: 'Varanasi', mithiSupported: false },
  { code: 'sat', name: 'Santali', nativeName: 'ᱥᱟᱱᱛᱟᱲᱤ', floresCode: 'sat_Olck', script: 'Olck', rtl: false, tier: 'preview', femaleVoice: 'Phulmani', maleVoice: 'Sibu', sampleCity: 'Jamshedpur', mithiSupported: false },
  { code: 'sd', name: 'Sindhi', nativeName: 'سنڌي', floresCode: 'snd_Arab', script: 'Arab', rtl: true, tier: 'preview', femaleVoice: 'Moomal', maleVoice: 'Rano', sampleCity: 'Bhuj', mithiSupported: false },
];

export interface HometownPreset {
  city: string;
  state: string;
  lang: string;
  pinExample: string;
}

export const HOMETOWN_PRESETS: HometownPreset[] = [
  { city: 'Kanpur', state: 'Uttar Pradesh', lang: 'hi', pinExample: '208001' },
  { city: 'Lucknow', state: 'Uttar Pradesh', lang: 'hi', pinExample: '226001' },
  { city: 'Madurai', state: 'Tamil Nadu', lang: 'ta', pinExample: '625001' },
  { city: 'Chennai', state: 'Tamil Nadu', lang: 'ta', pinExample: '600001' },
  { city: 'Hyderabad', state: 'Telangana', lang: 'te', pinExample: '500001' },
  { city: 'Bengaluru', state: 'Karnataka', lang: 'kn', pinExample: '560001' },
  { city: 'Kolkata', state: 'West Bengal', lang: 'bn', pinExample: '700001' },
  { city: 'Pune', state: 'Maharashtra', lang: 'mr', pinExample: '411001' },
  { city: 'Mumbai', state: 'Maharashtra', lang: 'mr', pinExample: '400001' },
  { city: 'Kochi', state: 'Kerala', lang: 'ml', pinExample: '682001' },
  { city: 'Ahmedabad', state: 'Gujarat', lang: 'gu', pinExample: '380001' },
  { city: 'Chandigarh', state: 'Punjab / UT', lang: 'pa', pinExample: '160001' },
  { city: 'Bhubaneswar', state: 'Odisha', lang: 'or', pinExample: '751001' },
  { city: 'Guwahati', state: 'Assam', lang: 'as', pinExample: '781001' },
  { city: 'Srinagar', state: 'Jammu & Kashmir', lang: 'ks', pinExample: '190001' },
  { city: 'Panaji', state: 'Goa', lang: 'kok', pinExample: '403001' },
  { city: 'New Delhi', state: 'Delhi NCR', lang: 'hi', pinExample: '110001' },
];

const PIN3_MAP: Record<string, string> = {
  '110': 'hi', '140': 'pa', '141': 'pa', '143': 'pa', '160': 'pa',
  '180': 'doi', '190': 'ks', '194': 'ur', '208': 'hi', '221': 'hi', '226': 'hi',
  '370': 'sd', '380': 'gu', '395': 'gu', '400': 'mr', '403': 'kok', '411': 'mr',
  '500': 'te', '520': 'te', '530': 'te', '560': 'kn', '570': 'kn', '585': 'ur',
  '600': 'ta', '625': 'ta', '641': 'ta', '673': 'ml', '682': 'ml', '695': 'ml',
  '700': 'bn', '734': 'ne', '737': 'ne', '751': 'or', '781': 'as', '783': 'brx',
  '795': 'mni', '800': 'hi', '814': 'sat', '831': 'sat', '846': 'mai',
};

const PIN2_MAP: Record<string, string> = {
  '11': 'hi', '12': 'hi', '13': 'pa', '14': 'pa', '15': 'pa', '16': 'pa',
  '18': 'doi', '19': 'ks', '20': 'hi', '21': 'hi', '22': 'hi', '24': 'hi', '26': 'hi',
  '28': 'hi', '30': 'hi', '32': 'hi', '36': 'gu', '38': 'gu', '39': 'gu',
  '40': 'mr', '41': 'mr', '44': 'mr', '45': 'hi', '46': 'hi', '48': 'hi',
  '50': 'te', '51': 'te', '52': 'te', '53': 'te', '56': 'kn', '57': 'kn', '58': 'kn', '59': 'kn',
  '60': 'ta', '61': 'ta', '62': 'ta', '63': 'ta', '64': 'ta', '67': 'ml', '68': 'ml', '69': 'ml',
  '70': 'bn', '71': 'bn', '72': 'bn', '73': 'bn', '74': 'bn', '75': 'or', '76': 'or', '77': 'or',
  '78': 'as', '79': 'mni', '80': 'hi', '82': 'hi', '83': 'hi', '84': 'mai', '85': 'mai',
};

const LANGUAGE_MAP: ReadonlyMap<string, LanguageMeta> = new Map(
  LANGUAGES_23.flatMap((lang) => [
    [lang.code.toLowerCase(), lang],
    [lang.name.toLowerCase(), lang],
    [lang.nativeName, lang],
    [lang.floresCode.toLowerCase(), lang],
  ]),
);

const HOMETOWN_CITY_MAP: ReadonlyMap<string, HometownPreset> = new Map(
  HOMETOWN_PRESETS.map((preset) => [preset.city.toLowerCase(), preset]),
);

export function resolveHometownOrPin(query: string): { lang: string; label: string } | null {
  const clean = query.trim();
  if (!clean) return null;
  const digits = clean.replace(/\D/g, '');
  if (digits.length >= 2) {
    const lang3 = digits.length >= 3 ? PIN3_MAP[digits.slice(0, 3)] : undefined;
    const lang2 = PIN2_MAP[digits.slice(0, 2)];
    const code = lang3 ?? lang2;
    if (code) {
      const meta = getLanguageMeta(code);
      return { lang: code, label: `PIN ${digits.slice(0, 6)} · ${meta.name}` };
    }
  }
  const lower = clean.toLowerCase();
  const exactCity = HOMETOWN_CITY_MAP.get(lower);
  if (exactCity) return { lang: exactCity.lang, label: exactCity.city };
  const exactLang = LANGUAGE_MAP.get(lower) ?? LANGUAGE_MAP.get(clean);
  if (exactLang) return { lang: exactLang.code, label: exactLang.sampleCity };

  const cityHit = HOMETOWN_PRESETS.find((h) => h.city.toLowerCase().includes(lower));
  if (cityHit) return { lang: cityHit.lang, label: cityHit.city };
  const langHit = LANGUAGES_23.find(
    (l) => l.name.toLowerCase().includes(lower) || l.nativeName.includes(clean),
  );
  if (langHit) return { lang: langHit.code, label: langHit.sampleCity };
  return null;
}

export function getLanguageMeta(code: string): LanguageMeta {
  const norm = code.trim().toLowerCase();
  return LANGUAGE_MAP.get(norm) ?? LANGUAGES_23[0];
}

export function formatLanguageDisplayName(lang: LanguageMeta): string {
  const name = lang.name.trim();
  const nativeName = lang.nativeName.trim();
  if (
    !nativeName ||
    name.toLowerCase() === nativeName.toLowerCase() ||
    name.toLowerCase().includes(nativeName.toLowerCase())
  ) {
    return name;
  }
  return `${name} (${nativeName})`;
}

export function formatDropdownLanguageLabel(lang: LanguageMeta): string {
  const name = lang.name.trim();
  const nativeName = lang.nativeName.trim();
  if (
    !nativeName ||
    name.toLowerCase() === nativeName.toLowerCase() ||
    name.toLowerCase().includes(nativeName.toLowerCase())
  ) {
    return name;
  }
  return `${nativeName} · ${name}`;
}

export function formatLanguageBadge(lang: LanguageMeta): string {
  const nameUpper = lang.name.trim().toUpperCase();
  const nativeName = lang.nativeName.trim();
  if (
    !nativeName ||
    nameUpper === nativeName.toUpperCase() ||
    nameUpper.includes(nativeName.toUpperCase())
  ) {
    return nameUpper;
  }
  return `${nameUpper} (${nativeName})`;
}

export interface UseCasePlaybook {
  id: string;
  label: string;
  badge: string;
  title: string;
  description: string;
  metrics: string[];
  economics: string;
  targetRoute: string;
}

export const USE_CASE_PLAYBOOKS: UseCasePlaybook[] = [
  {
    id: 'healthcare',
    label: 'Healthcare OPDs',
    badge: 'BEACHHEAD · ₹14,999/MO FLAT',
    title: 'Multi-Specialty Hospital OPDs & Diagnostic Counters',
    description:
      'Doctors and out-of-state patients converse in 180° Face-to-Face Counter Mode across 22 Indian languages even inside zero-signal basement clinics. Prescriptions scan, redact PII automatically, translate into the patient’s mother tongue, and read aloud at 24 kHz.',
    metrics: ['80%+ Offline Edge Execution', '>85% Gross Margin', '0 B Patient Audio Stored (DPDP)'],
    economics: 'Saves ₹72,500+/mo per busy multi-specialty OPD desk vs metered cloud APIs.',
    targetRoute: '/products/document-ai',
  },
  {
    id: 'logistics',
    label: 'Inter-State Logistics',
    badge: 'AIRPLANE-MODE HIGHWAYS · ₹25/DRIVER/YR',
    title: 'Highway Freight Drivers, Transport Nagars & POD OCR',
    description:
      'North-South truck drivers translate toll, warehouse, and dispatch speech in Airplane Mode on ₹8,000 Android phones—and snap blurry LR/GST invoices for instant GSTIN mod-36 and Subtotal+GST tax verification.',
    metrics: ['Works in Highway Dead Zones', 'GSTIN + Tax Math Verified', 'WhatsApp Voice-Note Share'],
    economics: 'Eliminates per-minute roaming voice AI costs across national highway corridors.',
    targetRoute: '/products/edge',
  },
  {
    id: 'bfsi',
    label: 'BFSI & Collections',
    badge: 'TRAI 09:00–21:00 IST DND ENFORCED',
    title: 'Vernacular EMI Reminders, KYC Verification & Support',
    description:
      'Run automated multilingual calling campaigns with programmatic TRAI calling hours, automatic DND opt-out enforcement, PAN/Aadhaar Verhoeff checksum masking, and air-gapped on-premises NVIDIA L4 deployment.',
    metrics: ['0 TRAI DND Violations', 'Self-Improving A/B Prompts', 'Air-Gapped Docker L4 Ready'],
    economics: 'Cuts cost per resolved vernacular call from ₹4.67/min down to <₹0.55/min on L4.',
    targetRoute: '/products/voice-agents',
  },
  {
    id: 'railways',
    label: 'Railways & Tourism',
    badge: '6-DIGIT PIN HOMETOWN PICKER',
    title: 'Railway Stations, Airports & State Tourism Helpdesks',
    description:
      'Travelers enter only their hometown or 6-digit PIN once. Inquiries auto-detect Hindi, Tamil, Telugu, Bengali, or English via dual-hypothesis Auto-LID with canonical station/city phonetic normalization (e.g. Kanpur, Chennai, Bengaluru).',
    metrics: ['6-Digit PIN Hometown Picker', 'Kanpur/Chennai Lexicon Shield', 'Multi-Lang Circular Translate'],
    economics: 'Zero language menu friction for elderly & Tier-2/3 railway travelers.',
    targetRoute: '/products/speech-to-speech',
  },
  {
    id: 'ecommerce',
    label: 'E-Commerce COD',
    badge: 'NDR & ADDRESS CONFIRMATION',
    title: 'Multilingual COD Confirmation & Non-Delivery Resolution',
    description:
      'Convert unconfirmed Tier-3 cash-on-delivery orders with conversational native voice agents across Hinglish, Tanglish, and regional dialects—syncing structured slot outcomes cleanly back to your ERP.',
    metrics: ['5 ASR Modes incl. Code-Mix', 'Instant VAD Barge-In', 'CSV Batch Campaign Launcher'],
    economics: 'Boosts prepaid/confirmed COD delivery rates while cutting RTO losses.',
    targetRoute: '/products/voice-agents',
  },
  {
    id: 'govt',
    label: 'State Govt & Bhashini',
    badge: '100% SOVEREIGN · COMMERCIAL-CLEAN',
    title: 'State Portals, Courts & Citizen Accessibility (RPWD)',
    description:
      'Empower citizens across all 22 scheduled Indian languages—including RTL Kashmiri, Urdu & Sindhi and Santali Ol Chiki—to photograph any circular, extract key eligibility fields, ask questions by voice, and listen at 24 kHz.',
    metrics: ['MIT / Apache-2.0 Core', 'Ask-This-Document Voice Q&A', 'Full 22-Script Offline Support'],
    economics: 'Zero third-party foreign cloud proxy dependency under India DPDP Act 2023.',
    targetRoute: '/security',
  },
];
