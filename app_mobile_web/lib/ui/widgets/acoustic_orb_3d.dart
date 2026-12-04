import 'package:material_ui/material_ui.dart';

import 'acoustic_orb_3d_stub.dart'
    if (dart.library.js_interop) 'acoustic_orb_3d_web.dart' as platform;

/// Audio-reactive 3D WebGL (web) + crisp 2D fallback (mobile / Lite) acoustic orb.
class AcousticOrb3D extends StatelessWidget {
  const AcousticOrb3D({
    super.key,
    required this.orbState,
    required this.amplitude,
    required this.liteMode,
    this.size = 92,
  });

  final String orbState; // idle | listening | translating | speaking | offline
  final double amplitude;
  final bool liteMode;
  final double size;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: size,
      height: size,
      child: platform.buildPlatformAcousticOrb(
        context,
        orbState: orbState,
        amplitude: amplitude,
        liteMode: liteMode,
        size: size,
      ),
    );
  }
}
