import 'dart:async';
import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../audio/audio_pipeline.dart';
import '../audio/web_audio_bridge.dart';
import '../models/s2s_models.dart';
import '../network/doc_file_bridge.dart';
import '../network/document_ai_client.dart';
import '../storage/app_settings.dart';

enum _DocResultView {
  translated,
  markdown,
  tables,
  jsonHtml,
}

/// Sarvam-parity + Voice Read-Aloud Document Intelligence workspace (`Docs` tab).
class DocumentAiScreen extends StatefulWidget {
  const DocumentAiScreen({
    super.key,
    required this.targetMatch,
    required this.settingsStore,
    required this.offlinePrivacyOnly,
    required this.onOpenHometownPicker,
    this.docClient,
    this.fileBridge,
    this.audioBridge,
  });

  final HometownMatch targetMatch;
  final AppSettingsStore settingsStore;
  final bool offlinePrivacyOnly;
  final VoidCallback onOpenHometownPicker;
  final DocumentAiClient? docClient;
  final DocFileBridge? fileBridge;
  final WebAudioBridge? audioBridge;

  @override
  State<DocumentAiScreen> createState() => _DocumentAiScreenState();
}

class _DocumentAiScreenState extends State<DocumentAiScreen> {
  late final DocumentAiClient _docClient = widget.docClient ?? DocumentAiClient();
  late final DocFileBridge _fileBridge = widget.fileBridge ?? createDocFileBridge();
  late final WebAudioBridge _audioBridge = widget.audioBridge ?? createWebAudioBridge();
  late final ProgressiveAudioPlayer _player = ProgressiveAudioPlayer(bridge: _audioBridge);

  final TextEditingController _pasteCtrl = TextEditingController();

  late SpeechDomain _domain = widget.settingsStore.value.domain;
  bool _redactPii = true;
  bool _translate = true;
  bool _showPasteComposer = false;
  bool _isProcessing = false;
  bool _isSynthesizingSpeech = false;
  bool _isSpeaking = false;
  String? _statusNotice;
  String? _errorNotice;
  DocumentAiResult? _result;
  _DocResultView _viewMode = _DocResultView.translated;

  @override
  void dispose() {
    _pasteCtrl.dispose();
    _player.stopAndFlush();
    if (widget.audioBridge == null) {
      unawaited(_audioBridge.dispose());
    }
    if (widget.docClient == null) {
      _docClient.dispose();
    }
    super.dispose();
  }

  Future<void> _pickAndProcess({required bool captureCamera}) async {
    if (!_fileBridge.isFilePickerSupported) {
      setState(() {
        _showPasteComposer = true;
        _errorNotice = null;
        _statusNotice = captureCamera
            ? 'Direct camera picker runs natively in the Web PWA. Paste text or tap a Sample Document below here.'
            : 'File dialog picker runs in the Web PWA. Paste text or tap a Sample Document below to extract immediately.';
      });
      return;
    }

    setState(() {
      _errorNotice = null;
      _statusNotice = null;
    });

    try {
      final picked = await _fileBridge.pickFile(captureCamera: captureCamera);
      if (picked == null || !mounted) {
        return;
      }
      await _processBytes(
        bytes: picked.bytes,
        filename: picked.filename,
      );
    } catch (err) {
      if (!mounted) return;
      setState(() {
        _errorNotice = err.toString();
      });
    }
  }

  Future<void> _runSampleDocument(SampleIndianDocument sample) async {
    _pasteCtrl.text = sample.rawText;
    setState(() {
      _domain = sample.domain;
      _errorNotice = null;
      _statusNotice = null;
    });
    final bytes = Uint8List.fromList(utf8.encode(sample.rawText));
    await _processBytes(
      bytes: bytes,
      filename: sample.filename,
      sampleId: sample.id,
    );
  }

  Future<void> _processPastedText() async {
    final text = _pasteCtrl.text.trim();
    if (text.isEmpty) {
      setState(() {
        _errorNotice = 'Paste or enter document text first, or tap one of the Sample Documents.';
      });
      return;
    }
    final bytes = Uint8List.fromList(utf8.encode(text));
    await _processBytes(
      bytes: bytes,
      filename: 'pasted_document.txt',
    );
  }

