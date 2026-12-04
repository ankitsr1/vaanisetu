import 'dart:async';

import 'package:file_selector/file_selector.dart';
import 'package:flutter/services.dart';

import 'os_share_bridge.dart';

class NativeOsShareBridge implements OsShareBridge {
  static const MethodChannel _channel =
      MethodChannel('com.quantummindnetwork.vaanisetu/os_intents');

  final StreamController<OsSharedIntent> _sharedCtrl =
      StreamController<OsSharedIntent>.broadcast();
  bool _handlerBound = false;

  void _ensureHandler() {
    if (_handlerBound) return;
    _handlerBound = true;
    try {
      _channel.setMethodCallHandler((MethodCall call) async {
        if (call.method == 'onSharedIntent' && call.arguments is Map<Object?, Object?>) {
          _sharedCtrl.add(
            OsSharedIntent.fromChannelMap(call.arguments as Map<Object?, Object?>),
          );
        }
      });
    } catch (_) {
      // Ignored in non-platform test environments.
    }
  }

  @override
  Future<OsSharedIntent?> consumeInitialIntent() async {
    _ensureHandler();
    try {
      final result = await _channel.invokeMethod<dynamic>('consumeInitialIntent');
      if (result is Map<Object?, Object?>) {
        return OsSharedIntent.fromChannelMap(result);
      }
      return null;
    } on MissingPluginException {
      return null;
    } catch (_) {
      return null;
    }
  }

  @override
  Stream<OsSharedIntent> get onSharedIntent {
    _ensureHandler();
    return _sharedCtrl.stream;
  }

  @override
  Future<PickedAudioFile?> pickAudioFile() async {
    const XTypeGroup audioGroup = XTypeGroup(
      label: 'Audio Voice Notes',
      extensions: <String>['wav', 'ogg', 'opus', 'mp3', 'm4a', 'webm', 'flac'],
    );
    final XFile? file = await openFile(acceptedTypeGroups: <XTypeGroup>[audioGroup]);
    if (file == null) return null;

    final int len = await file.length();
    if (len <= 0 || len > OsShareBridge.maxAudioBytes) {
      throw const FormatException('Audio file exceeds 10 MiB limit or is empty.');
    }
    final bytes = await file.readAsBytes();
    final lower = file.name.toLowerCase();
    final String mime;
    if (lower.endsWith('.ogg') || lower.endsWith('.opus')) {
      mime = 'audio/ogg';
    } else if (lower.endsWith('.mp3')) {
      mime = 'audio/mpeg';
    } else if (lower.endsWith('.m4a')) {
      mime = 'audio/mp4';
    } else if (lower.endsWith('.webm')) {
      mime = 'audio/webm';
    } else if (lower.endsWith('.flac')) {
      mime = 'audio/flac';
    } else {
      mime = file.mimeType ?? 'audio/wav';
    }
    return PickedAudioFile(
      filename: file.name,
      mimeType: mime,
      bytes: bytes,
    );
  }

  @override
  void dispose() {
    _sharedCtrl.close();
  }
}

OsShareBridge createPlatformOsShareBridge() => NativeOsShareBridge();
