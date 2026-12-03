import 'package:material_ui/material_ui.dart';

import '../models/s2s_models.dart';

/// "Bharat Modern" visual design tokens for VaaniSetu across Light & Dark themes.
class VaaniPalette {
  const VaaniPalette._();

  static const Color sandstoneCanvas = Color(0xFFFAF8F5);
  static const Color cardSurface = Color(0xFFFFFFFF);
  static const Color warmChipSurface = Color(0xFFF2EDE4);
  static const Color peacockIndigo = Color(0xFF14244B);
  static const Color saffronAmber = Color(0xFFF26419);
  static const Color deepSaffron = Color(0xFFB43403);
  static const Color deepSaffronInk = Color(0xFF9A3412);
  static const Color emeraldTeal = Color(0xFF0E9F6E);
  static const Color warmBorder = Color(0xFFE2DDD3);
  static const Color slateInk = Color(0xFF0F172A);
  static const Color mutedSlate = Color(0xFF475569);

  // Dark Mode tokens
  static const Color midnightNavy = Color(0xFF0B1020);
  static const Color darkSurface = Color(0xFF131A2E);
  static const Color darkElevatedSurface = Color(0xFF1B2542);
  static const Color darkPrimaryIndigoTint = Color(0xFF93B4FF);
  static const Color darkSaffron = Color(0xFFFF7A33);
  static const Color darkSaffronBright = Color(0xFFFF9E66);
  static const Color darkSaffronLabel = Color(0xFFFFB88A);
  static const Color darkBorder = Color(0xFF26314F);
  static const Color darkInk = Color(0xFFF1F5F9);
  static const Color darkMutedInk = Color(0xFFA0AEC0);
}

class AppTheme {
  const AppTheme._();

