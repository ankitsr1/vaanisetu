import 'dart:js_interop';

import 'package:web/web.dart' as web;

@JS('vaaniCanInstallPwa')
external bool _vaaniCanInstallPwa();

@JS('vaaniPromptInstallPwa')
external JSPromise<JSBoolean> _vaaniPromptInstallPwa();

bool canPromptPwaInstall() {
  try {
    return _vaaniCanInstallPwa();
  } catch (_) {
    return false;
  }
}

Future<bool> promptPwaInstall() async {
  try {
    final result = await _vaaniPromptInstallPwa().toDart;
    return result.toDart;
  } catch (_) {
    return false;
  }
}

Future<bool> openExternalUrl(String url) async {
  try {
    web.window.open(url, '_blank', 'noopener,noreferrer');
    return true;
  } catch (_) {
    return false;
  }
}
