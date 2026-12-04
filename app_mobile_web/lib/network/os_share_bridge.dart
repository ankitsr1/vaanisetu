import 'dart:async';
import 'dart:typed_data';

import 'os_share_bridge_native.dart'
    if (dart.library.js_interop) 'os_share_bridge_web.dart' as impl;

class OsSharedIntent {
  const OsSharedIntent({
    required this.kind,
    required this.mimeType,
    required this.filename,
    this.bytes,
    this.text,
    this.error,
  });

  final String kind; // audio | document | text | error
  final String mimeType;
  final String filename;
  final Uint8List? bytes;
  final String? text;
  final String? error;

  factory OsSharedIntent.fromChannelMap(Map<Object?, Object?> raw) {
    final rawBytes = raw['bytes'];
    Uint8List? bytes;
    if (rawBytes is Uint8List) {
      bytes = rawBytes;
    } else if (rawBytes is List<int>) {
      bytes = Uint8List.fromList(rawBytes);
    }
    return OsSharedIntent(
      kind: (raw['kind'] as String?) ?? 'text',
      mimeType: (raw['mimeType'] as String?) ?? 'application/octet-stream',
      filename: (raw['filename'] as String?) ?? 'shared_item',
      bytes: bytes,
      text: raw['text'] as String?,
      error: raw['error'] as String?,
    );
  }
}

class PickedAudioFile {
  const PickedAudioFile({
    required this.filename,
    required this.mimeType,
    required this.bytes,
  });

  final String filename;
  final String mimeType;
  final Uint8List bytes;

  int get sizeBytes => bytes.length;
}

abstract class OsShareBridge {
  static const int maxAudioBytes = 10 * 1024 * 1024;

  Future<OsSharedIntent?> consumeInitialIntent();
  Stream<OsSharedIntent> get onSharedIntent;
  Future<PickedAudioFile?> pickAudioFile();
  void dispose();
}

OsShareBridge createOsShareBridge() => impl.createPlatformOsShareBridge();