  static ThemeData lightTheme() {
    const scheme = ColorScheme.light(
      primary: VaaniPalette.peacockIndigo,
      onPrimary: Colors.white,
      secondary: VaaniPalette.saffronAmber,
      onSecondary: Colors.white,
      tertiary: VaaniPalette.emeraldTeal,
      onTertiary: Colors.white,
      surface: VaaniPalette.sandstoneCanvas,
      onSurface: VaaniPalette.slateInk,
      surfaceContainerLowest: VaaniPalette.cardSurface,
      surfaceContainerLow: Color(0xFFFDFBF8),
      surfaceContainer: VaaniPalette.warmChipSurface,
      surfaceContainerHigh: Color(0xFFEAE3D7),
      outline: VaaniPalette.warmBorder,
      outlineVariant: VaaniPalette.warmBorder,
    );
    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.light,
      colorScheme: scheme,
      scaffoldBackgroundColor: VaaniPalette.sandstoneCanvas,
      fontFamily: 'Plus Jakarta Sans',
      fontFamilyFallback: kIndicFontFallbacks,
      appBarTheme: const AppBarTheme(
        backgroundColor: VaaniPalette.peacockIndigo,
        foregroundColor: Colors.white,
        elevation: 0,
        centerTitle: false,
      ),
      cardTheme: CardThemeData(
        color: VaaniPalette.cardSurface,
        elevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(16),
          side: const BorderSide(color: VaaniPalette.warmBorder),
        ),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: VaaniPalette.cardSurface,
        indicatorColor: VaaniPalette.saffronAmber.withValues(alpha: 0.16),
        elevation: 1,
        iconTheme: WidgetStateProperty.resolveWith<IconThemeData>((states) {
          if (states.contains(WidgetState.selected)) {
            return const IconThemeData(color: VaaniPalette.deepSaffron, size: 24);
          }
          return const IconThemeData(color: VaaniPalette.mutedSlate, size: 24);
        }),
        labelTextStyle: WidgetStateProperty.resolveWith<TextStyle>((states) {
          if (states.contains(WidgetState.selected)) {
            return const TextStyle(
              fontSize: 12,
              fontWeight: FontWeight.w700,
              color: VaaniPalette.deepSaffronInk,
            );
          }
          return const TextStyle(
            fontSize: 12,
            fontWeight: FontWeight.w500,
            color: VaaniPalette.mutedSlate,
          );
        }),
      ),
      navigationRailTheme: NavigationRailThemeData(
        backgroundColor: VaaniPalette.cardSurface,
        indicatorColor: VaaniPalette.saffronAmber.withValues(alpha: 0.16),
        selectedIconTheme: const IconThemeData(color: VaaniPalette.deepSaffron, size: 24),
        unselectedIconTheme: const IconThemeData(color: VaaniPalette.mutedSlate, size: 24),
        selectedLabelTextStyle: const TextStyle(
          fontSize: 12,
          fontWeight: FontWeight.w700,
          color: VaaniPalette.deepSaffronInk,
        ),
        unselectedLabelTextStyle: const TextStyle(
          fontSize: 12,
          fontWeight: FontWeight.w500,
          color: VaaniPalette.mutedSlate,
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: VaaniPalette.cardSurface,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: VaaniPalette.warmBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: VaaniPalette.warmBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: VaaniPalette.peacockIndigo, width: 1.5),
        ),
      ),
    );
  }

  static ThemeData darkTheme() {
    const scheme = ColorScheme.dark(
      primary: VaaniPalette.darkPrimaryIndigoTint,
      onPrimary: VaaniPalette.midnightNavy,
      secondary: VaaniPalette.darkSaffron,
      onSecondary: VaaniPalette.midnightNavy,
      tertiary: Color(0xFF10B981),
      onTertiary: VaaniPalette.midnightNavy,
      surface: VaaniPalette.midnightNavy,
      onSurface: VaaniPalette.darkInk,
      surfaceContainerLowest: VaaniPalette.darkSurface,
      surfaceContainerLow: Color(0xFF11182C),
      surfaceContainer: VaaniPalette.darkElevatedSurface,
      surfaceContainerHigh: Color(0xFF243154),
      outline: VaaniPalette.darkBorder,
      outlineVariant: VaaniPalette.darkBorder,
    );
    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.dark,
      colorScheme: scheme,
      scaffoldBackgroundColor: VaaniPalette.midnightNavy,
      fontFamily: 'Plus Jakarta Sans',
      fontFamilyFallback: kIndicFontFallbacks,
      appBarTheme: const AppBarTheme(
        backgroundColor: VaaniPalette.darkSurface,
        foregroundColor: VaaniPalette.darkInk,
        elevation: 0,
        centerTitle: false,
      ),
      cardTheme: CardThemeData(
        color: VaaniPalette.darkSurface,
        elevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(16),
          side: const BorderSide(color: VaaniPalette.darkBorder),
        ),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: VaaniPalette.darkSurface,
        indicatorColor: VaaniPalette.darkSaffron.withValues(alpha: 0.22),
        iconTheme: WidgetStateProperty.resolveWith<IconThemeData>((states) {
          if (states.contains(WidgetState.selected)) {
            return const IconThemeData(color: VaaniPalette.darkSaffronBright, size: 24);
          }
          return const IconThemeData(color: VaaniPalette.darkMutedInk, size: 24);
        }),
        labelTextStyle: WidgetStateProperty.resolveWith<TextStyle>((states) {
          if (states.contains(WidgetState.selected)) {
            return const TextStyle(
              fontSize: 12,
              fontWeight: FontWeight.w700,
              color: VaaniPalette.darkSaffronLabel,
            );
          }
          return const TextStyle(
            fontSize: 12,
            fontWeight: FontWeight.w500,
            color: VaaniPalette.darkMutedInk,
          );
        }),
      ),
      navigationRailTheme: NavigationRailThemeData(
        backgroundColor: VaaniPalette.darkSurface,
        indicatorColor: VaaniPalette.darkSaffron.withValues(alpha: 0.22),
        selectedIconTheme: const IconThemeData(color: VaaniPalette.darkSaffronBright, size: 24),
        unselectedIconTheme: const IconThemeData(color: VaaniPalette.darkMutedInk, size: 24),
        selectedLabelTextStyle: const TextStyle(
          fontSize: 12,
          fontWeight: FontWeight.w700,
          color: VaaniPalette.darkSaffronLabel,
        ),
        unselectedLabelTextStyle: const TextStyle(
          fontSize: 12,
          fontWeight: FontWeight.w500,
          color: VaaniPalette.darkMutedInk,
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: VaaniPalette.darkElevatedSurface,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: VaaniPalette.darkBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: VaaniPalette.darkBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: VaaniPalette.darkPrimaryIndigoTint, width: 1.5),
        ),
      ),
    );
  }
}
