import 'package:material_ui/material_ui.dart';

import '../../models/s2s_models.dart';

enum PhraseCategory {
  medical('medical', 'Hospital OPD', Icons.local_hospital_outlined),
  travel('travel', 'Auto & Travel', Icons.directions_transit_outlined),
  emergency('emergency', 'Emergency', Icons.emergency_outlined),
  market('market', 'Market & UPI', Icons.qr_code_2_rounded);

  const PhraseCategory(this.id, this.label, this.icon);
  final String id;
  final String label;
  final IconData icon;
}

class QuickPhraseItem {
  const QuickPhraseItem({
    required this.id,
    required this.category,
    required this.englishText,
    required this.translations,
  });

  final String id;
  final PhraseCategory category;
  final String englishText;
  final Map<String, String> translations;

  String textForLang(String code) {
    final norm = code.trim().toLowerCase();
    return translations[norm] ?? translations['hi'] ?? englishText;
  }
}

const List<QuickPhraseItem> kOfflineQuickPhrases = <QuickPhraseItem>[
  QuickPhraseItem(
    id: 'opd_pain',
    category: PhraseCategory.medical,
    englishText: 'Please check blood pressure and direct me to the OPD counter.',
    translations: <String, String>{
      'en': 'Please check blood pressure and direct me to the OPD counter.',
      'hi': 'कृपया ब्लड प्रेशर जांचें और मुझे OPD काउंटर का रास्ता बताएं।',
      'ta': 'தயவுசெய்து இரத்த அழுத்தத்தைச் சரிபார்த்து OPD கவுண்டருக்கு வழி காட்டுங்கள்.',
      'te': 'దయచేసి రక్తపోటు పరీక్షించి OPD కౌంటర్‌కు దారి చూపండి.',
      'bn': 'অনুগ্রহ করে রক্তচাপ পরীক্ষা করুন এবং আমাকে OPD কাউন্টারের পথ দেখান।',
      'mr': 'कृपया रक्तदाब तपासा आणि मला OPD काउंटरकडे मार्ग दाखवा.',
      'kn': 'ದಯವಿಟ್ಟು ರಕ್ತದೊತ್ತಡವನ್ನು ಪರೀಕ್ಷಿಸಿ ಮತ್ತು OPD ಕೌಂಟರ್‌ಗೆ ದಾರಿ ತೋರಿಸಿ.',
      'gu': 'કૃપા કરીને બ્લડ પ્રેશર તપાસો અને મને OPD કાઉન્ટર તરફ દોરો.',
      'ml': 'ദയവായി രക്തസമ്മർദ്ദം പരിശോധിച്ച് OPD കൗണ്ടറിലേക്ക് വഴി കാണിക്കൂ.',
    },
  ),
  QuickPhraseItem(
    id: 'opd_allergy',
    category: PhraseCategory.medical,
    englishText: 'I have a medicine allergy; please check before giving an injection.',
    translations: <String, String>{
      'en': 'I have a medicine allergy; please check before giving an injection.',
      'hi': 'मुझे दवा से एलर्जी है; कृपया इंजेक्शन लगाने से पहले जांच लें।',
      'ta': 'எனக்கு மருந்து அலர்ஜி உள்ளது; ஊசி போடுவதற்கு முன் சரிபார்க்கவும்.',
      'te': 'నాకు మందుల అలర్జీ ఉంది; ఇంజెక్షన్ ఇచ్చే ముందు తనిఖీ చేయండి.',
      'bn': 'আমার ওষুধে অ্যালার্জি আছে; ইনজেকশন দেওয়ার আগে দয়া করে দেখে নিন।',
      'mr': 'मला औषधाची अ‍ॅलर्जी आहे; कृपया इंजेक्शन देण्यापूर्वी तपासा.',
      'kn': 'ನನಗೆ ಔಷಧದ ಅಲರ್ಜಿ ಇದೆ; ಇಂಜೆಕ್ಷನ್ ನೀಡುವ ಮೊದಲು ದಯವಿಟ್ಟು ಪರಿಶೀಲಿಸಿ.',
    },
  ),
  QuickPhraseItem(
    id: 'travel_station',
    category: PhraseCategory.travel,
    englishText: 'How much is the fare to the railway station?',
    translations: <String, String>{
      'en': 'How much is the fare to the railway station?',
      'hi': 'रेलवे स्टेशन तक का किराया कितना है?',
      'ta': 'ரயில் நிலையத்திற்கு எவ்வளவு கட்டணம்?',
      'te': 'రైల్వే స్టేషన్‌కు ఛార్జీ ఎంత?',
      'bn': 'রেলওয়ে স্টেশনে যেতে ভাড়া কত?',
      'mr': 'रेल्वे स्थानकापर्यंत भाडे किती आहे?',
      'kn': 'ರೈಲ್ವೆ ನಿಲ್ದಾಣಕ್ಕೆ ದರ ಎಷ್ಟು?',
      'gu': 'રેલ્વે સ્ટેશન સુધીનું ભાડું કેટલું છે?',
      'ml': 'റെയിൽവേ സ്റ്റേഷനിലേക്ക് ചാർജ് എത്രയാണ്?',
    },
  ),
  QuickPhraseItem(
    id: 'travel_platform',
    category: PhraseCategory.travel,
    englishText: 'Which platform will this PNR train arrive on?',
    translations: <String, String>{
      'en': 'Which platform will this PNR train arrive on?',
      'hi': 'यह PNR वाली ट्रेन किस प्लेटफ़ॉर्म पर आएगी?',
      'ta': 'இந்த PNR ரயில் எந்த நடைமேடையில் வரும்?',
      'te': 'ఈ PNR రైలు ఏ ప్లాట్‌ఫారమ్‌పై వస్తుంది?',
      'bn': 'এই PNR ট্রেনটি কোন প্ল্যাটফর্মে আসবে?',
      'mr': 'ही PNR गाडी कोणत्या प्लॅटफॉर्मवर येईल?',
      'kn': 'ಈ PNR ರೈಲು ಯಾವ ಪ್ಲಾಟ್‌ಫಾರ್ಮ್‌ಗೆ ಬರುತ್ತದೆ?',
    },
  ),
  QuickPhraseItem(
    id: 'emergency_help',
    category: PhraseCategory.emergency,
    englishText: 'This is a medical emergency. Please call 108 or an ambulance immediately.',
    translations: <String, String>{
      'en': 'This is a medical emergency. Please call 108 or an ambulance immediately.',
      'hi': 'यह मेडिकल इमरजेंसी है। कृपया तुरंत 108 या एम्बुलेंस बुलाएं।',
      'ta': 'இது மருத்துவ அவசரநிலை. உடனடியாக 108 அல்லது ஆம்புலன்ஸை அழைக்கவும்.',
      'te': 'ఇది వైద్య అత్యవసర పరిస్థితి. దయచేసి వెంటనే 108 లేదా అంబులెన్స్‌కు కాల్ చేయండి.',
      'bn': 'এটি জরুরি চিকিৎসা অবস্থা। অনুগ্রহ করে অবিলম্বে 108 বা অ্যাম্বুলেন্স ডাকুন।',
      'mr': 'ही वैद्यकीय आणीबाणी आहे. कृपया ताबडतोब 108 किंवा रुग्णवाहिका बोलवा.',
      'kn': 'ಇದು ವೈದ್ಯಕೀಯ ತುರ್ತುಸ್ಥಿತಿ. ದಯವಿಟ್ಟು ತಕ್ಷಣ 108 ಅಥವಾ ಆಂಬ್ಯುಲೆನ್ಸ್ ಕರೆಯಿರಿ.',
    },
  ),
  QuickPhraseItem(
    id: 'market_upi',
    category: PhraseCategory.market,
    englishText: 'Can I pay using UPI QR code? Please share the total bill.',
    translations: <String, String>{
      'en': 'Can I pay using UPI QR code? Please share the total bill.',
      'hi': 'क्या मैं UPI QR कोड से भुगतान कर सकता हूँ? कृपया कुल बिल बताएं।',
      'ta': 'UPI QR குறியீடு மூலம் பணம் செலுத்தலாமா? மொத்த பில்லைச் சொல்லுங்கள்.',
      'te': 'నేను UPI QR కోడ్ ద్వారా చెల్లించవచ్చా? దయచేసి మొత్తం బిల్లు చెప్పండి.',
      'bn': 'আমি কি UPI QR কোড দিয়ে পেমেন্ট করতে পারি? মোট বিল কত বলুন।',
      'mr': 'मी UPI QR कोडद्वारे पैसे देऊ शकतो का? कृपया एकूण बिल सांगा.',
      'kn': 'ನಾನು UPI QR ಕೋಡ್ ಮೂಲಕ ಪಾವತಿಸಬಹುದೇ? ದಯವಿಟ್ಟು ಒಟ್ಟು ಬಿಲ್ ತಿಳಿಸಿ.',
    },
  ),
];

