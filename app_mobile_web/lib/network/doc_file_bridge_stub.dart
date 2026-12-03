import 'dart:typed_data';

import 'doc_file_bridge.dart';

class _StubDocFileBridge implements DocFileBridge {
  @override
  bool get isFilePickerSupported => false;

  @override
  bool get isCameraCaptureSupported => false;

  @override
  Future<PickedDocumentFile?> pickFile({bool captureCamera = false}) async => null;

  @override
  Future<bool> saveExportFile({
    required Uint8List bytes,
    required String filename,
    required String mimeType,
  }) async =>
      false;
}

DocFileBridge createPlatformDocFileBridge() => _StubDocFileBridge();
