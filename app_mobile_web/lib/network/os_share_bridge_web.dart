import 'dart:async';
import 'dart:js_interop';
import 'dart:typed_data';

import 'package:web/web.dart' as web;

import 'os_share_bridge.dart';

class WebOsShareBridge implements OsShareBridge {
  @override
  Future<OsSharedIntent?> consumeInitialIntent() async => null;

  @override
  Stream<OsSharedIntent> get onSharedIntent => const Stream<OsSharedIntent>.empty();

  @override
  Future<PickedAudioFile?> pickAudioFile() async {
    final completer = Completer<PickedAudioFile?>();
    final input = web.document.createElement('input') as web.HTMLInputElement
      ..type = 'file'
      ..accept = 'audio/*,.wav,.ogg,.opus,.mp3,.m4a,.webm,.flac'
      ..style.display = 'none';

    web.document.body?.append(input);

    StreamSubscription<web.Event>? changeSub;
    Timer? cancelTimer;
    late final JSFunction focusJsHandler;

    void cleanup() {
      cancelTimer?.cancel();
      unawaited(changeSub?.cancel());
      web.window.removeEventListener('focus', focusJsHandler);
      input.remove();
    }

    focusJsHandler = ((web.Event _) {
      cancelTimer?.cancel();
      cancelTimer = Timer(const Duration(milliseconds: 650), () {
        if ((input.files?.length ?? 0) == 0) {
          cleanup();
          if (!completer.isCompleted) {
            completer.complete(null);
          }
        }
      });
    }).toJS;

    web.window.addEventListener('focus', focusJsHandler);

    changeSub = input.onChange.listen((_) async {
      cancelTimer?.cancel();
      try {
        final files = input.files;
        if (files == null || files.length == 0) {
          cleanup();
          if (!completer.isCompleted) {
            completer.complete(null);
          }
          return;
        }
        final web.File? file = files.item(0);
        if (file == null) {
          cleanup();
          if (!completer.isCompleted) {
            completer.complete(null);
          }
          return;
        }
        if (file.size <= 0 || file.size > OsShareBridge.maxAudioBytes) {
          cleanup();
          if (!completer.isCompleted) {
            completer.completeError(
              const FormatException('Audio file exceeds 10 MiB limit or is empty.'),
            );
          }
          return;
        }
        final JSArrayBuffer jsBuf = await file.arrayBuffer().toDart;
        final Uint8List bytes = jsBuf.toDart.asUint8List();
        cleanup();
        if (!completer.isCompleted) {
          completer.complete(
            PickedAudioFile(
              filename: file.name,
              mimeType: file.type.isNotEmpty ? file.type : 'audio/wav',
              bytes: bytes,
            ),
          );
        }
      } catch (err) {
        cleanup();
        if (!completer.isCompleted) {
          completer.completeError(err);
        }
      }
    });

    input.click();
    return completer.future;
  }

  @override
  void dispose() {}
}

OsShareBridge createPlatformOsShareBridge() => WebOsShareBridge();
