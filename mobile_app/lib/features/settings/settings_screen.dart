import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/l10n/app_localizations.dart';
import '../../core/providers.dart';
import '../../core/widgets/server_url_button.dart';
import '../auth/auth_controller.dart';

class SettingsScreen extends ConsumerWidget {
  const SettingsScreen({super.key});

  Future<void> _confirmLogout(BuildContext context, WidgetRef ref) async {
    final l10n = context.l10n;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text(l10n.logOut),
        content: Text(l10n.logOutConfirm),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: Text(l10n.cancel),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: Text(l10n.logOut),
          ),
        ],
      ),
    );
    if (confirmed == true) {
      await ref.read(authControllerProvider.notifier).logout();
    }
  }

  Future<void> _chooseLanguage(BuildContext context, WidgetRef ref) async {
    final l10n = context.l10n;
    final current = ref.read(localeProvider).languageCode;
    final selected = await showDialog<String>(
      context: context,
      builder: (dialogContext) => SimpleDialog(
        title: Text(l10n.chooseLanguage),
        children: [
          ListTile(
            title: Text(l10n.englishLabel),
            trailing: current == 'en' ? const Icon(Icons.check) : null,
            onTap: () => Navigator.pop(dialogContext, 'en'),
          ),
          ListTile(
            title: Text(l10n.amharicLabel),
            trailing: current == 'am' ? const Icon(Icons.check) : null,
            onTap: () => Navigator.pop(dialogContext, 'am'),
          ),
        ],
      ),
    );
    if (selected != null) {
      await ref.read(localeProvider.notifier).setLocale(selected);
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final colors = Theme.of(context).colorScheme;
    final l10n = context.l10n;
    final pushState = ref.watch(pushStateProvider);
    final currentLocale = ref.watch(localeProvider);

    return Scaffold(
      appBar: AppBar(title: Text(l10n.settings)),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            child: Column(
              children: [
                ListTile(
                  leading: const Icon(Icons.language_outlined),
                  title: Text(l10n.language),
                  subtitle: Text(
                    currentLocale.languageCode == 'am'
                        ? l10n.amharicLabel
                        : l10n.englishLabel,
                  ),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => _chooseLanguage(context, ref),
                ),
                Divider(height: 1, color: colors.outline.withValues(alpha: 0.5)),
                ListTile(
                  leading: const Icon(Icons.notifications_outlined),
                  title: Text(l10n.notifications),
                  subtitle: Text(
                    pushState.tokenRegistered
                        ? l10n.pushActiveSubtitle
                        : l10n.pushInactiveSubtitle,
                  ),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => context.push('/settings/notifications'),
                ),
                Divider(height: 1, color: colors.outline.withValues(alpha: 0.5)),
                ListTile(
                  leading: const Icon(Icons.rule_outlined),
                  title: Text(l10n.alertRules),
                  subtitle: Text(l10n.alertRulesSubtitle),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => context.push('/alerts'),
                ),
                Divider(height: 1, color: colors.outline.withValues(alpha: 0.5)),
                ListTile(
                  leading: const Icon(Icons.help_outline),
                  title: Text(l10n.helpAndGuide),
                  subtitle: Text(l10n.helpSubtitle),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => context.push('/help'),
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),
          const Center(child: ServerUrlButton()),
          const SizedBox(height: 16),
          OutlinedButton.icon(
            onPressed: () => _confirmLogout(context, ref),
            icon: const Icon(Icons.logout),
            label: Text(l10n.logOut),
          ),
        ],
      ),
    );
  }
}
