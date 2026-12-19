import 'package:material_ui/material_ui.dart';

/// Empvanta brand tokens (from empvanta.com): ink navy, sky blue, gold accent, Inter, soft grey surfaces.
class Brand {
  static const ink = Color(0xFF14181F); // headings, dark header
  static const inkSoft = Color(0xFF4B5563); // body / secondary text
  static const muted = Color(0xFF9AA3B1); // hints, disabled
  static const blue = Color(0xFF0099E6); // primary actions
  static const blueDark = Color(0xFF0078B8);
  static const blueTint = Color(0xFFE3F4FD);
  static const gold = Color(0xFFF7B418); // accent / highlights
  static const goldDark = Color(0xFFD99A0A);
  static const goldTint = Color(0xFFFEF4DC);
  static const bg = Color(0xFFFFFFFF);
  static const bgSoft = Color(0xFFF3F4F6); // page background (--bg-soft on the website)
  static const fieldFill = Color(0xFFF1F4F9);

  /// Soft elevation used for cards and floating elements.
  static const softShadow = [BoxShadow(color: Color(0x0F14181F), blurRadius: 24, offset: Offset(0, 8))];
  static const glowBlue = [BoxShadow(color: Color(0x400099E6), blurRadius: 20, offset: Offset(0, 6), spreadRadius: -4)];
  static const glowGold = [BoxShadow(color: Color(0x40F7B418), blurRadius: 20, offset: Offset(0, 6), spreadRadius: -4)];
  static const border = Color(0xFFE5E7EB);
  static const success = Color(0xFF16A34A);
  static const successTint = Color(0xFFDCFCE7);
  static const danger = Color(0xFFC0392B);
  static const dangerTint = Color(0xFFFDECEA);

  static const radius = 20.0;

  /// Dark navy hero used for the home header.
  static const heroGradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [Color(0xFF14181F), Color(0xFF1E2633)],
  );
}

class AppTheme {
  static ThemeData light() => _base(
    const ColorScheme(
      brightness: Brightness.light,
      primary: Brand.blue,
      onPrimary: Colors.white,
      primaryContainer: Brand.blueTint,
      onPrimaryContainer: Brand.blueDark,
      secondary: Brand.gold,
      onSecondary: Brand.ink,
      secondaryContainer: Brand.goldTint,
      onSecondaryContainer: Color(0xFF6B4A00),
      tertiary: Brand.ink,
      onTertiary: Colors.white,
      tertiaryContainer: Brand.goldTint,
      onTertiaryContainer: Color(0xFF6B4A00),
      error: Brand.danger,
      onError: Colors.white,
      errorContainer: Brand.dangerTint,
      onErrorContainer: Color(0xFF8A1F14),
      surface: Brand.bg,
      onSurface: Brand.ink,
      onSurfaceVariant: Brand.inkSoft,
      surfaceContainerLowest: Brand.bg,
      surfaceContainerLow: Brand.bg,
      surfaceContainer: Brand.bgSoft,
      surfaceContainerHigh: Brand.bgSoft,
      surfaceContainerHighest: Brand.border,
      outline: Color(0xFFCBD2DC),
      outlineVariant: Brand.border,
      inverseSurface: Brand.ink,
      onInverseSurface: Colors.white,
      inversePrimary: Color(0xFF7CCBF2),
      shadow: Colors.black,
      scrim: Colors.black,
      surfaceTint: Colors.transparent,
    ),
    scaffold: Brand.bgSoft,
  );

