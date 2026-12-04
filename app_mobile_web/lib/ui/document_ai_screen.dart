import 'dart:async';
import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../audio/audio_pipeline.dart';
import '../audio/web_audio_bridge.dart';
import '../models/s2s_models.dart';
import '../network/doc_file_bridge.dart';
import '../network/document_ai_client.dart';
import '../network/os_share_bridge.dart';
import '../storage/app_settings.dart';

enum _DocResultView {
  translated,
  sideBySide,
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
    this.incomingDocumentTrigger,
  });

  final HometownMatch targetMatch;
  final AppSettingsStore settingsStore;
  final bool offlinePrivacyOnly;
  final VoidCallback onOpenHometownPicker;
  final DocumentAiClient? docClient;
  final DocFileBridge? fileBridge;
  final WebAudioBridge? audioBridge;
  final ValueNotifier<OsSharedIntent?>? incomingDocumentTrigger;

  @override
  State<DocumentAiScreen> createState() => _DocumentAiScreenState();
}

class _DocumentAiScreenState extends State<DocumentAiScreen> {
  late final DocumentAiClient _docClient = widget.docClient ?? DocumentAiClient();
  late final DocFileBridge _fileBridge = widget.fileBridge ?? createDocFileBridge();
  late final WebAudioBridge _audioBridge = widget.audioBridge ?? createWebAudioBridge();
  late final ProgressiveAudioPlayer _player = ProgressiveAudioPlayer(bridge: _audioBridge);

  final TextEditingController _pasteCtrl = TextEditingController();
  final TextEditingController _qaCtrl = TextEditingController();

  late SpeechDomain _domain = widget.settingsStore.value.domain;
  DocSchemaMode _schemaMode = DocSchemaMode.auto;
  bool _redactPii = true;
  bool _translate = true;
  bool _showPasteComposer = false;
  bool _isProcessing = false;
  bool _isSynthesizingSpeech = false;
  bool _isSpeaking = false;
  bool _isAskingQa = false;
  bool _speakQaAnswer = false;
  String? _statusNotice;
  String? _errorNotice;
  DocumentAiResult? _result;
  DocumentQaResult? _qaResult;
  _DocResultView _viewMode = _DocResultView.translated;
  final Map<String, int?> _selectedBoxByDoc = <String, int?>{};
  final Map<String, int> _selectedPageByDoc = <String, int>{};
  bool _showSourcePreview = true;

  @override
  void dispose() {
    widget.incomingDocumentTrigger?.removeListener(_onIncomingSharedDocument);
    _pasteCtrl.dispose();
    _qaCtrl.dispose();
    _player.stopAndFlush();
    if (widget.audioBridge == null) {
      unawaited(_audioBridge.dispose());
    }
    if (widget.docClient == null) {
      _docClient.dispose();
    }
    super.dispose();
  }

  OsSharedIntent? _lastHandledDocIntent;

