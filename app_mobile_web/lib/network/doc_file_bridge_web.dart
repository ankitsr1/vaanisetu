import 'dart:async';
import 'dart:js_interop';
import 'dart:typed_data';

import 'package:web/web.dart' as web;

import 'doc_file_bridge.dart';

class _WebDocFileBridge implements DocFileBridge {
  static const int _maxPickBytes = 15 * 1024 * 1024;

  @override
  bool get isFilePickerSupported => true;

  @override
  bool get isCameraCaptureSupported => true;

  @override
  Future<PickedDocumentFile?> pickFile({bool captureCamera = false}) async {
    final input = web.document.createElement('input') as web.HTMLInputElement;
    input.type = 'file';
    input.accept = captureCamera
        ? 'image/*'
        : '.pdf,.png,.jpg,.jpeg,.webp,.bmp,.docx,.xlsx,.pptx,.html,.htm,.txt,.md,application/pdf,image/*';
    if (captureCamera) {
      input.setAttribute('capture', 'environment');
    }
    input.style.display = 'none';
    web.document.body?.appendChild(input);

    final completer = Completer<PickedDocumentFile?>();
    StreamSubscription<web.Event>? changeSub;
    Timer? cancelTimer;
    late final JSFunction focusJsHandler;

    void finish(PickedDocumentFile? result) {
      if (!completer.isCompleted) {
        completer.complete(result);
      }
      cancelTimer?.cancel();
      unawaited(changeSub?.cancel());
      web.window.removeEventListener('focus', focusJsHandler);
      input.remove();
    }

    focusJsHandler = ((web.Event _) {
      cancelTimer?.cancel();
      cancelTimer = Timer(const Duration(milliseconds: 650), () {
        if ((input.files?.length ?? 0) == 0) {
          finish(null);
        }
      });
    }).toJS;
    web.window.addEventListener('focus', focusJsHandler);

    changeSub = input.onChange.listen((_) async {
      cancelTimer?.cancel();
      try {
        final files = input.files;
        if (files == null || files.length == 0) {
          finish(null);
          return;
        }
        final file = files.item(0);
        if (file == null) {
          finish(null);
          return;
        }
        if (file.size > _maxPickBytes) {
          if (!completer.isCompleted) {
            completer.completeError(
              StateError('File "${file.name}" exceeds the 15 MB VaaniSetu Document AI RAM limit.'),
            );
          }
          cancelTimer?.cancel();
          unawaited(changeSub?.cancel());
          web.window.removeEventListener('focus', focusJsHandler);
          input.remove();
          return;
        }
        final buffer = await file.arrayBuffer().toDart;
        final bytes = buffer.toDart.asUint8List();
        finish(
          PickedDocumentFile(
            filename: file.name,
            bytes: bytes,
            mimeType: file.type.isNotEmpty ? file.type : 'application/octet-stream',
          ),
        );
      } catch (err) {
        if (!completer.isCompleted) {
          completer.completeError(err);
        }
        cancelTimer?.cancel();
        unawaited(changeSub?.cancel());
        web.window.removeEventListener('focus', focusJsHandler);
        input.remove();
      }
    });

    input.click();
    return completer.future;
  }

  @override
  Future<bool> saveExportFile({
    required Uint8List bytes,
    required String filename,
    required String mimeType,
  }) async {
    final parts = <JSAny>[bytes.toJS].toJS;
    final blob = web.Blob(parts, web.BlobPropertyBag(type: mimeType));
    final url = web.URL.createObjectURL(blob);
    final anchor = web.document.createElement('a') as web.HTMLAnchorElement;
    anchor.href = url;
    anchor.download = filename;
    anchor.style.display = 'none';
    web.document.body?.appendChild(anchor);
    anchor.click();
    anchor.remove();
    Timer(const Duration(seconds: 2), () => web.URL.revokeObjectURL(url));
    return true;
  }
}

DocFileBridge createPlatformDocFileBridge() => _WebDocFileBridge();
