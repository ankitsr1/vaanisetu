import type { SmartFrameScenarioId } from './smartFrameScenarios';

export type LocalizedScenarioLang = 'en' | 'hi' | 'ta' | 'te' | 'gu' | 'mr' | 'bn' | 'kn' | 'ml';

export interface LocalizedScenarioEntry {
  insights: Record<LocalizedScenarioLang, string>;
  /** Keyed by canonical English chip question -> localized preview replies */
  chipReplies: Record<string, Partial<Record<LocalizedScenarioLang, string>>>;
}

export const LOCALIZED_SCENARIO_COPY: Record<SmartFrameScenarioId, LocalizedScenarioEntry> = {
  industrial: {
    insights: {
      en: 'Safety Summary: Isolate 415V lockout before service; valve pressure 4.8 BAR is within the safe < 5.5 limit.',
      hi: 'सुरक्षा सारांश: सर्विस से पहले 415V लॉकआउट अलग करें; वाल्व दबाव 4.8 BAR सुरक्षित < 5.5 सीमा के भीतर है।',
      ta: 'பாதுகாப்புச் சுருக்கம்: பணிக்கு முன் 415V லாக்அவுட்டை பிரிக்கவும்; வால்வு அழுத்தம் 4.8 BAR (< 5.5) பாதுகாப்பானது.',
      te: 'భద్రతా సారాంశం: సర్వీస్ ముందు 415V లాకౌట్‌ను వేరు చేయండి; వాల్వ్ ఒత్తిడి 4.8 BAR (< 5.5) సురక్షిత పరిధిలో ఉంది.',
      gu: 'સુરક્ષા સારાંશ: સર્વિસ પહેલાં 415V લોકઆઉટ અલગ કરો; વાલ્વ દબાણ 4.8 BAR (< 5.5) સુરક્ષિત મર્યાદામાં છે.',
      mr: 'सुरक्षा सारांश: दुरुस्तीपूर्वी 415V लॉकआउट वेगळे करा; झडप दाब 4.8 BAR (< 5.5) सुरक्षित मर्यादेत आहे.',
      bn: 'নিরাপত্তা সারাংশ: সার্ভিসের আগে 415V লকআউট আলাদা করুন; ভালভ চাপ 4.8 BAR (< 5.5) নিরাপদ সীমায় আছে।',
      kn: 'ಸುರಕ್ಷತಾ ಸಾರಾಂಶ: ಸೇವೆಯ ಮೊದಲು 415V ಲಾಕ್‌ಔಟ್ ಬೇರ್ಪಡಿಸಿ; ವಾಲ್ವ್ ಒತ್ತಡ 4.8 BAR (< 5.5) ಸುರಕ್ಷಿತ ಮಿತಿಯಲ್ಲಿದೆ.',
      ml: 'സുരക്ഷാ സംഗ്രഹം: സർവീസിന് മുമ്പ് 415V ലോക്കൗട്ട് വേർതിരിക്കുക; വാൽവ് മർദ്ദം 4.8 BAR (< 5.5) സുരക്ഷിത പരിധിയിലാണ്.',
    },
    chipReplies: {
      'Is this 415V panel safe to reset right now?': {
        en: 'Wait 30 seconds after lockout isolation before touching relay B2 on the 415V panel.',
        hi: '415V पैनल पर रिले B2 को छूने से पहले लॉकआउट आइसोलेशन के बाद 30 सेकंड प्रतीक्षा करें।',
        ta: '415V பேனலில் ரிலே B2-ஐ தொடும் முன் லாக்அவுட் செய்த பிறகு 30 வினாடிகள் காத்திருக்கவும்.',
        te: '415V ప్యానెల్‌పై రిలే B2 ను తాకే ముందు లాకౌట్ చేసిన తర్వాత 30 సెకన్లు వేచి ఉండండి.',
        gu: '415V પેનલ પર રિલે B2 ને અડતા પહેલાં લોકઆઉટ પછી 30 સેકન્ડ રાહ જુઓ.',
      },
      'Is valve pressure 4.8 BAR within safe limits?': {
        en: 'Yes — 4.8 BAR is safely below the 5.5 BAR ceiling threshold.',
        hi: 'हाँ — 4.8 BAR दबाव 5.5 BAR की अधिकतम सीमा से सुरक्षित रूप से कम है।',
        ta: 'ஆம் — 4.8 BAR அழுத்தம் 5.5 BAR உச்ச வரம்பிற்குக் கீழே பாதுகாப்பாக உள்ளது.',
        te: 'అవును — 4.8 BAR ఒత్తిడి 5.5 BAR గరిష్ట పరిమితి కంటే సురక్షితంగా తక్కువగా ఉంది.',
        gu: 'હા — 4.8 BAR દબાણ 5.5 BAR ની મહત્તમ મર્યાદા કરતાં સુરક્ષિત રીતે ઓછું છે.',
      },
      'What lockout steps apply before servicing?': {
        en: 'Confirm main 415V breaker off, verify zero voltage, tag relay B2, wait 30 seconds.',
        hi: 'मुख्य 415V ब्रेकर बंद होने की पुष्टि करें, शून्य वोल्टेज जांचें, रिले B2 टैग करें, 30 सेकंड रुकें।',
        ta: 'பிரதான 415V பிரேக்கர் அணைக்கப்பட்டதை உறுதிசெய்து, 0V சரிபார்த்து, ரிலே B2 குறியிட்டு 30 வினாடிகள் காத்திருக்கவும்.',
        te: 'ప్రధాన 415V బ్రేకర్ ఆఫ్ అని నిర్ధారించి, సున్నా వోల్టేజ్ చూసి, రిలే B2 ట్యాగ్ చేసి 30 సెకన్లు వేచి ఉండండి.',
        gu: 'મુખ્ય 415V બ્રેકર બંધ હોવાની ખાતરી કરો, શૂન્ય વોલ્ટેજ ચકાસો અને 30 સેકન્ડ રાહ જુઓ.',
      },
    },
  },
  medical_opd: {
    insights: {
      en: 'Clinical Grounding: OPD Ward 4 · Paracetamol 650 mg twice daily after meals; patient helpline masked under DPDP privacy.',
      hi: 'चिकित्सा सारांश: ओपीडी वार्ड 4 · पैरासिटामोल 650 मिग्रा भोजन के बाद दिन में दो बार; DPDP गोपनीयता के तहत रोगी हेल्पलाइन मास्क्ड है।',
      ta: 'மருத்துவக் குறிப்பு: OPD வார்டு 4 · உணவுக்குப் பிறகு தினமும் இருமுறை பாராசிட்டமால் 650 மி.கி; நோயாளி எண் DPDP-இல் மறைக்கப்பட்டது.',
      te: 'వైద్య సారాంశం: OPD వార్డు 4 · భోజనం తర్వాత రోజుకు రెండుసార్లు పారాసిటమాల్ 650 మి.గ్రా; DPDP గోప్యతలో హెల్ప్‌లైన్ మాస్క్ చేయబడింది.',
      gu: 'ક્લિનિકલ સારાંશ: OPD વોર્ડ 4 · ભોજન પછી દિવસમાં બે વાર પેરાસિટામોલ 650 મિગ્રા; DPDP હેઠળ દર્દીનો નંબર માસ્ક કરાયો છે.',
      mr: 'वैद्यकीय सारांश: OPD वॉर्ड 4 · जेवणानंतर दिवसातून दोनदा पॅरासिटामॉल 650 मिग्रॅ; DPDP गोपनीयतेनुसार क्रमांक लपवला आहे.',
      bn: 'চিকিৎসা সারাংশ: OPD ওয়ার্ড 4 · খাবারের পর দিনে দুবার প্যারাসিটামল 650 মিগ্রা; DPDP গোপনীয়তায় রোগীর নম্বর মাস্ক করা হয়েছে।',
      kn: 'ವೈದ್ಯಕೀಯ ಸಾರಾಂಶ: OPD ವಾರ್ಡ್ 4 · ಊಟದ ನಂತರ ದಿನಕ್ಕೆ ಎರಡು ಬಾರಿ ಪ್ಯಾರಾಸಿಟಮಾಲ್ 650 ಮಿಗ್ರಾಂ; DPDP ಗೌಪ್ಯತೆಯಲ್ಲಿ ಸಂಖ್ಯೆ ಮರೆಮಾಡಲಾಗಿದೆ.',
      ml: 'ചികിത്സാ സംഗ്രഹം: OPD വാർഡ് 4 · ഭക്ഷണത്തിനു ശേഷം ദിവസം രണ്ടുതവണ പാരസെറ്റമോൾ 650 മി.ഗ്രാം; DPDP പ്രകാരം നമ്പർ മറച്ചിരിക്കുന്നു.',
    },
    chipReplies: {
      'What tablet dosage and schedule is shown?': {
        en: 'Take Tab Paracetamol 650 mg twice daily (BD) after meals at OPD Ward 4.',
        hi: 'ओपीडी वार्ड 4 के पर्चे के अनुसार भोजन के बाद दिन में दो बार पैरासिटामोल 650 मिग्रा की गोली लें।',
        ta: 'OPD வார்டு 4 சீட்டின்படி உணவுக்குப் பிறகு தினமும் இருமுறை பாராசிட்டமால் 650 மி.கி மாத்திரை எடுக்கவும்.',
        te: 'OPD వార్డు 4 ప్రకారం భోజనం తర్వాత రోజుకు రెండుసార్లు పారాసిటమాల్ 650 మి.గ్రా మాత్ర వేసుకోండి.',
        gu: 'OPD વોર્ડ 4 મુજબ ભોજન પછી દિવસમાં બે વાર પેરાસિટામોલ 650 મિગ્રા ગોળી લો.',
      },
      'Should hepatic or paracetamol allergy checks run first?': {
        en: 'Confirm patient has no paracetamol sensitivity or active liver warning before dispensing 650 mg BD.',
        hi: '650 मिग्रा दिन में दो बार देने से पहले जांचें कि रोगी को पैरासिटामोल से एलर्जी या लिवर संबंधी चेतावनी न हो।',
        ta: '650 மி.கி வழங்கும் முன் நோயாளிக்கு பாராசிட்டமால் ஒவ்வாமை அல்லது கல்லீரல் எச்சரிக்கை இல்லையென உறுதிப்படுத்தவும்.',
        te: '650 మి.గ్రా ఇచ్చే ముందు రోగికి పారాసిటమాల్ అలర్జీ లేదా కాలేయ హెచ్చరిక లేదని నిర్ధారించండి.',
      },
      'Was sensitive patient contact data redacted on frame?': {
        en: 'Yes — patient phone numbers are masked as [REDACTED_PHONE] in RAM with 0 B persisted.',
        hi: 'हाँ — रोगी के फ़ोन नंबर RAM में [REDACTED_PHONE] के रूप में मास्क्ड हैं और डिस्क पर 0 B सहेजा गया है।',
        ta: 'ஆம் — நோயாளியின் தொலைபேசி எண்கள் RAM-இல் [REDACTED_PHONE] என மறைக்கப்பட்டு, வட்டில் 0 B சேமிக்கப்பட்டுள்ளது.',
        te: 'అవును — రోగి ఫోన్ నంబర్లు RAM లో [REDACTED_PHONE] గా మాస్క్ చేయబడ్డాయి; డిస్క్‌లో 0 B నిల్వ చేయబడింది.',
      },
    },
  },
  railway_signage: {
    insights: {
      en: 'Wayfinding Cue: Chennai Express 12622 is on time at Platform 4; follow Exit Gate 2 for Metro Shuttle & Bus Bay.',
      hi: 'दिशा निर्देश: चेन्नई एक्सप्रेस 12622 प्लेटफ़ॉर्म 4 पर समय पर है; मेट्रो शटल और बस बे के लिए निकास गेट 2 से जाएं।',
      ta: 'வழிகாட்டி: சென்னை எக்ஸ்பிரஸ் 12622 நடைமேடை 4-இல் சரியான நேரத்தில் உள்ளது; மெட்ரோ ஷட்டில் & பேருந்துக்கு வெளியேறும் வாயில் 2 வழியே செல்லவும்.',
      te: 'దారి సూచన: చెన్నై ఎక్స్‌ప్రెస్ 12622 ప్లాట్‌ఫారమ్ 4 వద్ద సమయానికి ఉంది; మెట్రో షటిల్ & బస్ బే కోసం ఎగ్జిట్ గేట్ 2 అనుసరించండి.',
      gu: 'માર્ગદર્શન: ચેન્નાઈ એક્સપ્રેસ 12622 પ્લેટફોર્મ 4 પર સમયસર છે; મેટ્રો શટલ અને બસ બે માટે એક્ઝિટ ગેટ 2 તરફ જાઓ.',
      mr: 'मार्गदर्शन: चेन्नई एक्स्प्रेस 12622 फलाट 4 वर वेळेवर आहे; मेट्रो शटल व बस बे साठी एक्झिट गेट 2 ने जा.',
      bn: 'দিকনির্দেশনা: চেন্নাই এক্সপ্রেস 12622 প্ল্যাটফর্ম 4-এ সময়মতো রয়েছে; মেট্রো শাটল ও বাস বের জন্য এক্সিট গেট 2 অনুসরণ করুন।',
      kn: 'ಮಾರ್ಗಸೂಚಿ: ಚೆನ್ನೈ ಎಕ್ಸ್‌ಪ್ರೆಸ್ 12622 ಪ್ಲಾಟ್‌ಫಾರ್ಮ್ 4 ರಲ್ಲಿ ಸಮಯಕ್ಕೆ ಸರಿಯಾಗಿದೆ; ಮೆಟ್ರೋ ಶಟಲ್ ಮತ್ತು ಬಸ್ ಬೇಗಾಗಿ ಗೇಟ್ 2 ಅನುಸರಿಸಿ.',
      ml: 'വഴികാട്ടി: ചെന്നൈ എക്സ്പ്രസ് 12622 പ്ലാറ്റ്ഫോം 4-ൽ കൃത്യസമയത്താണ്; മെട്രോ ഷട്ടിലും ബസ് ബേയിലേക്കും എക്സിറ്റ് ഗേറ്റ് 2 വഴി പോകുക.',
    },
    chipReplies: {
      'Which platform is Chennai Express 12622 arriving on?': {
        en: 'Chennai Express 12622 is scheduled on time at Platform 4 via the northern foot overbridge.',
        hi: 'चेन्नई एक्सप्रेस 12622 उत्तरी फुट ओवरब्रिज के रास्ते प्लेटफ़ॉर्म 4 पर समय पर आ रही है।',
        ta: 'சென்னை எக்ஸ்பிரஸ் 12622 வடக்கு நடைமேம்பாலம் வழியாக நடைமேடை 4-இல் சரியான நேரத்தில் வருகிறது.',
        te: 'చెన్నై ఎక్స్‌ప్రెస్ 12622 ఉత్తర ఫుట్ ఓవర్‌బ్రిడ్జ్ ద్వారా ప్లాట్‌ఫారమ్ 4 లోకి సమయానికి వస్తోంది.',
      },
      'Is Express 12622 delayed or on schedule?': {
        en: 'The live station board confirms 12622 Chennai Express is running ON TIME.',
        hi: 'लाइव स्टेशन बोर्ड पुष्टि करता है कि 12622 चेन्नई एक्सप्रेस समय पर चल रही है।',
        ta: 'நேரலை நிலையப் பலகை 12622 சென்னை எக்ஸ்பிரஸ் சரியான நேரத்தில் இயங்குவதை உறுதிப்படுத்துகிறது.',
        te: 'లైవ్ స్టేషన్ బోర్డ్ ప్రకారం 12622 చెన్నై ఎక్స్‌ప్రెస్ సమయానికి నడుస్తోంది.',
      },
      'Translate the exit shuttle direction board.': {
        en: 'Exit toward Gate 2 connects directly to the Metro Shuttle and inter-city Bus Bay.',
        hi: 'गेट 2 निकास सीधे मेट्रो शटल और इंटर-सिटी बस बे से जुड़ता है।',
        ta: 'வாயில் 2 வெளியேற்றம் மெட்ரோ ஷட்டில் மற்றும் பேருந்து நிலையத்துடன் நேரடியாக இணைகிறது.',
        te: 'గేట్ 2 నిష్క్రమణ నేరుగా మెట్రో షటిల్ మరియు బస్ బేకు కలుపుతుంది.',
      },
    },
  },
  retail_accessibility: {
    insights: {
      en: 'Medication Check: Amoxicillin 500 mg (Schedule H), 1 capsule after dinner; MRP Rs 148.00, valid until Nov 2027.',
      hi: 'दवा जांच: एमोक्सिसिलिन 500 मिग्रा (शेड्यूल H), रात के खाने के बाद 1 कैप्सूल; अधिकतम मूल्य ₹148.00, नवंबर 2027 तक मान्य।',
      ta: 'மருந்து சரிபார்ப்பு: அமோக்ஸிசிலின் 500 மி.கி (Schedule H), இரவு உணவுக்குப் பின் 1 கேப்சூல்; MRP ₹148.00, நவம்பர் 2027 வரை செல்லுபடியாகும்.',
      te: 'మందు తనిఖీ: అమోక్సిసిలిన్ 500 మి.గ్రా (షెడ్యూల్ H), రాత్రి భోజనం తర్వాత 1 క్యాప్సూల్; MRP ₹148.00, నవంబర్ 2027 వరకు చెల్లుతుంది.',
      gu: 'દવા તપાસ: એમોક્સિસિલિન 500 મિગ્રા (શેડ્યૂલ H), રાત્રિભોજન પછી 1 કેપ્સ્યુલ; MRP ₹148.00, નવેમ્બર 2027 સુધી માન્ય.',
      mr: 'औषध तपासणी: अमोक्सिसिलिन 500 मिग्रॅ (शेड्यूल H), रात्रीच्या जेवणानंतर 1 कॅप्सूल; MRP ₹148.00, नोव्हेंबर 2027 पर्यंत वैध.',
      bn: 'ওষুধ যাচাই: অ্যামোক্সিসিলিন 500 মিগ্রা (শিডিউল H), রাতের খাবারের পর 1টি ক্যাপসুল; MRP ₹148.00, নভেম্বর 2027 পর্যন্ত বৈধ।',
      kn: 'ಔಷಧ ಪರಿಶೀಲನೆ: ಅಮೋಕ್ಸಿಸಿಲಿನ್ 500 ಮಿಗ್ರಾಂ (ಶೆಡ್ಯೂಲ್ H), ರಾತ್ರಿ ಊಟದ ನಂತರ 1 ಕ್ಯಾಪ್ಸೂಲ್; MRP ₹148.00, ನವೆಂಬರ್ 2027 ರವರೆಗೆ ಮಾನ್ಯವಾಗಿದೆ.',
      ml: 'മരുന്ന് പരിശോധന: അമോക്സിസിലിൻ 500 മി.ഗ്രാം (ഷെഡ്യൂൾ H), അത്താഴത്തിന് ശേഷം 1 കാപ്സ്യൂൾ; MRP ₹148.00, നവംബർ 2027 വരെ സാധുതയുണ്ട്.',
    },
    chipReplies: {
      'Read the capsule strength, dosage, MRP and expiry date.': {
        en: 'Amoxicillin 500 mg (Schedule H): take 1 capsule after dinner. MRP Rs 148, expires Nov 2027.',
        hi: 'एमोक्सिसिलिन 500 मिग्रा (शेड्यूल H): रात के खाने के बाद 1 कैप्सूल लें। MRP ₹148, समाप्ति नवंबर 2027।',
        ta: 'அமோக்ஸிசிலின் 500 மி.கி (Schedule H): இரவு உணவுக்குப் பின் 1 கேப்சூல். MRP ₹148, முடிவு நவம்பர் 2027.',
        te: 'అమోక్సిసిలిన్ 500 మి.గ్రా (షెడ్యూల్ H): రాత్రి భోజనం తర్వాత 1 క్యాప్సూల్. MRP ₹148, గడువు నవంబర్ 2027.',
      },
      'Is the medicine strip within its expiry period?': {
        en: 'Valid through November 2027 (EXP 11/2027) — safe from expiry date standpoint.',
        hi: 'यह दवा स्ट्रिप नवंबर 2027 (EXP 11/2027) तक मान्य है — उपयोग की अवधि सुरक्षित है।',
        ta: 'நவம்பர் 2027 (EXP 11/2027) வரை செல்லுபடியாகும் — காலாவதி ஆகவில்லை.',
        te: 'నవంబర్ 2027 (EXP 11/2027) వరకు చెల్లుతుంది — గడువు తీరలేదు.',
      },
      'What is the printed MRP ceiling for this strip?': {
        en: 'Maximum Retail Price printed on the strip is Rs 148.00 inclusive of taxes.',
        hi: 'स्ट्रिप पर छपा अधिकतम खुदरा मूल्य (MRP) सभी करों सहित ₹148.00 है।',
        ta: 'இதன் மீது அச்சிடப்பட்ட அதிகபட்ச சில்லறை விலை (MRP) வரிகள் உட்பட ₹148.00 ஆகும்.',
        te: 'స్ట్రిప్‌పై ముద్రించిన గరిష్ట చిల్లర ధర (MRP) పన్నులతో కలిపి ₹148.00.',
      },
    },
  },
  logistics_warehouse: {
    insights: {
      en: 'Dispatch Verified: Supplier GSTIN 27AAACM1234F1Z5 valid · Route COLD-CHAIN-40 (LR MUM-88412) to Pune Bay B7 by 18:00.',
      hi: 'डिस्पैच सत्यापित: आपूर्तिकर्ता GSTIN 27AAACM1234F1Z5 मान्य है · रूट COLD-CHAIN-40 (LR MUM-88412) शाम 18:00 तक पुणे बे B7 पर भेजें।',
      ta: 'அனுப்புதல் சரிபார்க்கப்பட்டது: GSTIN 27AAACM1234F1Z5 சரியானது · COLD-CHAIN-40 (LR MUM-88412) மாலை 18:00க்குள் புனே பே B7-க்கு அனுப்பவும்.',
      te: 'డిస్పాచ్ నిర్ధారించబడింది: సరఫరాదారు GSTIN 27AAACM1234F1Z5 చెల్లుతుంది · COLD-CHAIN-40 (LR MUM-88412) సాయంత్రం 18:00 లోగా పుణే బే B7 కు పంపండి.',
      gu: 'ડિસ્પેચ ચકાસાયું: સપ્લાયર GSTIN 27AAACM1234F1Z5 માન્ય છે · COLD-CHAIN-40 (LR MUM-88412) સાંજે 18:00 સુધીમાં પુણે બે B7 પર મોકલો.',
      mr: 'रवानगी तपासली: पुरवठादार GSTIN 27AAACM1234F1Z5 वैध · COLD-CHAIN-40 (LR MUM-88412) सायंकाळी 18:00 पर्यंत पुणे बे B7 वर पाठवा.',
      bn: 'ডিসপ্যাচ যাচাইকৃত: সরবরাহকারী GSTIN 27AAACM1234F1Z5 বৈধ · COLD-CHAIN-40 (LR MUM-88412) 18:00-এর মধ্যে পুনে বে B7-এ পাঠান।',
      kn: 'ರವಾನೆ ಪರಿಶೀಲಿಸಲಾಗಿದೆ: ಪೂರೈಕೆದಾರ GSTIN 27AAACM1234F1Z5 ಮಾನ್ಯವಾಗಿದೆ · COLD-CHAIN-40 (LR MUM-88412) 18:00 ರೊಳಗೆ ಪುಣೆ ಬೇ B7 ಗೆ ಕಳುಹಿಸಿ.',
      ml: 'ഡിസ്പാച്ച് സ്ഥിരീകരിച്ചു: GSTIN 27AAACM1234F1Z5 സാധുവാണ് · COLD-CHAIN-40 (LR MUM-88412) 18:00-നകം പൂനെ ബേ B7-ലേക്ക് അയയ്ക്കുക.',
    },
    chipReplies: {
      'Verify the supplier GSTIN checksum in view.': {
        en: 'GSTIN 27AAACM1234F1Z5 passes Mod-36 checksum verification for Maharashtra state code 27.',
        hi: 'GSTIN 27AAACM1234F1Z5 महाराष्ट्र राज्य कोड 27 के लिए Mod-36 चेकसम सत्यापन में पूरी तरह वैध है।',
        ta: 'GSTIN 27AAACM1234F1Z5 மகாராஷ்டிரா மாநிலக் குறியீடு 27-க்கான Mod-36 சரிபார்ப்பில் தேர்ச்சி பெற்றுள்ளது.',
        te: 'GSTIN 27AAACM1234F1Z5 మహారాష్ట్ర రాష్ట్ర కోడ్ 27 కోసం Mod-36 చెక్‌సమ్ నిర్ధారణలో చెల్లుతుంది.',
      },
      'Which bay receives lorry receipt MUM-88412?': {
        en: 'Move COLD-CHAIN-40 pallet under LR MUM-88412 directly to Pune Dispatch Bay B7.',
        hi: 'LR MUM-88412 के अंतर्गत COLD-CHAIN-40 पैलेट को सीधे पुणे डिस्पैच बे B7 पर ले जाएं।',
        ta: 'LR MUM-88412 கீழுள்ள COLD-CHAIN-40 பேலட்டை நேரடியாக புனே டிஸ்பாட்ச் பே B7-க்கு நகர்த்தவும்.',
        te: 'LR MUM-88412 కింద COLD-CHAIN-40 ప్యాలెట్‌ను నేరుగా పుణే డిస్పాచ్ బే B7 కు తరలించండి.',
      },
      'When does the Pune Hub cold-chain dispatch close?': {
        en: 'Scheduled Pune Hub cold-chain dispatch cutoff is 18:00 IST.',
        hi: 'पुणे हब कोल्ड-चेन डिस्पैच का निर्धारित समय शाम 18:00 IST है।',
        ta: 'புனே ஹப் குளிர்சாதன அனுப்புதல் கடைசி நேரம் மாலை 18:00 IST ஆகும்.',
        te: 'పుణే హబ్ కోల్డ్-చైన్ డిస్పాచ్ ముగింపు సమయం సాయంత్రం 18:00 IST.',
      },
    },
  },
  conference_captions: {
    insights: {
      en: 'Bridge Live: Plenary Session B is connected on Room VS-K9CN across all 22 scheduled Indian languages + English.',
      hi: 'ब्रिज लाइव: पूर्ण सत्र B रूम VS-K9CN पर सभी 22 अनुसूचित भारतीय भाषाओं + अंग्रेज़ी में जुड़ा हुआ है।',
      ta: 'பாலம் நேரலை: Plenary Session B அறை VS-K9CN வழியே 22 இந்திய மொழிகள் + ஆங்கிலத்தில் இணைக்கப்பட்டுள்ளது.',
      te: 'బ్రిడ్జ్ లైవ్: ప్లీనరీ సెషన్ B రూమ్ VS-K9CN లో 22 భారతీయ భాషలు + ఇంగ్లీష్‌లో అనుసంధానమైంది.',
      gu: 'બ્રિજ લાઇવ: પૂર્ણ સત્ર B રૂમ VS-K9CN પર તમામ 22 ભારતીય ભાષાઓ + અંગ્રેજીમાં જોડાયેલું છે.',
      mr: 'ब्रिज लाइव्ह: पूर्ण सत्र B रूम VS-K9CN वर सर्व 22 भारतीय भाषा + इंग्रजीत जोडलेले आहे.',
      bn: 'ব্রিজ লাইভ: প্লেনারি সেশন B রুম VS-K9CN-এ সকল ২২টি ভারতীয় ভাষা + ইংরেজিতে সংযুক্ত।',
      kn: 'ಬ್ರಿಡ್ಜ್ ಲೈವ್: ಪ್ಲೀನರಿ ಸೆಷನ್ B ರೂಮ್ VS-K9CN ನಲ್ಲಿ 22 ಭಾರತೀಯ ಭಾಷೆಗಳು + ಇಂಗ್ಲಿಷ್‌ನಲ್ಲಿ ಸಂಪರ್ಕಗೊಂಡಿದೆ.',
      ml: 'ബ്രിഡ്ജ് ലൈവ്: പ്ലീനറി സെഷൻ B റൂം VS-K9CN വഴി 22 ഇന്ത്യൻ ഭാഷകളിലും ഇംഗ്ലീഷിലും ബന്ധിപ്പിച്ചിരിക്കുന്നു.',
    },
    chipReplies: {
      'Which Bridge Room code is active for Plenary Session B?': {
        en: 'Bridge Room VS-K9CN is live for multi-speaker translation inside Plenary Session B.',
        hi: 'पूर्ण सत्र B में बहु-वक्ता अनुवाद के लिए ब्रिज रूम VS-K9CN लाइव है।',
        ta: 'Plenary Session B-இல் பல பேச்சாளர் மொழிபெயர்ப்புக்கு பிரிட்ஜ் அறை VS-K9CN நேரலையில் உள்ளது.',
        te: 'ప్లీనరీ సెషన్ B లో బహుళ-వక్తల అనువాదం కోసం బ్రిడ్జ్ రూమ్ VS-K9CN లైవ్‌లో ఉంది.',
      },
      'How many languages can delegates follow simultaneously?': {
        en: 'All 22 scheduled Indian languages plus English run concurrently with O(1) translation dedup.',
        hi: 'सभी 22 अनुसूचित भारतीय भाषाएँ और अंग्रेज़ी O(1) अनुवाद डिडप के साथ एक साथ चलती हैं।',
        ta: '22 இந்திய மொழிகளும் ஆங்கிலமும் O(1) நகல் தவிர்ப்புடன் ஒரே நேரத்தில் இயங்குகின்றன.',
        te: 'అన్ని 22 షెడ్యూల్డ్ భారతీయ భాషలు మరియు ఇంగ్లీష్ O(1) డీడప్‌తో ఒకేసారి నడుస్తాయి.',
      },
      'Summarize the latest speaker turn on stage.': {
        en: 'Delegates approved open-weights sovereign edge deployment for Q3.',
        hi: 'प्रतिनिधियों ने Q3 के लिए ओपन-वेट्स संप्रभु एज परिनियोजन को मंजूरी दी।',
        ta: 'Q3-க்கான திறந்த-எடை தன்னாட்சி எட்ஜ் பயன்பாட்டிற்கு பிரதிநிதிகள் ஒப்புதல் அளித்தனர்.',
        te: 'Q3 కోసం ఓపెన్-వెయిట్స్ సావరిన్ ఎడ్జ్ విస్తరణకు ప్రతినిధులు ఆమోదం తెలిపారు.',
      },
    },
  },
};

export function resolveLocalizedScenarioInsight(
  scenarioId: SmartFrameScenarioId,
  targetLang: string,
  liveOverride?: string,
): string {
  if (liveOverride && liveOverride.trim()) {
    return liveOverride;
  }
  const code = targetLang.trim().toLowerCase() as LocalizedScenarioLang;
  const map = LOCALIZED_SCENARIO_COPY[scenarioId]?.insights;
  return map?.[code] ?? map?.en ?? '';
}

export function resolveLocalizedChipReply(
  scenarioId: SmartFrameScenarioId,
  question: string,
  targetLang: string,
  fallbackEnglish: string,
  liveOverride?: string,
): string {
  if (liveOverride && liveOverride.trim()) {
    return liveOverride;
  }
  const code = targetLang.trim().toLowerCase() as LocalizedScenarioLang;
  const byLang = LOCALIZED_SCENARIO_COPY[scenarioId]?.chipReplies[question];
  return byLang?.[code] ?? byLang?.en ?? fallbackEnglish;
}