  static String _friendlyDocError(Object err, String backendUrl) {
    final raw = err.toString();
    final host = Uri.tryParse(backendUrl.trim())?.host ?? '';
    final targetLabel = host.isNotEmpty ? host : 'the configured server';
    if (raw.contains('Failed to fetch') ||
        raw.contains('ClientException') ||
        raw.contains('SocketException') ||
        raw.contains('TimeoutException')) {
      return 'Could not connect to Document AI server ($targetLabel) — the Quick Tunnel URL may have restarted. '
          'Open the latest ?backend= link from your VaaniSetu terminal (or paste text / tap a Sample Doc below).';
    }
    return raw.replaceFirst(RegExp(r'^Bad state:\s*'), '');
  }

  Future<void> _processBytes({
    required Uint8List bytes,
    required String filename,
    String? sampleId,
  }) async {
    _player.stopAndFlush();
    setState(() {
      _isProcessing = true;
      _isSpeaking = false;
      _errorNotice = null;
      _statusNotice = 'Analyzing $filename cleanly in RAM...';
    });

    final settings = widget.settingsStore.value;
    try {
      final res = await _docClient.processDocument(
        backendUrl: settings.backendWsUrl,
        bytes: bytes,
        filename: filename,
        targetLanguage: widget.targetMatch.language,
        domain: _domain,
        redactPii: _redactPii,
        translate: _translate,
        generateAudio: false,
        forceOfflineLocal: widget.offlinePrivacyOnly,
        apiKey: settings.apiKey,
        sampleId: sampleId,
      );
      if (!mounted) return;
      setState(() {
        _result = res;
        _isProcessing = false;
        _viewMode = _translate ? _DocResultView.translated : _DocResultView.markdown;
        _statusNotice = res.isOfflineFallback
            ? 'Processed locally in RAM (offline preview · 0 bytes saved on disk).'
            : 'Extracted & translated via Live RTX Document AI (${res.processingMs.toStringAsFixed(0)} ms · 0 bytes on disk).';
      });
    } catch (err) {
      if (!mounted) return;
      // If text upload failed against remote (e.g. cold tunnel), seamlessly degrade to local layout extractor
      final lower = filename.toLowerCase();
      if (lower.endsWith('.txt') || lower.endsWith('.md')) {
        final fallback = DocumentAiClient.processLocalTextFallback(
          rawText: utf8.decode(bytes, allowMalformed: true),
          filename: filename,
          targetLanguage: widget.targetMatch.language,
          domain: _domain,
          redactPii: _redactPii,
          translate: _translate,
          sampleId: sampleId,
        );
        setState(() {
          _result = fallback;
          _isProcessing = false;
          _viewMode = _translate ? _DocResultView.translated : _DocResultView.markdown;
          _statusNotice =
              'Live server unreachable. Showing instant offline layout & DPDP PII extraction.';
        });
        return;
      }
      setState(() {
        _isProcessing = false;
        _statusNotice = null;
        _errorNotice = _friendlyDocError(err, settings.backendWsUrl);
      });
    }
  }

