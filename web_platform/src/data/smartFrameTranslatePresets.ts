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
