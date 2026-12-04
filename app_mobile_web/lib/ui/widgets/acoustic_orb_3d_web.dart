import 'dart:js_interop';
import 'dart:ui_web' as ui_web;

import 'package:material_ui/material_ui.dart';
import 'package:web/web.dart' as web;

import 'acoustic_orb_3d_stub.dart' as fallback;

@JS('VaaniSetu3DOrb')
external _Vaani3DOrbJs? get _orbJs;

extension type _Vaani3DOrbJs(JSObject _) implements JSObject {
  external bool mount(web.HTMLElement el, JSAny? options);
  external void setState(String id, String state);
  external void setAmplitude(String id, double rms);
  external void setMode(String id, String mode);
  external void unmount(String id);
}

Widget buildPlatformAcousticOrb(
  BuildContext context, {
  required String orbState,
  required double amplitude,
  required bool liteMode,
  required double size,
}) {
  if (liteMode) {
    return fallback.buildPlatformAcousticOrb(
      context,
      orbState: orbState,
      amplitude: amplitude,
      liteMode: true,
      size: size,
    );
  }
  return _WebAcousticOrbWidget(
    orbState: orbState,
    amplitude: amplitude,
    liteMode: liteMode,
    size: size,
  );
}

class _WebAcousticOrbWidget extends StatefulWidget {
  const _WebAcousticOrbWidget({
    required this.orbState,
    required this.amplitude,
    required this.liteMode,
    required this.size,
  });

  final String orbState;
  final double amplitude;
  final bool liteMode;
  final double size;

  @override
  State<_WebAcousticOrbWidget> createState() => _WebAcousticOrbWidgetState();
}

class _WebAcousticOrbWidgetState extends State<_WebAcousticOrbWidget> {
  static int _seq = 0;
  late final String _viewType;
  late final String _domId;

  @override
  void initState() {
    super.initState();
    _seq += 1;
    _domId = 'vaanisetu_3d_orb_$_seq';
    _viewType = 'vaanisetu-3d-orb-$_seq';
    ui_web.platformViewRegistry.registerViewFactory(_viewType, (int viewId) {
      final host = web.document.createElement('div') as web.HTMLDivElement;
      host.id = _domId;
      host.style.width = '100%';
      host.style.height = '100%';
      host.style.pointerEvents = 'none';
      Future<void>.microtask(() {
        try {
          _orbJs?.mount(host, null);
          _orbJs?.setState(_domId, widget.orbState);
          _orbJs?.setMode(_domId, widget.liteMode ? 'lite' : 'on');
          _orbJs?.setAmplitude(_domId, widget.amplitude);
        } catch (_) {}
      });
      return host;
    });
  }

  @override
  void didUpdateWidget(covariant _WebAcousticOrbWidget oldWidget) {
    super.didUpdateWidget(oldWidget);
    try {
      if (oldWidget.orbState != widget.orbState) {
        _orbJs?.setState(_domId, widget.orbState);
      }
      if ((oldWidget.amplitude - widget.amplitude).abs() > 0.02) {
        _orbJs?.setAmplitude(_domId, widget.amplitude);
      }
      if (oldWidget.liteMode != widget.liteMode) {
        _orbJs?.setMode(_domId, widget.liteMode ? 'lite' : 'on');
      }
    } catch (_) {}
  }

  @override
  void dispose() {
    try {
      _orbJs?.unmount(_domId);
    } catch (_) {}
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: widget.size,
      height: widget.size,
      child: IgnorePointer(
        child: HtmlElementView(viewType: _viewType),
      ),
    );
  }
}