  @override
  void initState() {
    super.initState();
    widget.incomingDocumentTrigger?.addListener(_onIncomingSharedDocument);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        _onIncomingSharedDocument();
      }
    });
  }

  @override
  void didUpdateWidget(covariant DocumentAiScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.incomingDocumentTrigger != widget.incomingDocumentTrigger) {
      oldWidget.incomingDocumentTrigger?.removeListener(_onIncomingSharedDocument);
      widget.incomingDocumentTrigger?.addListener(_onIncomingSharedDocument);
      _onIncomingSharedDocument();
    }
  }

  void _onIncomingSharedDocument() {
    final intent = widget.incomingDocumentTrigger?.value;
    if (intent == null || identical(intent, _lastHandledDocIntent)) {
      return;
    }
    _lastHandledDocIntent = intent;
    final bytes = intent.bytes;
    if (bytes == null || bytes.isEmpty) {
      return;
    }
    unawaited(_processBytes(bytes: bytes, filename: intent.filename));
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
      _qaResult = null;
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
        schemaMode: _schemaMode,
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

  Future<void> _exportAndSave(String exportFormat, {bool preferTranslated = true}) async {
    final res = _result;
    if (res == null) return;
    final settings = widget.settingsStore.value;
    try {
      final bytes = await _docClient.exportDocument(
        backendUrl: settings.backendWsUrl,
        result: res,
        exportFormat: exportFormat,
        preferTranslated: preferTranslated,
        forceOfflineLocal: widget.offlinePrivacyOnly,
        apiKey: settings.apiKey,
      );
      if (!mounted) return;
      final mime = switch (exportFormat) {
        'docx' =>
          'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'html' => 'text/html;charset=utf-8',
        'csv' => 'text/csv;charset=utf-8',
        'json' => 'application/json;charset=utf-8',
        _ => 'text/markdown;charset=utf-8',
      };
      final ext = exportFormat == 'html' ? 'print.html' : exportFormat;
      final dlName = '${res.filename}.${res.targetLang}.$ext';
      final saved = await _fileBridge.saveExportFile(
        bytes: bytes,
        filename: dlName,
        mimeType: mime,
      );
      if (!mounted) return;
      setState(() {
        _errorNotice = null;
        _statusNotice = saved
            ? 'Downloaded $dlName cleanly (0 bytes retained on server).'
            : 'Exported $dlName cleanly in memory ($exportFormat).';
      });
    } catch (err) {
      if (!mounted) return;
      setState(() {
        _errorNotice = _friendlyDocError(err, settings.backendWsUrl);
      });
    }
  }

  Future<void> _askQuestion(String rawQuestion, {bool speak = false}) async {
    final res = _result;
    if (res == null) return;
    final question = rawQuestion.trim();
    if (question.length < 2) {
      setState(() {
        _errorNotice = 'Enter a question about this document first.';
      });
      return;
    }
    if (speak) {
      _player.unlock();
    }
    setState(() {
      _isAskingQa = true;
      _errorNotice = null;
    });
    final settings = widget.settingsStore.value;
    try {
      final qa = await _docClient.askDocumentQuestion(
        backendUrl: settings.backendWsUrl,
        result: res,
        question: question,
        targetLanguage: widget.targetMatch.language,
        speakAnswer: speak,
        forceOfflineLocal: widget.offlinePrivacyOnly,
        apiKey: settings.apiKey,
      );
      if (!mounted) return;
      if (qa.audioWavBytes != null && qa.audioWavBytes!.isNotEmpty) {
        _player.stopAndFlush();
        _player.enqueueWav(qa.audioWavBytes!);
      } else if (speak) {
        _player.stopAndFlush();
        _player.enqueuePcm16(buildWarmChimePcm16());
      }
      setState(() {
        _qaResult = qa;
        _isAskingQa = false;
        _statusNotice = qa.grounded
            ? 'Answered from extracted document content (${qa.quotes.length} grounded quote${qa.quotes.length == 1 ? '' : 's'}).'
            : 'Closest document summary returned.';
      });
    } catch (err) {
      if (!mounted) return;
      setState(() {
        _isAskingQa = false;
        _errorNotice = _friendlyDocError(err, settings.backendWsUrl);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final lang = widget.targetMatch.language;
    final isCompact = MediaQuery.sizeOf(context).width < 520;

    return Scaffold(
      appBar: AppBar(
        automaticallyImplyLeading: false,
        titleSpacing: 0,
        actions: const <Widget>[],
        title: Padding(
          padding: EdgeInsets.symmetric(horizontal: isCompact ? 12 : 16),
          child: Row(
            children: <Widget>[
              const Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: <Widget>[
                    Text(
                      'VaaniSetu Document AI',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 16.5, fontWeight: FontWeight.w700),
                    ),
                    Text(
                      'PDF · Camera OCR · Tables · 22-Language Read Aloud',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 11.5, color: Colors.white70),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 10),
              Flexible(
                flex: 0,
                child: Material(
                  color: Colors.white.withValues(alpha: 0.14),
                  borderRadius: BorderRadius.circular(20),
                  child: InkWell(
                    key: const Key('doc_target_lang_chip'),
                    borderRadius: BorderRadius.circular(20),
                    onTap: widget.onOpenHometownPicker,
                    child: Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: <Widget>[
                          const Icon(Icons.translate_rounded, size: 15, color: Colors.white),
                          const SizedBox(width: 6),
                          ConstrainedBox(
                            constraints: BoxConstraints(maxWidth: isCompact ? 130 : 210),
                            child: Text(
                              '${lang.nativeName} · Change',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: Colors.white,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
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
                              DropdownMenu<DocSchemaMode>(
                                key: const Key('doc_schema_dropdown'),
                                initialSelection: _schemaMode,
                                label: const Text('Extraction Schema'),
                                dropdownMenuEntries: DocSchemaMode.values
                                    .map(
                                      (s) => DropdownMenuEntry<DocSchemaMode>(
                                        value: s,
                                        label: s.label,
                                      ),
                                    )
                                    .toList(growable: false),
                                onSelected: (val) {
                                  if (val != null) {
                                    setState(() => _schemaMode = val);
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
                  key: const Key('doc_tab_side_by_side'),
                  label: const Text('Side-by-Side'),
                  selected: _viewMode == _DocResultView.sideBySide,
                  onSelected: (_) => setState(() => _viewMode = _DocResultView.sideBySide),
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
            if (res.pagePreviews.isNotEmpty ||
                res.boundingBoxes.isNotEmpty ||
                res.pageIndexSummary.isNotEmpty) ...<Widget>[
              _buildSourceGroundingPanel(context, res),
              const SizedBox(height: 14),
            ],
            if (_viewMode == _DocResultView.translated) ...<Widget>[
              _VaaniFormattedDocView(
                key: const Key('doc_formatted_translated'),
                markdownText: res.translatedMarkdown.isNotEmpty
                    ? res.translatedMarkdown
                    : (res.translatedText.isNotEmpty ? res.translatedText : res.markdown),
                textDirection: lang.textDirection,
              ),
              const SizedBox(height: 12),
              _buildExportActionStrip(res, preferTranslated: true),
            ] else if (_viewMode == _DocResultView.sideBySide) ...<Widget>[
              LayoutBuilder(
                builder: (context, constraints) {
                  final wide = constraints.maxWidth >= 780;
                  final origPane = Container(
                    key: const Key('doc_side_original_pane'),
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: scheme.surfaceContainerLow,
                      borderRadius: BorderRadius.circular(12),
                      border: Border.all(color: scheme.outline),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          'Original Extracted (${res.detectedFormat.toUpperCase()})',
                          style: TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w700,
                            color: scheme.primary,
                          ),
                        ),
                        const Divider(height: 14),
                        _VaaniFormattedDocView(
                          markdownText: res.markdown.isNotEmpty ? res.markdown : res.rawText,
                        ),
                      ],
                    ),
                  );
                  final txPane = Container(
                    key: const Key('doc_side_translated_pane'),
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: scheme.surfaceContainerLow,
                      borderRadius: BorderRadius.circular(12),
                      border: Border.all(color: scheme.secondary.withValues(alpha: 0.4)),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          'Translated (${lang.nativeName} · ${lang.name})',
                          style: TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w700,
                            color: scheme.secondary,
                          ),
                        ),
                        const Divider(height: 14),
                        _VaaniFormattedDocView(
                          markdownText: res.translatedMarkdown.isNotEmpty
                              ? res.translatedMarkdown
                              : (res.translatedText.isNotEmpty ? res.translatedText : res.markdown),
                          textDirection: lang.textDirection,
                        ),
                      ],
                    ),
                  );
                  if (wide) {
                    return Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Expanded(child: origPane),
                        const SizedBox(width: 12),
                        Expanded(child: txPane),
                      ],
                    );
                  }
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: <Widget>[
                      origPane,
                      const SizedBox(height: 12),
                      txPane,
                    ],
                  );
                },
              ),
              const SizedBox(height: 12),
              _buildExportActionStrip(res, preferTranslated: true),
            ] else if (_viewMode == _DocResultView.markdown) ...<Widget>[
              _VaaniFormattedDocView(
                key: const Key('doc_formatted_extracted'),
                markdownText: res.markdown.isNotEmpty ? res.markdown : res.rawText,
              ),
              const SizedBox(height: 12),
              _buildExportActionStrip(res, preferTranslated: false),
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
                  children: activeFields.entries.map((e) {
                    int? matchedIdx;
                    final keyLow = e.key.trim().toLowerCase();
                    final valLow = e.value.trim().toLowerCase();
                    for (var i = 0; i < res.boundingBoxes.length; i++) {
                      final box = res.boundingBoxes[i];
                      final fk = box.fieldKey.trim().toLowerCase();
                      final bt = box.text.trim().toLowerCase();
                      if ((fk.isNotEmpty && fk == keyLow) ||
                          (valLow.isNotEmpty && bt.contains(valLow)) ||
                          (keyLow.isNotEmpty && bt.contains(keyLow))) {
                        matchedIdx = i;
                        break;
                      }
                    }
                    final docKey = _groundingDocKey(res);
                    if (matchedIdx != null) {
                      return ActionChip(
                        key: Key('doc_kv_chip_${e.key}'),
                        avatar: const Icon(Icons.center_focus_strong_rounded, size: 14),
                        label: Text('${e.key}: ${e.value}'),
                        onPressed: () {
                          final targetBox = res.boundingBoxes[matchedIdx!];
                          setState(() {
                            _showSourcePreview = true;
                            _selectedPageByDoc[docKey] = targetBox.page;
                            _selectedBoxByDoc[docKey] = matchedIdx;
                          });
                        },
                      );
                    }
                    return Chip(
                      label: Text('${e.key}: ${e.value}'),
                    );
                  }).toList(growable: false),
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
                    key: const Key('doc_download_json_btn'),
                    onPressed: () => _exportAndSave('json'),
                    icon: const Icon(Icons.download_rounded, size: 16),
                    label: const Text('Download .json'),
                  ),
                ],
              ),
            ],
            const SizedBox(height: 16),
            _buildAskDocumentCard(context, lang),
          ],
        ),
      ),
    );
  }

  Widget _buildExportActionStrip(DocumentAiResult res, {required bool preferTranslated}) {
    final textToCopy = preferTranslated
        ? (res.translatedMarkdown.isNotEmpty ? res.translatedMarkdown : res.translatedText)
        : (res.markdown.isNotEmpty ? res.markdown : res.rawText);
    return Wrap(
      key: const Key('doc_exports_wrap'),
      spacing: 8,
      runSpacing: 8,
      children: <Widget>[
        OutlinedButton.icon(
          onPressed: () =>
              _copyToClipboard(textToCopy, preferTranslated ? 'Translation' : 'Markdown'),
          icon: const Icon(Icons.copy_rounded, size: 16),
          label: Text(preferTranslated ? 'Copy Translation' : 'Copy Markdown'),
        ),
        FilledButton.tonalIcon(
          key: const Key('doc_download_docx_btn'),
          onPressed: () => _exportAndSave('docx', preferTranslated: preferTranslated),
          icon: const Icon(Icons.description_outlined, size: 16),
          label: const Text('Download .docx'),
        ),
        OutlinedButton.icon(
          key: const Key('doc_download_html_btn'),
          onPressed: () => _exportAndSave('html', preferTranslated: preferTranslated),
          icon: const Icon(Icons.picture_as_pdf_outlined, size: 16),
          label: const Text('Print / Save PDF'),
        ),
        OutlinedButton.icon(
          key: const Key('doc_download_md_btn'),
          onPressed: () => _exportAndSave('md', preferTranslated: preferTranslated),
          icon: const Icon(Icons.download_rounded, size: 16),
          label: const Text('Download .md'),
        ),
      ],
    );
  }

  Widget _buildAskDocumentCard(BuildContext context, LanguageInfo lang) {
    final scheme = Theme.of(context).colorScheme;
    const quickPrompts = <String>[
      'Summarize key requirements',
      'List dates, fees & amounts',
      'Important medicines or instructions',
    ];
    final qa = _qaResult;

    return Container(
      key: const Key('doc_qa_card'),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: scheme.surfaceContainerLow,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: scheme.outline),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            children: <Widget>[
              Icon(Icons.question_answer_rounded, size: 18, color: scheme.primary),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  'Ask This Document (Grounded in Extracted Text · ${lang.nativeName})',
                  style: TextStyle(
                    fontWeight: FontWeight.w700,
                    fontSize: 13.5,
                    color: scheme.primary,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: quickPrompts
                .map(
                  (q) => ActionChip(
                    label: Text(q, style: const TextStyle(fontSize: 11.5)),
                    onPressed: _isAskingQa
                        ? null
                        : () {
                            _qaCtrl.text = q;
                            unawaited(_askQuestion(q, speak: _speakQaAnswer));
                          },
                  ),
                )
                .toList(growable: false),
          ),
          const SizedBox(height: 10),
          LayoutBuilder(
            builder: (context, constraints) {
              final narrow = constraints.maxWidth < 500;
              final field = TextField(
                key: const Key('doc_qa_input'),
                controller: _qaCtrl,
                decoration: InputDecoration(
                  isDense: true,
                  hintText: 'Ask anything about this document (e.g. What documents do I need?)',
                  border: const OutlineInputBorder(),
                  suffixIcon: IconButton(
                    tooltip: 'Toggle 24 kHz Voice Answer',
                    icon: Icon(
                      _speakQaAnswer ? Icons.volume_up_rounded : Icons.volume_off_outlined,
                      color: _speakQaAnswer ? scheme.secondary : null,
                    ),
                    onPressed: () => setState(() => _speakQaAnswer = !_speakQaAnswer),
                  ),
                ),
                onSubmitted: (val) =>
                    _isAskingQa ? null : unawaited(_askQuestion(val, speak: _speakQaAnswer)),
              );
              final askBtn = FilledButton.icon(
                key: const Key('doc_qa_ask_btn'),
                onPressed: _isAskingQa
                    ? null
                    : () => _askQuestion(_qaCtrl.text, speak: _speakQaAnswer),
                icon: const Icon(Icons.auto_awesome_rounded, size: 16),
                label: Text(_isAskingQa ? 'Answering...' : 'Ask'),
              );
              final speakBtn = FilledButton.tonalIcon(
                key: const Key('doc_qa_speak_btn'),
                onPressed: _isAskingQa
                    ? null
                    : () => _askQuestion(
                          _qaCtrl.text.trim().isEmpty
                              ? 'Summarize key requirements'
                              : _qaCtrl.text,
                          speak: true,
                        ),
                icon: const Icon(Icons.record_voice_over_rounded, size: 16),
                label: const Text('Ask & Speak'),
              );
              if (narrow) {
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    field,
                    const SizedBox(height: 8),
                    Wrap(spacing: 8, runSpacing: 8, children: <Widget>[askBtn, speakBtn]),
                  ],
                );
              }
              return Row(
                children: <Widget>[
                  Expanded(child: field),
                  const SizedBox(width: 8),
                  askBtn,
                  const SizedBox(width: 8),
                  speakBtn,
                ],
              );
            },
          ),
          if (qa != null) ...<Widget>[
            const SizedBox(height: 12),
            Container(
              key: const Key('doc_qa_answer_card'),
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: scheme.tertiaryContainer.withValues(alpha: 0.35),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: scheme.tertiary.withValues(alpha: 0.35)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Directionality(
                    textDirection: lang.textDirection,
                    child: _VaaniFormattedDocView(markdownText: qa.answer),
                  ),
                  if (qa.quotes.isNotEmpty) ...<Widget>[
                    const SizedBox(height: 8),
                    Text(
                      'Grounded source quote: "${qa.quotes.first}"',
                      style: TextStyle(
                        fontSize: 11.5,
                        fontStyle: FontStyle.italic,
                        color: scheme.onSurface.withValues(alpha: 0.72),
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
  Color _bboxTierColor(String tier) {
    switch (tier) {
      case 'high':
        return const Color(0xFF10B981);
      case 'medium':
        return const Color(0xFFF59E0B);
      default:
        return const Color(0xFFEF4444);
    }
  }

  String _groundingDocKey(DocumentAiResult res) =>
      '${identityHashCode(res)}_${res.filename}_${res.markdown.length}';

  Widget _buildSourceGroundingPanel(BuildContext context, DocumentAiResult res) {
    final docKey = _groundingDocKey(res);
    if (_selectedBoxByDoc.length > 8) {
      _selectedBoxByDoc.clear();
      _selectedPageByDoc.clear();
    }

    final pageSet = <int>{
      for (final p in res.pageIndexSummary) p.page,
      for (final p in res.pagePreviews) p.page,
      for (final b in res.boundingBoxes) b.page,
    };
    final pages = pageSet.toList()..sort();
    final defaultPage = res.pageIndexSummary.isNotEmpty
        ? res.pageIndexSummary.first.page
        : (res.pagePreviews.isNotEmpty ? res.pagePreviews.first.page : 1);
    final storedPage = _selectedPageByDoc[docKey];
    final activePage = (storedPage != null && (pages.isEmpty || pages.contains(storedPage)))
        ? storedPage
        : (pages.isNotEmpty ? pages.first : defaultPage);

    DocumentPagePreview? activePreview;
    for (final preview in res.pagePreviews) {
      if (preview.page == activePage) {
        activePreview = preview;
        break;
      }
    }
    if (activePreview == null && res.pagePreviews.isNotEmpty) {
      activePreview = res.pagePreviews.first;
    }

    final pageBoxes = <_IndexedBBox>[];
    for (var i = 0; i < res.boundingBoxes.length; i++) {
      final box = res.boundingBoxes[i];
      if (box.page == activePage) {
        pageBoxes.add(_IndexedBBox(i, box));
      }
    }
    if (pageBoxes.isEmpty && res.boundingBoxes.isNotEmpty) {
      for (var i = 0; i < res.boundingBoxes.length; i++) {
        pageBoxes.add(_IndexedBBox(i, res.boundingBoxes[i]));
      }
    }
    if (activePreview == null && pageBoxes.isNotEmpty) {
      final synthBmp = DocumentAiClient.buildSyntheticDocumentPreviewBmp(
        pageBoxes.map((e) => e.box).toList(growable: false),
        width: 400,
        height: 300,
      );
      activePreview = DocumentPagePreview(
        page: activePage,
        width: 400,
        height: 300,
        mime: 'image/bmp',
        imageBytes: synthBmp,
      );
    }

    int? selectedIndex = _selectedBoxByDoc.containsKey(docKey)
        ? _selectedBoxByDoc[docKey]
        : (pageBoxes.isNotEmpty ? pageBoxes.first.index : null);
    if (selectedIndex != null &&
        (selectedIndex < 0 || selectedIndex >= res.boundingBoxes.length)) {
      selectedIndex = pageBoxes.isNotEmpty ? pageBoxes.first.index : null;
    }
    final DocumentBoundingBox? selectedBox =
        selectedIndex != null ? res.boundingBoxes[selectedIndex] : null;

    Widget buildCanvas() {
      final double aspect = (activePreview != null && activePreview.height > 0)
          ? (activePreview.width / activePreview.height).clamp(0.55, 1.8)
          : (4 / 3);
      return Container(
        key: const Key('doc_source_preview_canvas'),
        decoration: BoxDecoration(
          color: const Color(0xFF0F172A),
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: Colors.white.withValues(alpha: 0.14)),
        ),
        padding: const EdgeInsets.all(8),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxHeight: 340),
            child: AspectRatio(
              aspectRatio: aspect,
              child: ClipRRect(
                borderRadius: BorderRadius.circular(8),
                child: Stack(
                  fit: StackFit.expand,
                  children: <Widget>[
                    if (activePreview != null && activePreview.imageBytes.isNotEmpty)
                      Image.memory(
                        activePreview.imageBytes,
                        fit: BoxFit.fill,
                        gaplessPlayback: true,
                        errorBuilder: (_, __, ___) => Container(
                          color: const Color(0xFFF8FAFC),
                          alignment: Alignment.center,
                          child: const Text(
                            'Page preview raster',
                            style: TextStyle(color: Color(0xFF334155), fontSize: 12),
                          ),
                        ),
                      )
                    else
                      Container(
                        color: const Color(0xFFF8FAFC),
                        alignment: Alignment.center,
                        child: Text(
                          'Page $activePage Layout Canvas',
                          style: const TextStyle(color: Color(0xFF334155), fontSize: 12),
                        ),
                      ),
                    LayoutBuilder(
                      builder: (BuildContext _, BoxConstraints canvasBox) {
                        return GestureDetector(
                          behavior: HitTestBehavior.translucent,
                          onTapDown: (TapDownDetails details) {
                            if (canvasBox.maxWidth <= 0 || canvasBox.maxHeight <= 0) {
                              return;
                            }
                            final nx = (details.localPosition.dx / canvasBox.maxWidth)
                                .clamp(0.0, 1.0);
                            final ny = (details.localPosition.dy / canvasBox.maxHeight)
                                .clamp(0.0, 1.0);
                            _IndexedBBox? bestHit;
                            double bestArea = double.infinity;
                            for (final item in pageBoxes) {
                              final b = item.box;
                              if (nx >= b.x0 && nx <= b.x1 && ny >= b.y0 && ny <= b.y1) {
                                final area = (b.x1 - b.x0) * (b.y1 - b.y0);
                                if (area < bestArea) {
                                  bestArea = area;
                                  bestHit = item;
                                }
                              }
                            }
                            if (bestHit != null) {
                              setState(() {
                                _selectedBoxByDoc[docKey] = bestHit!.index;
                              });
                            }
                          },
                          child: CustomPaint(
                            painter: _BBoxOverlayPainter(
                              boxes: pageBoxes,
                              selectedIndex: selectedIndex,
                            ),
                          ),
                        );
                      },
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      );
    }

    Widget buildInspector() {
      final visibleBoxes = pageBoxes.take(24).toList(growable: false);
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          const Wrap(
            spacing: 8,
            runSpacing: 6,
            children: <Widget>[
              _ConfidenceLegendPill(
                label: 'High >=85%',
                color: Color(0xFF10B981),
              ),
              _ConfidenceLegendPill(
                label: 'Medium 65-84%',
                color: Color(0xFFF59E0B),
              ),
              _ConfidenceLegendPill(
                label: 'Review <65%',
                color: Color(0xFFEF4444),
              ),
            ],
          ),
          const SizedBox(height: 10),
          if (selectedBox != null)
            Container(
              key: const Key('doc_selected_bbox_detail'),
              width: double.infinity,
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: _bboxTierColor(selectedBox.confidenceTier).withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(10),
                border: Border.all(
                  color: _bboxTierColor(selectedBox.confidenceTier).withValues(alpha: 0.55),
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    'Page ${selectedBox.page} · ${selectedBox.kind.toUpperCase()} · '
                    '${(selectedBox.confidence * 100).round()}% (${selectedBox.confidenceTier})'
                    '${selectedBox.fieldKey.isNotEmpty ? ' · ${selectedBox.fieldKey}' : ''}',
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w700,
                      color: _bboxTierColor(selectedBox.confidenceTier),
                    ),
                  ),
                  const SizedBox(height: 4),
                  SelectableText(
                    selectedBox.text,
                    style: const TextStyle(fontSize: 13, height: 1.35),
                  ),
                ],
              ),
            ),
          if (visibleBoxes.isNotEmpty) ...<Widget>[
            const SizedBox(height: 10),
            const Text(
              'Click a field or region to highlight on page:',
              style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 6),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: visibleBoxes.map((item) {
                final b = item.box;
                final isSelected = item.index == selectedIndex;
                final tierColor = _bboxTierColor(b.confidenceTier);
                final fk = b.fieldKey.trim();
                final rawLabel = (fk.isNotEmpty &&
                        !b.text.toLowerCase().startsWith('${fk.toLowerCase()}:'))
                    ? '$fk: ${b.text}'
                    : b.text;
                final compact = rawLabel.length > 26
                    ? '${rawLabel.substring(0, 23)}...'
                    : rawLabel;
                return ChoiceChip(
                  key: Key('doc_bbox_chip_${item.index}'),
                  selected: isSelected,
                  avatar: CircleAvatar(
                    radius: 5,
                    backgroundColor: tierColor,
                  ),
                  label: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 185),
                    child: Text(
                      compact,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(fontSize: 11),
                    ),
                  ),
                  onSelected: (_) {
                    setState(() {
                      _selectedPageByDoc[docKey] = b.page;
                      _selectedBoxByDoc[docKey] = item.index;
                    });
                  },
                );
              }).toList(growable: false),
            ),
          ],
        ],
      );
    }

    return Container(
      key: const Key('doc_source_grounding_panel'),
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.04),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: Colors.white.withValues(alpha: 0.12)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Wrap(
            spacing: 8,
            runSpacing: 6,
            crossAxisAlignment: WrapCrossAlignment.center,
            alignment: WrapAlignment.spaceBetween,
            children: <Widget>[
              const Row(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Icon(Icons.center_focus_strong_rounded, size: 18, color: Color(0xFF38BDF8)),
                  SizedBox(width: 6),
                  Flexible(
                    child: Text(
                      'Source Preview + Highlights',
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700),
                    ),
                  ),
                ],
              ),
              Chip(
                visualDensity: VisualDensity.compact,
                label: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 215),
                  child: Text(
                    '${res.boundingBoxes.length} boxes · ${res.pagePreviews.length} preview${res.pagePreviews.length == 1 ? '' : 's'}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: 11),
                  ),
                ),
              ),
              TextButton.icon(
                key: const Key('doc_toggle_preview_btn'),
                onPressed: () => setState(() => _showSourcePreview = !_showSourcePreview),
                icon: Icon(
                  _showSourcePreview ? Icons.visibility_off_outlined : Icons.visibility_outlined,
                  size: 16,
                ),
                label: Text(_showSourcePreview ? 'Hide Preview' : 'Show Preview'),
              ),
            ],
          ),
          if (res.pageIndexSummary.isNotEmpty) ...<Widget>[
            const SizedBox(height: 8),
            Wrap(
              key: const Key('doc_page_triage_bar'),
              spacing: 6,
              runSpacing: 6,
              children: res.pageIndexSummary.map((entry) {
                final isSelected = entry.page == activePage;
                final scorePct = (entry.relevanceScore * 100).round();
                return ChoiceChip(
                  key: Key('doc_page_chip_${entry.page}'),
                  selected: isSelected,
                  label: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 195),
                    child: Text(
                      'Page ${entry.page} · $scorePct% match'
                      '${entry.hasTables ? ' · Table' : ''}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(fontSize: 11),
                    ),
                  ),
                  onSelected: (_) {
                    int? firstOnPage;
                    for (var i = 0; i < res.boundingBoxes.length; i++) {
                      if (res.boundingBoxes[i].page == entry.page) {
                        firstOnPage = i;
                        break;
                      }
                    }
                    setState(() {
                      _selectedPageByDoc[docKey] = entry.page;
                      if (firstOnPage != null) {
                        _selectedBoxByDoc[docKey] = firstOnPage;
                      }
                    });
                  },
                );
              }).toList(growable: false),
            ),
          ],
          if (_showSourcePreview) ...<Widget>[
            const SizedBox(height: 10),
            LayoutBuilder(
              builder: (BuildContext _, BoxConstraints constraints) {
                if (constraints.maxWidth >= 720) {
                  return Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Expanded(flex: 5, child: buildCanvas()),
                      const SizedBox(width: 12),
                      Expanded(flex: 6, child: buildInspector()),
                    ],
                  );
                }
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    buildCanvas(),
                    const SizedBox(height: 10),
                    buildInspector(),
                  ],
                );
              },
            ),
          ],
        ],
      ),
    );
  }
}

