import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

Widget buildPlatformAcousticOrb(
  BuildContext context, {
  required String orbState,
  required double amplitude,
  required bool liteMode,
  required double size,
}) {
  return _FallbackAcousticRing(
    orbState: orbState,
    amplitude: amplitude,
    size: size,
  );
}

class _FallbackAcousticRing extends StatelessWidget {
  const _FallbackAcousticRing({
    required this.orbState,
    required this.amplitude,
    required this.size,
  });

  final String orbState;
  final double amplitude;
  final double size;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final Color primary;
    switch (orbState) {
      case 'listening':
        primary = scheme.secondary;
        break;
      case 'translating':
        primary = scheme.primary;
        break;
      case 'speaking':
        primary = scheme.tertiary;
        break;
      default:
        primary = scheme.secondary.withValues(alpha: 0.78);
    }
    return CustomPaint(
      size: Size.square(size),
      painter: _IndicConstellationPainter(
        color: primary,
        amplitude: amplitude.clamp(0.0, 1.0),
      ),
    );
  }
}

class _IndicConstellationPainter extends CustomPainter {
  const _IndicConstellationPainter({required this.color, required this.amplitude});

  final Color color;
  final double amplitude;

  @override
  void paint(Canvas canvas, Size size) {
    final center = Offset(size.width / 2, size.height / 2);
    final baseR = (math.min(size.width, size.height) / 2) * (0.74 + amplitude * 0.14);
    final ringPaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.0
      ..color = color.withValues(alpha: 0.35 + amplitude * 0.4);
    canvas.drawCircle(center, baseR, ringPaint);

    final dotPaint = Paint()..color = color;
    for (int i = 0; i < 22; i++) {
      final theta = (i * math.pi * 2) / 22;
      final dx = center.dx + math.cos(theta) * baseR;
      final dy = center.dy + math.sin(theta) * baseR;
      canvas.drawCircle(Offset(dx, dy), i % 2 == 0 ? 2.1 : 1.4, dotPaint);
    }
  }

  @override
  bool shouldRepaint(covariant _IndicConstellationPainter oldDelegate) {
    return oldDelegate.color != color || (oldDelegate.amplitude - amplitude).abs() > 0.02;
  }
}
