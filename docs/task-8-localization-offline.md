# Task #8 — AGRI-BOT Multilingual Localization (EN / AM / OM) & Offline Sensor Support

This document describes the localization, offline caching, safety guarantees, and multilingual Help Center implementation added to `mobile_app/`.

---

## 1. Supported Languages & Localization Architecture

AGRI-BOT supports **three languages** using Flutter's official `flutter_localizations` + `intl` + ARB code-generation pipeline:

| Language | Native Label | Locale Code | ARB File |
|---|---|---|---|
| English *(default)* | English | `en` | `mobile_app/lib/l10n/app_en.arb` |
| Amharic | አማርኛ | `am` | `mobile_app/lib/l10n/app_am.arb` |
| Afaan Oromoo | Afaan Oromoo | `om` | `mobile_app/lib/l10n/app_om.arb` |

### Why custom Material/Cupertino delegates exist for Afaan Oromoo (`om`)
Flutter's built-in `GlobalMaterialLocalizations` and `GlobalCupertinoLocalizations` do not yet bundle translations for `om`. To ensure `MaterialApp`, date/time pickers, `SegmentedButton`, dialogs, and `Scaffold` widgets work cleanly when `Locale('om')` is active without throwing delegate errors:
- `mobile_app/lib/core/l10n/oromo_material_localizations.dart` provides `OromoMaterialLocalizationsDelegate` and `OromoCupertinoLocalizationsDelegate`, which handle `Locale('om')` by delegating Material/Cupertino chrome strings to `en` while `AppLocalizations` (`app_localizations_om.dart`) supplies all AGRI-BOT domain UI strings in natural, farmer-friendly Afaan Oromoo.

### Persistence Policy
- Selected language is persisted in `SharedPreferences` under key **`app_locale`** (`mobile_app/lib/core/storage/locale_storage.dart`).
- Managed by Riverpod `localeControllerProvider` (`mobile_app/lib/core/l10n/locale_controller.dart`) and preloaded in `mobile_app/lib/main.dart` before `runApp`.
- Because `LocaleStorage` is separate from `TokenStorage` (`FlutterSecureStorage` for JWT/auth), **the selected language remains active across app restarts, phone reboots, and user logout/login**.
- Unsupported or missing locale codes safely fall back to `'en'`.

### Language Selection Screen
- Route: **`/settings/language`** (`Settings → Language`).
- File: `mobile_app/lib/features/settings/language_screen.dart`.
- Selecting a language updates `localeControllerProvider` immediately across all mounted screens without requiring an app restart.

---

## 2. How to Add or Update Translations

1. Add or edit keys in all three ARB files:
   - `mobile_app/lib/l10n/app_en.arb`
   - `mobile_app/lib/l10n/app_am.arb`
   - `mobile_app/lib/l10n/app_om.arb`
2. Ensure placeholder names (e.g., `{time}`, `{count}`, `{name}`) match identically across all three files.
3. Regenerate the Dart localization classes from `mobile_app/`:
   ```bash
   flutter gen-l10n
   ```