class _IndexedBBox {
  const _IndexedBBox(this.index, this.box);
  final int index;
  final DocumentBoundingBox box;
}

class _ConfidenceLegendPill extends StatelessWidget {
  const _ConfidenceLegendPill({required this.label, required this.color});
  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: color.withValues(alpha: 0.45)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Container(
            width: 7,
            height: 7,
            decoration: BoxDecoration(color: color, shape: BoxShape.circle),
          ),
          const SizedBox(width: 5),
          Text(label, style: const TextStyle(fontSize: 10, fontWeight: FontWeight.w600)),
        ],
      ),
    );
  }
}

class _BBoxOverlayPainter extends CustomPainter {
  const _BBoxOverlayPainter({
    required this.boxes,
    required this.selectedIndex,
  });

  final List<_IndexedBBox> boxes;
  final int? selectedIndex;

  Color _tierColor(String tier) {
    switch (tier) {
      case 'high':
        return const Color(0xFF10B981);
      case 'medium':
        return const Color(0xFFF59E0B);
      default:
        return const Color(0xFFEF4444);
    }
  }

  @override
  void paint(Canvas canvas, Size size) {
    if (size.width <= 0 || size.height <= 0) {
      return;
    }
    for (final item in boxes) {
      final b = item.box;
      final bool isSelected = item.index == selectedIndex;
      final Color base = _tierColor(b.confidenceTier);
      final rect = Rect.fromLTRB(
        b.x0 * size.width,
        b.y0 * size.height,
        b.x1 * size.width,
        b.y1 * size.height,
      );
      final fillPaint = Paint()
        ..style = PaintingStyle.fill
        ..color = base.withValues(alpha: isSelected ? 0.28 : 0.10);
      final strokePaint = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = isSelected ? 2.4 : 1.2
        ..color = isSelected ? base : base.withValues(alpha: 0.72);
      canvas.drawRect(rect, fillPaint);
      canvas.drawRect(rect, strokePaint);
    }
  }

