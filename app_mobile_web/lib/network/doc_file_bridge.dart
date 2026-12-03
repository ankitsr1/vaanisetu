import 'dart:typed_data';

import 'doc_file_bridge_stub.dart' if (dart.library.js_interop) 'doc_file_bridge_web.dart'
    as impl;

/// In-memory document selected by the user via Web picker, mobile camera, or file dialog.
class PickedDocumentFile {
  const PickedDocumentFile({
    required this.filename,
    required this.bytes,
    required this.mimeType,
  });

  final String filename;
  final Uint8List bytes;
  final String mimeType;
}

/// Platform-safe file pick & export bridge (pure `package:web` on Web PWA, safe stub on VM/native).
abstract class DocFileBridge {
  bool get isFilePickerSupported;
  bool get isCameraCaptureSupported;

  Future<PickedDocumentFile?> pickFile({bool captureCamera = false});

  Future<bool> saveExportFile({
    required Uint8List bytes,
    required String filename,
    required String mimeType,
  });
}

DocFileBridge createDocFileBridge() => impl.createPlatformDocFileBridge();