Future<void> showQuickPhraseboardSheet(
  BuildContext context, {
  required LanguageInfo targetLanguage,
  required void Function(QuickPhraseItem phrase, String localizedTargetText) onSelectPhrase,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    backgroundColor: Colors.transparent,
    builder: (ctx) => _QuickPhraseboardSheet(
      targetLanguage: targetLanguage,
      onSelectPhrase: (phrase, localized) {
        Navigator.of(ctx).pop();
        onSelectPhrase(phrase, localized);
      },
    ),
  );
}

class _QuickPhraseboardSheet extends StatefulWidget {
  const _QuickPhraseboardSheet({
    required this.targetLanguage,
    required this.onSelectPhrase,
  });

  final LanguageInfo targetLanguage;
  final void Function(QuickPhraseItem phrase, String localizedTargetText) onSelectPhrase;

  @override
  State<_QuickPhraseboardSheet> createState() => _QuickPhraseboardSheetState();
}

class _QuickPhraseboardSheetState extends State<_QuickPhraseboardSheet> {
  PhraseCategory? _selected;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final items = _selected == null
        ? kOfflineQuickPhrases
        : kOfflineQuickPhrases.where((p) => p.category == _selected).toList(growable: false);

    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 680, maxHeight: 620),
        child: Material(
          color: scheme.surface,
          borderRadius: const BorderRadius.vertical(top: Radius.circular(24)),
          clipBehavior: Clip.antiAlias,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 14, 16, 10),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Center(
                      child: Container(
                        width: 40,
                        height: 4,
                        decoration: BoxDecoration(
                          color: scheme.outline,
                          borderRadius: BorderRadius.circular(2),
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    Row(
                      children: <Widget>[
                        Icon(Icons.bolt_rounded, color: scheme.secondary),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            'Offline Quick Phraseboard · ${widget.targetLanguage.nativeName}',
                            style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700),
                          ),
                        ),
                        IconButton(
                          onPressed: () => Navigator.of(context).pop(),
                          icon: const Icon(Icons.close),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 8,
                      runSpacing: 6,
                      children: <Widget>[
                        FilterChip(
                          key: const Key('phrase_cat_all'),
                          label: const Text('All'),
                          selected: _selected == null,
                          onSelected: (_) => setState(() => _selected = null),
                        ),
                        for (final cat in PhraseCategory.values)
                          FilterChip(
                            key: Key('phrase_cat_${cat.id}'),
                            avatar: Icon(cat.icon, size: 16),
                            label: Text(cat.label),
                            selected: _selected == cat,
                            onSelected: (_) => setState(() => _selected = cat),
                          ),
                      ],
                    ),
                  ],
                ),
              ),
              const Divider(height: 1),
              Expanded(
                child: ListView.separated(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 20),
                  itemCount: items.length,
                  separatorBuilder: (_, __) => const SizedBox(height: 8),
                  itemBuilder: (context, idx) {
                    final item = items[idx];
                    final localized = item.textForLang(widget.targetLanguage.code);
                    return Card(
                      child: InkWell(
                        key: Key('quick_phrase_tile_${item.id}'),
                        borderRadius: BorderRadius.circular(14),
                        onTap: () => widget.onSelectPhrase(item, localized),
                        child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: <Widget>[
                              Row(
                                children: <Widget>[
                                  Icon(item.category.icon, size: 16, color: scheme.secondary),
                                  const SizedBox(width: 6),
                                  Expanded(
                                    child: Text(
                                      item.category.label,
                                      style: TextStyle(
                                        fontSize: 11.5,
                                        fontWeight: FontWeight.w700,
                                        color: scheme.secondary,
                                      ),
                                    ),
                                  ),
                                  Icon(Icons.volume_up_rounded, size: 18, color: scheme.primary),
                                ],
                              ),
                              const SizedBox(height: 6),
                              Text(
                                item.englishText,
                                style: TextStyle(
                                  fontSize: 12.5,
                                  color: scheme.onSurface.withValues(alpha: 0.72),
                                ),
                              ),
                              const SizedBox(height: 6),
                              Directionality(
                                textDirection: widget.targetLanguage.textDirection,
                                child: Text(
                                  localized,
                                  style: const TextStyle(
                                    fontSize: 16,
                                    fontWeight: FontWeight.w700,
                                    height: 1.35,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    );
                  },
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