  @override
  bool shouldRepaint(covariant _BBoxOverlayPainter oldDelegate) {
    return oldDelegate.selectedIndex != selectedIndex || oldDelegate.boxes != boxes;
  }
}

class _VaaniFormattedDocView extends StatelessWidget {
  const _VaaniFormattedDocView({
    super.key,
    required this.markdownText,
    this.textDirection = TextDirection.ltr,
  });

  final String markdownText;
  final TextDirection textDirection;

  static final RegExp _piiTokenRe = RegExp(r'\[REDACTED_[A-Z0-9_]+\]');

  TextSpan _styledLineSpan(
    String text,
    ColorScheme scheme, {
    required TextStyle baseStyle,
  }) {
    final normalized = DocumentAiClient.normalizeRedactedTags(text);
    final spans = <InlineSpan>[];
    var cursor = 0;
    for (final m in _piiTokenRe.allMatches(normalized)) {
      if (m.start > cursor) {
        spans.add(TextSpan(text: normalized.substring(cursor, m.start)));
      }
      spans.add(
        TextSpan(
          text: m.group(0),
          style: baseStyle.copyWith(
            color: scheme.tertiary,
            backgroundColor: scheme.tertiaryContainer.withValues(alpha: 0.7),
            fontWeight: FontWeight.w700,
          ),
        ),
      );
      cursor = m.end;
    }
    if (cursor < normalized.length) {
      final tail = normalized.substring(cursor);
      final kvMatch = RegExp(r'^([^:\n|]{2,42}:)\s+(.+)$').firstMatch(tail);
      if (spans.isEmpty && kvMatch != null) {
        spans.add(
          TextSpan(
            text: '${kvMatch.group(1)} ',
            style: baseStyle.copyWith(fontWeight: FontWeight.w700),
          ),
        );
        spans.add(TextSpan(text: kvMatch.group(2)));
      } else {
        spans.add(TextSpan(text: tail));
      }
    }
    return TextSpan(style: baseStyle, children: spans);
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final cleanMd = DocumentAiClient.normalizeRedactedTags(markdownText);
    final lines = cleanMd.split('\n');
    final widgets = <Widget>[];
    var idx = 0;

    while (idx < lines.length) {
      final trimmed = lines[idx].trim();
      if (trimmed.isEmpty) {
        idx += 1;
        continue;
      }

      if (trimmed.startsWith('|') && trimmed.contains('|')) {
        final rawRows = <List<String>>[];
        while (idx < lines.length && lines[idx].trim().startsWith('|')) {
          final cells = lines[idx]
              .trim()
              .replaceAll(RegExp(r'^\|+|\|+$'), '')
              .split('|')
              .map((c) => c.trim())
              .toList(growable: false);
          final isSep =
              cells.isNotEmpty && cells.every((c) => RegExp(r'^:?-{2,}:?$').hasMatch(c));
          if (!isSep && cells.isNotEmpty) {
            rawRows.add(cells);
          }
          idx += 1;
        }
        if (rawRows.isNotEmpty) {
          final headers = rawRows.first;
          final body = rawRows.length > 1 ? rawRows.sublist(1) : const <List<String>>[];
          widgets.add(
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: DataTable(
                  headingRowHeight: 38,
                  dataRowMinHeight: 34,
                  dataRowMaxHeight: 52,
                  columns: headers
                      .map((h) => DataColumn(label: Text(h, style: const TextStyle(fontWeight: FontWeight.w700))))
                      .toList(growable: false),
                  rows: body
                      .map(
                        (r) => DataRow(
                          cells: List<DataCell>.generate(
                            headers.length,
                            (c) => DataCell(Text(c < r.length ? r[c] : '')),
                          ),
                        ),
                      )
                      .toList(growable: false),
                ),
              ),
            ),
          );
        }
        continue;
      }

