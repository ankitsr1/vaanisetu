import 'dart:typed_data';

import 'package:file_selector/file_selector.dart';
import 'package:flutter/foundation.dart' show TargetPlatform, defaultTargetPlatform;
import 'package:image_picker/image_picker.dart';

import 'doc_file_bridge.dart';

typedef NativeCameraPickFn = Future<PickedDocumentFile?> Function();
typedef NativeFileOpenFn = Future<PickedDocumentFile?> Function();

class NativeDocFileBridge implements DocFileBridge {
  NativeDocFileBridge({
    ImagePicker? imagePicker,
    NativeCameraPickFn? cameraPickOverride,
    NativeFileOpenFn? fileOpenOverride,
  })  : _imagePicker = imagePicker ?? ImagePicker(),
        _cameraPickOverride = cameraPickOverride,
        _fileOpenOverride = fileOpenOverride;

  static const int _maxPickBytes = 15 * 1024 * 1024;
  final ImagePicker _imagePicker;
  final NativeCameraPickFn? _cameraPickOverride;
  final NativeFileOpenFn? _fileOpenOverride;

  static const XTypeGroup _supportedDocsGroup = XTypeGroup(
    label: 'VaaniSetu Docs, Scans & Office Files',
    extensions: <String>[
      'pdf',
      'png',
      'jpg',
      'jpeg',
      'webp',
      'bmp',
      'docx',
      'xlsx',
      'pptx',
      'html',
      'htm',
      'txt',
      'md',
    ],
    mimeTypes: <String>[
      'application/pdf',
      'image/*',
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      'application/vnd.openxmlformats-officedocument.presentationml.presentation',
      'text/html',
      'text/plain',
    ],
    uniformTypeIdentifiers: <String>[
      'com.adobe.pdf',
      'public.image',
      'org.openxmlformats.wordprocessingml.document',
      'org.openxmlformats.spreadsheetml.sheet',
      'org.openxmlformats.presentationml.presentation',
      'public.html',
      'public.plain-text',
    ],
  );

  @override
  bool get isFilePickerSupported => true;

  @override
  bool get isCameraCaptureSupported =>
      defaultTargetPlatform == TargetPlatform.android ||
      defaultTargetPlatform == TargetPlatform.iOS ||
      _cameraPickOverride != null;

  @override
  Future<PickedDocumentFile?> pickFile({bool captureCamera = false}) async {
    if (captureCamera) {
      if (_cameraPickOverride != null) {
        return _cameraPickOverride();
      }
      final source = (defaultTargetPlatform == TargetPlatform.android ||
              defaultTargetPlatform == TargetPlatform.iOS)
          ? ImageSource.camera
          : ImageSource.gallery;
      final pickedImg = await _imagePicker.pickImage(
        source: source,
        imageQuality: 92,
      );
      if (pickedImg == null) return null;
      final bytes = await pickedImg.readAsBytes();
      if (bytes.lengthInBytes > _maxPickBytes) {
        throw StateError('Captured image exceeds the 15 MB VaaniSetu Document AI RAM limit.');
      }
      final name = pickedImg.name.trim().isNotEmpty ? pickedImg.name.trim() : 'camera_scan.jpg';
      return PickedDocumentFile(
        filename: name,
        bytes: bytes,
        mimeType: pickedImg.mimeType ?? 'image/jpeg',
      );
    }

    if (_fileOpenOverride != null) {
      return _fileOpenOverride();
    }
    final xfile = await openFile(acceptedTypeGroups: const <XTypeGroup>[_supportedDocsGroup]);
    if (xfile == null) return null;
    final bytes = await xfile.readAsBytes();
    if (bytes.lengthInBytes > _maxPickBytes) {
      throw StateError('File "${xfile.name}" exceeds the 15 MB VaaniSetu Document AI RAM limit.');
    }
    final name = xfile.name.trim().isNotEmpty ? xfile.name.trim() : 'upload.pdf';
    return PickedDocumentFile(
      filename: name,
      bytes: bytes,
      mimeType: xfile.mimeType ?? 'application/octet-stream',
    );
  }

  @override
  Future<bool> saveExportFile({
    required Uint8List bytes,
    required String filename,
    required String mimeType,
  }) async {
    // Keep DPDP 0-disk hygiene on mobile by routing downloads gracefully via Clipboard copy.
    return false;
  }
}

DocFileBridge createPlatformDocFileBridge() => NativeDocFileBridge();
