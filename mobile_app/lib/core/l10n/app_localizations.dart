import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';

class AppLocalizations {
  const AppLocalizations(this.locale);

  final Locale locale;

  static const supportedLocales = [
    Locale('en'),
    Locale('am'),
  ];

  static const LocalizationsDelegate<AppLocalizations> delegate =
      _AppLocalizationsDelegate();

  static AppLocalizations of(BuildContext context) {
    return Localizations.of<AppLocalizations>(context, AppLocalizations) ??
        const AppLocalizations(Locale('en'));
  }

  bool get isAmharic => locale.languageCode == 'am';

  String _t(String en, String am) => isAmharic ? am : en;

  // App & Navigation
  String get appTitle => _t('Agri Robot', 'አግሪ ሮቦት');
  String get navHome => _t('Home', 'መነሻ');
  String get navMap => _t('Map', 'ካርታ');
  String get navSchedules => _t('Schedules', 'መርሐ ግብር');
  String get navAlerts => _t('Alerts', 'ማስጠንቀቂያ');

  // Auth
  String get signIn => _t('Sign in', 'ግባ');
  String get createAccount => _t('Create account', 'መለያ ፍጠር');
  String get alreadyHaveAccount =>
      _t('Already have an account? Sign in', 'መለያ አለዎት? ይግቡ');
  String get nameLabel => _t('Name', 'ስም');
  String get emailLabel => _t('Email', 'ኢሜይል');
  String get passwordLabel => _t('Password', 'የይለፍ ቃል');
  String get confirmPasswordLabel => _t('Confirm password', 'የይለፍ ቃል ያረጋግጡ');

  // Common actions
  String get cancel => _t('Cancel', 'ሰርዝ');
  String get save => _t('Save', 'አስቀምጥ');
  String get retry => _t('Retry', 'እንደገና ሞክር');
  String get logOut => _t('Log out', 'ውጣ');
  String get logOutConfirm =>
      _t('Are you sure you want to sign out?', 'መውጣት እንደሚፈልጉ እርግጠኛ ነዎት?');

  // Dashboard
  String get myField => _t('My Field', 'የእርሻ ቦታዬ');
  String get activeDevices => _t('Active devices', 'ንቁ መሣሪያዎች');
  String onlineFraction(int online, int total) => isAmharic
      ? '$online / $total በመስመር ላይ'
      : '$online / $total online';
  String get latestAlert => _t('Latest alert', 'የቅርብ ማስጠንቀቂያ');
  String get noRecentAlerts => _t('No recent alerts', 'የቅርብ ጊዜ ማስጠንቀቂያ የለም');
  String get noDevicesYet => _t('No devices yet', 'እስካሁን መሣሪያ የለም');
  String get noDevicesSubtitle => _t(
        'Add a soil node or agricultural robot to start monitoring your field.',
        'እርሻዎን መከታተል ለመጀመር የአፈር ሴንሰር ወይም ሮቦት ያክሉ።',
      );
  String get addDevice => _t('Add device', 'መሣሪያ አክል');
  String get unableToLoadDevices =>
      _t('Unable to load your field devices.', 'የእርሻ መሣሪያዎችን መጫን አልተቻለም።');
  String get controlRobot => _t('Control robot', 'ሮቦት ተቆጣጠር');
  String get view => _t('View', 'እይ');

  // Menu
  String get fields => _t('Fields', 'ማሳዎች');
  String get missions => _t('Missions', 'ተልዕኮዎች');
  String get operationLog => _t('Operation Log', 'የሥራ መዝገብ');
  String get notifications => _t('Notifications', 'ማሳወቂያዎች');
  String get settings => _t('Settings', 'ቅንብሮች');
  String get helpAndGuide => _t('Help & Guide', 'እገዛ እና መመሪያ');

  // Sensors
  String get moisture => _t('Moisture', 'እርጥበት');
  String get ph => _t('pH', 'ፒኤች (pH)');
  String get temperature => _t('Temperature', 'ሙቀት');
  String get humidity => _t('Humidity', 'የአየር እርጥበት');
  String get nitrogen => _t('Nitrogen (N)', 'ናይትሮጅን (N)');
  String get phosphorus => _t('Phosphorus (P)', 'ፎስፈረስ (P)');
  String get potassium => _t('Potassium (K)', 'ፖታሲየም (K)');
  String get ec => _t('EC', 'ኢሲ (EC)');
  String get salinity => _t('Salinity', 'ጨዋማነት');
  String get battery => _t('Battery', 'ባትሪ');

  // Offline Cache Banner
  String offlineCachedData(String timeText) => isAmharic
      ? 'ከመስመር ውጭ — የተቀመጠ መረጃ ($timeText)'
      : 'Offline — showing cached data ($timeText)';