  Future<void> _onReadAloudPressed() async {
    final result = _result;
    if (result == null) return;

    if (_isSpeaking) {
      _player.stopAndFlush();
      setState(() {
        _isSpeaking = false;
        _isSynthesizingSpeech = false;
        _statusNotice = 'Read-aloud stopped.';
      });
      return;
    }

    // Unlock browser Web Audio synchronously inside tap handler before any await.
    _player.unlock();
    final speechText = result.summaryForSpeech.trim().isNotEmpty
        ? result.summaryForSpeech.trim()
        : (result.translatedText.trim().isNotEmpty ? result.translatedText.trim() : result.rawText.trim());
    if (speechText.isEmpty) return;

    setState(() {
      _isSynthesizingSpeech = true;
      _errorNotice = null;
    });

    final settings = widget.settingsStore.value;
    final canCallRemote =
        !widget.offlinePrivacyOnly && settings.backendWsUrl.trim().isNotEmpty;

    if (!canCallRemote || result.isOfflineFallback) {
      _player.enqueuePcm16(buildWarmChimePcm16());
      setState(() {
        _isSynthesizingSpeech = false;
        _isSpeaking = true;
        _statusNotice =
            'Offline Read-Aloud preview active in ${widget.targetMatch.language.nativeName}. Connect Live RTX Server for full 24 kHz voice narration.';
      });
      return;
    }

    try {
      final wavBytes = result.audioWavBytes ??
          await _docClient.synthesizeSpeechWav(
            backendUrl: settings.backendWsUrl,
            text: speechText,
            targetLangCode: widget.targetMatch.language.code,
            apiKey: settings.apiKey,
          );
      if (!mounted) return;
      _player.enqueueWav(wavBytes);
      setState(() {
        _isSynthesizingSpeech = false;
        _isSpeaking = true;
        _statusNotice =
            'Reading document aloud in ${widget.targetMatch.language.nativeName} (24 kHz stream)...';
      });
    } catch (err) {
      if (!mounted) return;
      _player.enqueuePcm16(buildWarmChimePcm16());
      setState(() {
        _isSynthesizingSpeech = false;
        _isSpeaking = true;
        _statusNotice =
            'Voice stream fell back to local alert tone (${err.toString()}).';
      });
    }
  }

  Future<void> _copyToClipboard(String content, String label) async {
    await Clipboard.setData(ClipboardData(text: content));
    if (!mounted) return;
    setState(() {
      _statusNotice = '$label copied to clipboard.';
    });
  }

