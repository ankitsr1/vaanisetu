import 'package:material_ui/material_ui.dart';

/// Theme-aware official VaaniSetu (वाणीसेतु · वाणीसेतुः) logo widget.
/// Automatically switches between light and dark artwork based on active surface brightness.
class VaaniSetuBrandLogo extends StatelessWidget {
  const VaaniSetuBrandLogo.mark({
    super.key,
    this.size = 36,
    this.height,
    this.onDarkSurface,
    this.forceDarkSurface,
    this.borderRadius = 10,
  }) : _isMark = true;

  const VaaniSetuBrandLogo.lockup({
    super.key,
    this.height = 104,
    this.size,
    this.onDarkSurface,
    this.forceDarkSurface,
    this.borderRadius = 14,
  }) : _isMark = false;

  final bool _isMark;
  final double? size;
  final double? height;
  final bool? onDarkSurface;
  final bool? forceDarkSurface;
  final double borderRadius;

  static const String lightMarkAsset = 'assets/branding/vaanisetu_mark_light.png';
  static const String darkMarkAsset = 'assets/branding/vaanisetu_mark_dark.png';
  static const String lightLockupAsset = 'assets/branding/vaanisetu_lockup_light.png';
  static const String darkLockupAsset = 'assets/branding/vaanisetu_lockup_dark.png';

  @override
  Widget build(BuildContext context) {
    final useDark =
        onDarkSurface ?? forceDarkSurface ?? (Theme.of(context).brightness == Brightness.dark);
    final assetPath = _isMark
        ? (useDark ? darkMarkAsset : lightMarkAsset)
        : (useDark ? darkLockupAsset : lightLockupAsset);

    final boxWidth = _isMark ? (size ?? 36) : null;
    final boxHeight = _isMark ? (size ?? 36) : (height ?? 104);

    return Semantics(
      label: 'VaaniSetu — वाणीसेतु logo',
      image: true,
      child: ClipRRect(
        borderRadius: BorderRadius.circular(borderRadius),
        child: Image.asset(
          assetPath,
          key: Key(_isMark ? 'vaani_brand_mark' : 'vaani_brand_lockup'),
          width: boxWidth,
          height: boxHeight,
          fit: BoxFit.contain,
          filterQuality: FilterQuality.medium,
          errorBuilder: (_, __, ___) => Container(
            width: boxWidth ?? boxHeight,
            height: boxHeight,
            decoration: BoxDecoration(
              color: const Color(0xFF14244B),
              borderRadius: BorderRadius.circular(borderRadius),
            ),
            alignment: Alignment.center,
            child: const Icon(Icons.graphic_eq_rounded, color: Colors.white),
          ),
        ),
      ),
    );
  }
}