  static ThemeData dark() => _base(
    const ColorScheme(
      brightness: Brightness.dark,
      primary: Color(0xFF33ADEB),
      onPrimary: Brand.ink,
      primaryContainer: Color(0xFF0B3A55),
      onPrimaryContainer: Color(0xFFBFE6FA),
      secondary: Brand.gold,
      onSecondary: Brand.ink,
      secondaryContainer: Color(0xFF4A3A10),
      onSecondaryContainer: Color(0xFFFFE2A0),
      tertiary: Color(0xFFE5E7EB),
      onTertiary: Brand.ink,
      tertiaryContainer: Color(0xFF4A3A10),
      onTertiaryContainer: Color(0xFFFFE2A0),
      error: Color(0xFFF2877A),
      onError: Brand.ink,
      errorContainer: Color(0xFF5C1A12),
      onErrorContainer: Color(0xFFFFD9D3),
      surface: Color(0xFF1B2029),
      onSurface: Color(0xFFF3F4F6),
      onSurfaceVariant: Color(0xFFAAB2C0),
      surfaceContainerLowest: Color(0xFF14181F),
      surfaceContainerLow: Color(0xFF1B2029),
      surfaceContainer: Color(0xFF222935),
      surfaceContainerHigh: Color(0xFF222935),
      surfaceContainerHighest: Color(0xFF2C3442),
      outline: Color(0xFF4B5563),
      outlineVariant: Color(0xFF2C3442),
      inverseSurface: Color(0xFFF3F4F6),
      onInverseSurface: Brand.ink,
      inversePrimary: Brand.blueDark,
      shadow: Colors.black,
      scrim: Colors.black,
      surfaceTint: Colors.transparent,
    ),
    scaffold: const Color(0xFF14181F),
  );

