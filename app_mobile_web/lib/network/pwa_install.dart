import 'pwa_install_stub.dart' if (dart.library.js_interop) 'pwa_install_web.dart' as impl;

bool canPromptPwaInstall() => impl.canPromptPwaInstall();
Future<bool> promptPwaInstall() => impl.promptPwaInstall();
Future<bool> openExternalUrl(String url) => impl.openExternalUrl(url);