  Future<void> _downloadText(String content, String filename, String mimeType) async {
    final saved = await _fileBridge.saveExportFile(
      bytes: Uint8List.fromList(utf8.encode(content)),
      filename: filename,
      mimeType: mimeType,
    );
    if (!mounted) return;
    if (saved) {
      setState(() => _statusNotice = 'Downloaded $filename cleanly.');
    } else {
      await _copyToClipboard(content, filename);
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final lang = widget.targetMatch.language;

    return Scaffold(
      appBar: AppBar(
        title: const Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              'VaaniSetu Document AI',
              style: TextStyle(fontSize: 16.5, fontWeight: FontWeight.w700),
            ),
            Text(
              'PDF · Camera OCR · Tables · 22-Language Read Aloud',
              style: TextStyle(fontSize: 11.5, color: Colors.white70),
            ),
          ],
        ),
        actions: <Widget>[
          Padding(
            padding: const EdgeInsets.only(right: 12),
            child: ActionChip(
              key: const Key('doc_target_lang_chip'),
              avatar: const Icon(Icons.translate_rounded, size: 16),
              label: Text(
                '${lang.nativeName} · Change',
                style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
              ),
              onPressed: widget.onOpenHometownPicker,
            ),
          ),
        ],
      ),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 1080),
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  Container(
                    key: const Key('doc_ai_dpdp_banner'),
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                    decoration: BoxDecoration(
                      color: scheme.tertiaryContainer.withValues(alpha: 0.45),
                      borderRadius: BorderRadius.circular(12),
                      border: Border.all(color: scheme.tertiary.withValues(alpha: 0.35)),
                    ),
                    child: Row(
                      children: <Widget>[
                        Icon(Icons.shield_outlined, size: 18, color: scheme.tertiary),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Text(
                            'DPDP Zero-Storage Guarantee: 0 bytes written to disk. Aadhaar, UPI, Phone & PAN are redacted before translation.',
                            style: TextStyle(
                              fontSize: 12.5,
                              fontWeight: FontWeight.w600,
                              color: scheme.onSurface,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 14),
                  Card(
                    key: const Key('doc_ai_input_card'),
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Wrap(
                            spacing: 12,
                            runSpacing: 10,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: <Widget>[
                              DropdownMenu<SpeechDomain>(
                                key: const Key('doc_domain_dropdown'),
                                initialSelection: _domain,
                                label: const Text('Document Domain'),
                                dropdownMenuEntries: SpeechDomain.values
                                    .map(
                                      (d) => DropdownMenuEntry<SpeechDomain>(
                                        value: d,
                                        label: d.label,
                                      ),
                                    )
                                    .toList(growable: false),
                                onSelected: (val) {
                                  if (val != null) {
                                    setState(() => _domain = val);
                                  }
                                },
                              ),
                              FilterChip(
                                key: const Key('doc_pii_toggle'),
                                label: const Text('Mask PII (DPDP)'),
                                selected: _redactPii,
                                onSelected: (v) => setState(() => _redactPii = v),
                              ),
                              FilterChip(
                                key: const Key('doc_translate_toggle'),
                                label: Text('Translate → ${lang.nativeName}'),
                                selected: _translate,
                                onSelected: (v) => setState(() => _translate = v),
                              ),
                            ],
                          ),
                          const SizedBox(height: 14),
                          Wrap(
                            spacing: 10,
                            runSpacing: 10,
                            children: <Widget>[
                              FilledButton.icon(
                                key: const Key('doc_upload_btn'),
                                onPressed:
                                    _isProcessing ? null : () => _pickAndProcess(captureCamera: false),
                                icon: const Icon(Icons.upload_file_rounded, size: 18),
                                label: const Text('Upload PDF / Photo / Office'),
                              ),
                              FilledButton.tonalIcon(
                                key: const Key('doc_camera_btn'),
                                onPressed:
                                    _isProcessing ? null : () => _pickAndProcess(captureCamera: true),
                                icon: const Icon(Icons.document_scanner_rounded, size: 18),
                                label: const Text('Scan with Camera'),
                              ),
                              OutlinedButton.icon(
                                key: const Key('doc_paste_toggle_btn'),
                                onPressed: () =>
                                    setState(() => _showPasteComposer = !_showPasteComposer),
                                icon: const Icon(Icons.edit_note_rounded, size: 18),
                                label: Text(_showPasteComposer ? 'Hide Text Box' : 'Paste / Edit Text'),
                              ),
                            ],
                          ),
                          if (_showPasteComposer) ...<Widget>[
                            const SizedBox(height: 14),
                            TextField(
                              key: const Key('doc_paste_input'),
                              controller: _pasteCtrl,
                              minLines: 4,
                              maxLines: 8,
                              decoration: const InputDecoration(
                                border: OutlineInputBorder(),
                                labelText: 'Paste prescription, bill, notice or pipe table',
                                hintText:
                                    'Example:\nBP: 130/80 mmHg\n| Medicine | Dose |\n| Paracetamol | 1-0-1 |',
                              ),
                            ),
                            const SizedBox(height: 10),
                            Align(
                              alignment: Alignment.centerRight,
                              child: FilledButton.icon(
                                key: const Key('doc_process_paste_btn'),
                                onPressed: _isProcessing ? null : _processPastedText,
                                icon: const Icon(Icons.auto_awesome_rounded, size: 18),
                                label: const Text('Extract & Translate Text'),
                              ),
                            ),
                          ],
                          const SizedBox(height: 16),
                          Text(
                            'Instant Demo · One-Tap Indian Documents',
                            style: TextStyle(
                              fontSize: 13,
                              fontWeight: FontWeight.w700,
                              color: scheme.onSurface,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Wrap(
                            key: const Key('doc_samples_row'),
                            spacing: 10,
                            runSpacing: 10,
                            children: kSampleIndianDocuments.map((sample) {
                              return ActionChip(
                                key: Key('doc_sample_card_${sample.id}'),
                                avatar: const Icon(Icons.description_outlined, size: 16),
                                label: Text('${sample.title} · ${sample.domain.label}'),
                                onPressed: _isProcessing ? null : () => _runSampleDocument(sample),
                              );
                            }).toList(growable: false),
                          ),
                        ],
                      ),
                    ),
                  ),
                  if (_isProcessing) ...<Widget>[
                    const SizedBox(height: 12),
                    const LinearProgressIndicator(),
                  ],
                  if (_errorNotice != null) ...<Widget>[
                    const SizedBox(height: 12),
                    Material(
                      color: scheme.errorContainer,
                      borderRadius: BorderRadius.circular(12),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                        child: Row(
                          children: <Widget>[
                            Icon(Icons.error_outline, color: scheme.onErrorContainer),
                            const SizedBox(width: 10),
                            Expanded(
                              child: Text(
                                _errorNotice!,
                                style: TextStyle(color: scheme.onErrorContainer, fontSize: 13),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ],
                  if (_statusNotice != null) ...<Widget>[
                    const SizedBox(height: 12),
                    Material(
                      color: scheme.surfaceContainer,
                      borderRadius: BorderRadius.circular(12),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                        child: Text(
                          _statusNotice!,
                          style: TextStyle(fontSize: 12.5, color: scheme.onSurface),
                        ),
                      ),
                    ),
                  ],
                  if (_result != null) ...<Widget>[
                    const SizedBox(height: 16),
                    _buildResultCard(context, _result!, lang),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildResultCard(BuildContext context, DocumentAiResult res, LanguageInfo lang) {
    final scheme = Theme.of(context).colorScheme;
    final activeTables = res.translatedTables.isNotEmpty ? res.translatedTables : res.tables;
    final activeFields = res.translatedFields.isNotEmpty ? res.translatedFields : res.fields;
    final quality = res.imageQuality;
    final validation = res.validationReport;

    return Card(
      key: const Key('doc_ai_result_card'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Wrap(
              key: const Key('doc_quality_and_checks_strip'),
              spacing: 8,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                Chip(
                  key: const Key('doc_category_chip'),
                  avatar: const Icon(Icons.category_outlined, size: 15),
                  label: Text('${res.docCategory} · ${res.pageCount} pg'),
                ),
                Chip(
                  label: Text(res.ocrEngine),
                ),
                if (quality != null)
                  Chip(
                    key: const Key('doc_quality_badge'),
                    avatar: Icon(
                      quality.needsRetakeWarning
                          ? Icons.warning_amber_rounded
                          : Icons.auto_fix_high_rounded,
                      size: 15,
                      color: quality.needsRetakeWarning ? scheme.error : scheme.tertiary,
                    ),
                    label: Text(
                      quality.autoEnhanced
                          ? 'Clarity ${quality.postSharpnessScore.toInt()}/100 · Enhanced ✓'
                          : 'Clarity ${quality.postSharpnessScore.toInt()}/100 ✓',
                    ),
                  ),
                if (res.redactedCount > 0)
                  Chip(
                    key: const Key('doc_redacted_badge'),
                    avatar: Icon(Icons.verified_user_outlined, size: 15, color: scheme.tertiary),
                    label: Text('${res.redactedCount} PII Masked'),
                  ),
                const Chip(
                  label: Text('0 B stored on disk'),
                ),
              ],
            ),
            if (quality?.needsRetakeWarning == true) ...<Widget>[
              const SizedBox(height: 10),
              Container(
                key: const Key('doc_retake_warning_banner'),
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                decoration: BoxDecoration(
                  color: scheme.errorContainer.withValues(alpha: 0.45),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: const Text(
                  'Low scan sharpness detected — VaaniSetu enhanced glare/contrast automatically, though a steadier close-up photo is recommended for critical ID numbers.',
                  style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
                ),
              ),
            ],
            if (validation != null && validation.checks.isNotEmpty) ...<Widget>[
              const SizedBox(height: 10),
              Wrap(
                key: const Key('doc_validation_checks_wrap'),
                spacing: 8,
                runSpacing: 8,
                children: validation.checks.map((chk) {
                  return Tooltip(
                    message: chk.detail,
                    child: Chip(
                      key: Key('doc_check_${chk.id}'),
                      avatar: Icon(
                        chk.passed ? Icons.verified_outlined : Icons.info_outline_rounded,
                        size: 15,
                        color: chk.passed ? scheme.tertiary : scheme.error,
                      ),
                      label: Text(chk.label),
                    ),
                  );
                }).toList(growable: false),
              ),
            ],
            if (res.sceneDetails.isNotEmpty) ...<Widget>[
              const SizedBox(height: 10),
              Container(
                key: const Key('doc_scene_details_card'),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: scheme.primaryContainer.withValues(alpha: 0.28),
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: scheme.primary.withValues(alpha: 0.25)),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      'Picture & Visual Scene Analysis',
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        fontSize: 13,
                        color: scheme.primary,
                      ),
                    ),
                    const SizedBox(height: 4),
                    if ((res.sceneDetails['scene_summary'] as String? ?? '').isNotEmpty)
                      Text(
                        res.sceneDetails['scene_summary'].toString(),
                        style: const TextStyle(fontSize: 13),
                      ),
                    if ((res.sceneDetails['actionable_details'] as String? ?? '').isNotEmpty) ...<Widget>[
                      const SizedBox(height: 4),
                      Text(
                        'Key takeaway: ${res.sceneDetails['actionable_details']}',
                        style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600),
                      ),
                    ],
                  ],
                ),
              ),
            ],
            const SizedBox(height: 12),
            Container(
              key: const Key('doc_read_aloud_bar'),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: scheme.secondaryContainer.withValues(alpha: 0.4),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: scheme.secondary.withValues(alpha: 0.35)),
              ),
              child: LayoutBuilder(
                builder: (context, constraints) {
                  final compact = constraints.maxWidth < 520;
                  final labelRow = Row(
                    mainAxisSize: compact ? MainAxisSize.max : MainAxisSize.min,
                    children: <Widget>[
                      Icon(Icons.record_voice_over_rounded, color: scheme.secondary),
                      const SizedBox(width: 8),
                      Flexible(
                        child: Text(
                          'Listen in ${lang.nativeName} (24 kHz Voice Read-Aloud)',
                          style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5),
                        ),
                      ),
                    ],
                  );
                  final speakBtn = FilledButton.icon(
                    key: const Key('doc_read_aloud_btn'),
                    onPressed: _isSynthesizingSpeech ? null : _onReadAloudPressed,
                    icon: Icon(
                      _isSpeaking ? Icons.stop_circle_outlined : Icons.volume_up_rounded,
                      size: 18,
                    ),
                    label: Text(
                      _isSynthesizingSpeech
                          ? 'Preparing Voice...'
                          : (_isSpeaking ? 'Stop Reading' : 'Read Aloud (${lang.nativeName})'),
                    ),
                  );
                  if (compact) {
                    return Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: <Widget>[
                        labelRow,
                        const SizedBox(height: 10),
                        speakBtn,
                      ],
                    );
                  }
                  return Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: <Widget>[
                      Flexible(child: labelRow),
                      const SizedBox(width: 12),
                      speakBtn,
                    ],
                  );
                },
              ),
            ),
            const SizedBox(height: 14),
            Wrap(
              key: const Key('doc_view_tabs'),
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                ChoiceChip(
                  key: const Key('doc_tab_translated'),
                  label: Text('Translated (${lang.nativeName})'),
                  selected: _viewMode == _DocResultView.translated,
                  onSelected: (_) => setState(() => _viewMode = _DocResultView.translated),
                ),
                ChoiceChip(
                  key: const Key('doc_tab_markdown'),
                  label: const Text('Extracted (Markdown)'),
                  selected: _viewMode == _DocResultView.markdown,
                  onSelected: (_) => setState(() => _viewMode = _DocResultView.markdown),
                ),
                ChoiceChip(
                  key: const Key('doc_tab_tables'),
                  label: Text('Tables & Fields (${activeTables.length} / ${activeFields.length})'),
                  selected: _viewMode == _DocResultView.tables,
                  onSelected: (_) => setState(() => _viewMode = _DocResultView.tables),
                ),
                ChoiceChip(
                  key: const Key('doc_tab_json'),
                  label: const Text('JSON / HTML'),
                  selected: _viewMode == _DocResultView.jsonHtml,
                  onSelected: (_) => setState(() => _viewMode = _DocResultView.jsonHtml),
                ),
              ],
            ),
            const SizedBox(height: 14),
            if (_viewMode == _DocResultView.translated) ...<Widget>[
              SelectableText(
                res.translatedMarkdown.isNotEmpty
                    ? res.translatedMarkdown
                    : (res.translatedText.isNotEmpty ? res.translatedText : res.markdown),
                textDirection: lang.textDirection,
                style: const TextStyle(fontSize: 15, height: 1.5),
              ),
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                children: <Widget>[
                  OutlinedButton.icon(
                    onPressed: () => _copyToClipboard(res.translatedText, 'Translation'),
                    icon: const Icon(Icons.copy_rounded, size: 16),
                    label: const Text('Copy Translation'),
                  ),
                ],
              ),
            ] else if (_viewMode == _DocResultView.markdown) ...<Widget>[
              SelectableText(
                res.markdown.isNotEmpty ? res.markdown : res.rawText,
                style: const TextStyle(fontSize: 14, height: 1.45),
              ),
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: <Widget>[
                  OutlinedButton.icon(
                    onPressed: () => _copyToClipboard(res.markdown, 'Markdown'),
                    icon: const Icon(Icons.copy_rounded, size: 16),
                    label: const Text('Copy Markdown'),
                  ),
                  OutlinedButton.icon(
                    onPressed: () => _downloadText(
                      res.markdown,
                      '${res.filename}.extracted.md',
                      'text/markdown;charset=utf-8',
                    ),
                    icon: const Icon(Icons.download_rounded, size: 16),
                    label: const Text('Download .md'),
                  ),
                ],
              ),
            ] else if (_viewMode == _DocResultView.tables) ...<Widget>[
              if (activeFields.isNotEmpty) ...<Widget>[
                const Text(
                  'Extracted Key-Value Fields',
                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5),
                ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: activeFields.entries
                      .map(
                        (e) => Chip(
                          label: Text('${e.key}: ${e.value}'),
                        ),
                      )
                      .toList(growable: false),
                ),
                const SizedBox(height: 12),
              ],
              if (activeTables.isEmpty)
                const Text('No structured tables detected in this document.')
              else
                ...activeTables.map((table) {
                  return Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: SingleChildScrollView(
                      scrollDirection: Axis.horizontal,
                      child: DataTable(
                        columns: table.headers
                            .map((h) => DataColumn(label: Text(h)))
                            .toList(growable: false),
                        rows: table.rows
                            .map(
                              (row) => DataRow(
                                cells: List<DataCell>.generate(
                                  table.headers.length,
                                  (i) => DataCell(Text(i < row.length ? row[i] : '')),
                                ),
                              ),
                            )
                            .toList(growable: false),
                      ),
                    ),
                  );
                }),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: <Widget>[
                  OutlinedButton.icon(
                    key: const Key('doc_copy_csv_btn'),
                    onPressed: () => _copyToClipboard(
                      res.translatedCsv.isNotEmpty ? res.translatedCsv : res.csv,
                      'CSV',
                    ),
                    icon: const Icon(Icons.table_chart_outlined, size: 16),
                    label: const Text('Copy CSV'),
                  ),
                  OutlinedButton.icon(
                    key: const Key('doc_download_csv_btn'),
                    onPressed: () => _downloadText(
                      res.translatedCsv.isNotEmpty ? res.translatedCsv : res.csv,
                      '${res.filename}.tables.csv',
                      'text/csv;charset=utf-8',
                    ),
                    icon: const Icon(Icons.download_rounded, size: 16),
                    label: const Text('Download .csv'),
                  ),
                ],
              ),
            ] else ...<Widget>[
              SelectableText(
                const JsonEncoder.withIndent('  ').convert(res.toJson()),
                style: const TextStyle(fontSize: 12, fontFamily: 'monospace'),
              ),
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: <Widget>[
                  OutlinedButton.icon(
                    onPressed: () => _copyToClipboard(
                      const JsonEncoder.withIndent('  ').convert(res.toJson()),
                      'JSON',
                    ),
                    icon: const Icon(Icons.copy_rounded, size: 16),
                    label: const Text('Copy JSON'),
                  ),
                  OutlinedButton.icon(
                    onPressed: () => _downloadText(
                      const JsonEncoder.withIndent('  ').convert(res.toJson()),
                      '${res.filename}.extracted.json',
                      'application/json;charset=utf-8',
                    ),
                    icon: const Icon(Icons.download_rounded, size: 16),
                    label: const Text('Download .json'),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}