      final heading = RegExp(r'^(#{1,4})\s+(.+)$').firstMatch(trimmed);
      if (heading != null) {
        final level = heading.group(1)!.length;
        final headingText = heading.group(2)!.trim();
        final size = level == 1 ? 18.5 : (level == 2 ? 16.5 : 15.0);
        widgets.add(
          Padding(
            padding: const EdgeInsets.only(top: 6, bottom: 4),
            child: SelectableText.rich(
              _styledLineSpan(
                headingText,
                scheme,
                baseStyle: TextStyle(
                  fontSize: size,
                  fontWeight: FontWeight.w800,
                  color: scheme.primary,
                  height: 1.35,
                ),
              ),
              textDirection: textDirection,
            ),
          ),
        );
        idx += 1;
        continue;
      }

      final bullet = RegExp(r'^(?:[-*•]|(\d+[.)]))\s+(.+)$').firstMatch(trimmed);
      if (bullet != null) {
        final marker = bullet.group(1) ?? '•';
        final itemText = bullet.group(2)!.trim();
        widgets.add(
          Padding(
            padding: const EdgeInsets.only(bottom: 4, left: 4),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  '$marker ',
                  style: TextStyle(
                    fontWeight: FontWeight.w700,
                    color: scheme.secondary,
                    fontSize: 14.5,
                    height: 1.45,
                  ),
                ),
                Expanded(
                  child: SelectableText.rich(
                    _styledLineSpan(
                      itemText,
                      scheme,
                      baseStyle: TextStyle(
                        fontSize: 14.5,
                        height: 1.45,
                        color: scheme.onSurface,
                      ),
                    ),
                    textDirection: textDirection,
                  ),
                ),
              ],
            ),
          ),
        );
        idx += 1;
        continue;
      }

      widgets.add(
        Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: SelectableText.rich(
            _styledLineSpan(
              trimmed,
              scheme,
              baseStyle: TextStyle(
                fontSize: 14.5,
                height: 1.5,
                color: scheme.onSurface,
              ),
            ),
            textDirection: textDirection,
          ),
        ),
      );
      idx += 1;
    }

    return Directionality(
      textDirection: textDirection,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: widgets,
      ),
    );
  }
}
