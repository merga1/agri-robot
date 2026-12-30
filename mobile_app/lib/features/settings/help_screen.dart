import 'package:flutter/material.dart';
import '../../core/l10n/app_localizations.dart';

class HelpScreen extends StatelessWidget {
  const HelpScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.helpAndGuide)),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          _HelpSectionCard(
            icon: Icons.sensors_outlined,
            title: l10n.helpSensorsTitle,
            body: l10n.helpSensorsBody,
          ),
          const SizedBox(height: 12),
          _HelpSectionCard(
            icon: Icons.precision_manufacturing_outlined,
            title: l10n.helpRobotTitle,
            body: l10n.helpRobotBody,
          ),
          const SizedBox(height: 12),
          _HelpSectionCard(
            icon: Icons.cloud_off_outlined,
            title: l10n.helpOfflineTitle,
            body: l10n.helpOfflineBody,
          ),
          const SizedBox(height: 12),
          _HelpSectionCard(
            icon: Icons.notifications_active_outlined,
            title: l10n.helpBackgroundAlertsTitle,
            body: l10n.helpBackgroundAlertsBody,
          ),
        ],
      ),
    );
  }
}

class _HelpSectionCard extends StatelessWidget {
  const _HelpSectionCard({
    required this.icon,
    required this.title,
    required this.body,
  });

  final IconData icon;
  final String title;
  final String body;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                CircleAvatar(
                  radius: 18,
                  backgroundColor: colors.secondary,
                  foregroundColor: colors.primary,
                  child: Icon(icon, size: 20),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(title, style: textTheme.titleMedium),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Text(body, style: textTheme.bodyMedium),
          ],
        ),
      ),
    );
  }
}