  static ThemeData _base(ColorScheme scheme, {required Color scaffold}) {
    final pill = RoundedRectangleBorder(borderRadius: BorderRadius.circular(999));
    final rounded = RoundedRectangleBorder(borderRadius: BorderRadius.circular(Brand.radius));
    final textTheme = Typography.material2021(platform: TargetPlatform.android).englishLike
        .apply(fontFamily: 'Inter', bodyColor: scheme.onSurface, displayColor: scheme.onSurface)
        .copyWith(
          headlineMedium: const TextStyle(fontFamily: 'Inter', fontWeight: FontWeight.w700, letterSpacing: -0.5),
          headlineSmall: const TextStyle(fontFamily: 'Inter', fontWeight: FontWeight.w700, letterSpacing: -0.3),
          titleLarge: const TextStyle(fontFamily: 'Inter', fontWeight: FontWeight.w700, letterSpacing: -0.2),
          titleMedium: const TextStyle(fontFamily: 'Inter', fontWeight: FontWeight.w600),
          titleSmall: const TextStyle(fontFamily: 'Inter', fontWeight: FontWeight.w600),
          labelLarge: const TextStyle(fontFamily: 'Inter', fontWeight: FontWeight.w600),
        )
        .apply(bodyColor: scheme.onSurface, displayColor: scheme.onSurface);

    return ThemeData(
      useMaterial3: true,
      colorScheme: scheme,
      fontFamily: 'Inter',
      textTheme: textTheme,
      scaffoldBackgroundColor: scaffold,
      // app bars blend into the page: large bold title, no divider
      appBarTheme: AppBarTheme(
        backgroundColor: scaffold,
        foregroundColor: scheme.onSurface,
        elevation: 0,
        scrolledUnderElevation: 2,
        shadowColor: const Color(0x2214181F),
        surfaceTintColor: Colors.transparent,
        centerTitle: false,
        toolbarHeight: 64,
        titleTextStyle: TextStyle(
          fontFamily: 'Inter',
          fontSize: 24,
          fontWeight: FontWeight.w800,
          color: scheme.onSurface,
          letterSpacing: -0.6,
        ),
      ),
      // borderless cards with a soft shadow
      cardTheme: CardThemeData(
        color: scheme.surface,
        elevation: 1.5,
        shadowColor: const Color(0x1A14181F),
        surfaceTintColor: Colors.transparent,
        margin: const EdgeInsets.symmetric(vertical: 6),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Brand.radius)),
      ),
      filledButtonTheme: FilledButtonThemeData(
        // website ".btn-primary": gold pill, ink label
        style: FilledButton.styleFrom(
          backgroundColor: Brand.gold,
          foregroundColor: Brand.ink,
          minimumSize: const Size.fromHeight(50),
          shape: pill,
          textStyle: const TextStyle(fontFamily: 'Inter', fontWeight: FontWeight.w600, fontSize: 15),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          minimumSize: const Size(0, 48),
          shape: pill,
          foregroundColor: scheme.onSurface,
          side: BorderSide(color: scheme.outline),
          textStyle: const TextStyle(fontFamily: 'Inter', fontWeight: FontWeight.w600),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          shape: pill,
          textStyle: const TextStyle(fontFamily: 'Inter', fontWeight: FontWeight.w600),
        ),
      ),
      floatingActionButtonTheme: FloatingActionButtonThemeData(
        backgroundColor: Brand.gold,
        foregroundColor: Brand.ink,
        shape: pill,
        elevation: 2,
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: scaffold == Brand.bgSoft ? Brand.fieldFill : scheme.surfaceContainerHigh,
        contentPadding: const EdgeInsets.symmetric(horizontal: 18, vertical: 16),
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
        enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide.none),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: BorderSide(color: scheme.primary, width: 2),
        ),
      ),
      listTileTheme: ListTileThemeData(shape: rounded, iconColor: scheme.onSurfaceVariant),
      dividerTheme: DividerThemeData(color: scheme.outlineVariant, space: 1),
      snackBarTheme: SnackBarThemeData(
        behavior: SnackBarBehavior.floating,
        backgroundColor: Brand.ink,
        contentTextStyle: const TextStyle(fontFamily: 'Inter', color: Colors.white),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      ),
      // selected tab = solid pill, so the active tab is obvious
      tabBarTheme: TabBarThemeData(
        labelColor: scheme.onPrimary,
        unselectedLabelColor: scheme.onSurfaceVariant,
        indicatorSize: TabBarIndicatorSize.tab,
        indicator: BoxDecoration(color: scheme.primary, borderRadius: BorderRadius.circular(99)),
        labelStyle: const TextStyle(fontFamily: 'Inter', fontWeight: FontWeight.w700),
        unselectedLabelStyle: const TextStyle(fontFamily: 'Inter', fontWeight: FontWeight.w600),
        dividerColor: Colors.transparent,
        splashBorderRadius: BorderRadius.circular(99),
        labelPadding: const EdgeInsets.symmetric(horizontal: 12),
      ),
      // selected chip = solid brand fill, white label and a white check
      chipTheme: ChipThemeData(
        shape: pill,
        side: BorderSide(color: scheme.outlineVariant),
        backgroundColor: scheme.surface,
        selectedColor: scheme.primary,
        checkmarkColor: scheme.onPrimary,
        showCheckmark: true,
        labelStyle: TextStyle(fontFamily: 'Inter', fontWeight: FontWeight.w600, color: scheme.onSurface),
        secondaryLabelStyle: TextStyle(fontFamily: 'Inter', fontWeight: FontWeight.w700, color: scheme.onPrimary),
      ),
      progressIndicatorTheme: ProgressIndicatorThemeData(color: scheme.primary),
      checkboxTheme: CheckboxThemeData(shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(5))),
      dialogTheme: DialogThemeData(shape: rounded, backgroundColor: scheme.surface),
      badgeTheme: const BadgeThemeData(backgroundColor: Brand.gold, textColor: Brand.ink),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: scheme.surface,
        indicatorColor: scheme.primaryContainer,
        elevation: 8,
        shadowColor: const Color(0x3314181F),
        surfaceTintColor: Colors.transparent,
        height: 70,
        indicatorShape: const StadiumBorder(),
        iconTheme: WidgetStateProperty.resolveWith(
          (s) => IconThemeData(color: s.contains(WidgetState.selected) ? scheme.primary : scheme.onSurfaceVariant),
        ),
        labelTextStyle: WidgetStateProperty.resolveWith(
          (s) => TextStyle(
            fontFamily: 'Inter',
            fontSize: 12,
            fontWeight: s.contains(WidgetState.selected) ? FontWeight.w700 : FontWeight.w500,
            color: s.contains(WidgetState.selected) ? scheme.primary : scheme.onSurfaceVariant,
          ),
        ),
      ),
    );
  }
}