  // Settings
  String get language => _t('Language', 'ቋንቋ');
  String get chooseLanguage => _t('Choose language', 'ቋንቋ ይምረጡ');
  String get englishLabel => 'English';
  String get amharicLabel => 'አማርኛ (Amharic)';
  String get pushActiveSubtitle =>
      _t('Push notifications active', 'የግፊት ማሳወቂያዎች ነቅተዋል');
  String get pushInactiveSubtitle =>
      _t('Alerts, robot events, quiet hours', 'ማስጠንቀቂያዎች፣ የሮቦት ሁኔታ፣ የጸጥታ ሰዓት');
  String get alertRules => _t('Alert rules', 'የማስጠንቀቂያ ደንቦች');
  String get alertRulesSubtitle =>
      _t('Manage metric thresholds', 'የሴንሰር ወሰኖችን ያስተዳድሩ');
  String get helpSubtitle => _t(
        'Thresholds, robot safety, offline maps & alerts',
        'የሴንሰር ወሰኖች፣ የሮቦት ደህንነት፣ ካርታ እና ማሳወቂያ',
      );

  // Help screen
  String get helpSensorsTitle => _t('Soil & Crop Thresholds', 'የአፈር እና ሰብል ወሰኖች');
  String get helpSensorsBody => _t(
        '• Moisture below 25% shows a critical alert.\n'
            '• Soil pH outside 5.5–7.5 triggers a warning.\n'
            '• Temperature above 35°C triggers a heat warning.\n'
            '• Battery below 3.5V indicates the sensor node needs charging.',
        '• እርጥበት ከ25% በታች ሲሆን አስቸኳይ ማስጠንቀቂያ ያሳያል።\n'
            '• የአፈር pH ከ5.5–7.5 ውጭ ሲሆን ማስጠንቀቂያ ይሰጣል።\n'
            '• ሙቀት ከ35°C በላይ ሲሆን የሙቀት ማስጠንቀቂያ ያሳያል።\n'
            '• ባትሪ ከ3.5V በታች ሲሆን ሴንሰሩ ቻርጅ እንደሚያስፈልገው ያሳያል።',
      );

  String get helpRobotTitle => _t('Robot Control & Safety', 'የሮቦት ቁጥጥር እና ደህንነት');
  String get helpRobotBody => _t(
        '• Only one phone can hold manual drive control at a time (lease lock).\n'
            '• Releasing the drive pad or losing signal for 500 ms automatically stops the robot.\n'
            '• Hold Emergency Stop for 1 second to halt all motion immediately, even if another phone holds control.',
        '• በአንድ ጊዜ አንድ ስልክ ብቻ የእጅ መንዳት ቁጥጥርን መያዝ ይችላል።\n'
            '• መቆጣጠሪያውን ሲለቁ ወይም ግንኙነት ለ500 ሚሊሰከንድ ሲቋረጥ ሮቦቱ በራሱ ይቆማል።\n'
            '• አስቸኳይ ማቆሚያን ለ1 ሰከንድ ይዘው በመጫን ማንኛውንም እንቅስቃሴ ወዲያው ማቆም ይችላሉ።',
      );

  String get helpOfflineTitle => _t('Offline Maps & Cached Readings', 'ከመስመር ውጭ ካርታ እና መረጃ');
  String get helpOfflineBody => _t(
        '• When your connection drops, the Home and Alerts screens keep showing your last saved devices, sensor values, and alerts.\n'
            '• On the Map screen, use "Download this area" (zoom 13–17) before going to fields without mobile data.',
        '• ኢንተርኔት ሲቋረጥ የመነሻ እና የማስጠንቀቂያ ገጾች መጨረሻ የተቀመጠውን መረጃ ማሳየት ይቀጥላሉ።\n'
            '• ወደ እርሻ ከመሄድዎ በፊት በካርታ ገጽ ላይ ቦታውን ለከመስመር ውጭ አገልግሎት ያውርዱ።',
      );

  String get helpBackgroundAlertsTitle =>
      _t('Reliable Phone Notifications', 'አስተማማኝ የስልክ ማሳወቂያዎች');
  String get helpBackgroundAlertsBody => _t(
        '• On Tecno, Infinix, Xiaomi, and Huawei phones, background alerts may be delayed unless Auto-start is enabled and Battery Optimization is turned off for Agri Robot in Android Settings.',
        '• በTecno፣ Infinix፣ Xiaomi እና Huawei ስልኮች ላይ ማሳወቂያ በሰዓቱ እንዲደርስ በስልክ ቅንብር ውስጥ Auto-start ይፍቀዱ እና የባትሪ ቁጠባን (Battery Optimization) ለAgri Robot ያጥፉ።',
      );
}

class _AppLocalizationsDelegate
    extends LocalizationsDelegate<AppLocalizations> {
  const _AppLocalizationsDelegate();

  @override
  bool isSupported(Locale locale) =>
      locale.languageCode == 'en' || locale.languageCode == 'am';

  @override
  Future<AppLocalizations> load(Locale locale) {
    return SynchronousFuture<AppLocalizations>(AppLocalizations(locale));
  }

  @override
  bool shouldReload(_AppLocalizationsDelegate old) => false;
}

extension AppLocalizationsContext on BuildContext {
  AppLocalizations get l10n => AppLocalizations.of(this);
}
