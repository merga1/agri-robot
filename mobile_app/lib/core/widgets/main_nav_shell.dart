import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../l10n/app_localizations.dart';
import '../providers.dart';

class MainNavShell extends ConsumerWidget {
  const MainNavShell({
    super.key,
    required this.navigationShell,
  });

  final StatefulNavigationShell navigationShell;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final unackedCount = ref.watch(unreadAlertCountProvider);
    final cs = Theme.of(context).colorScheme;
    final l10n = context.l10n;

    return Scaffold(
      body: navigationShell,
      bottomNavigationBar: NavigationBar(
        selectedIndex: navigationShell.currentIndex,
        onDestinationSelected: (index) {
          navigationShell.goBranch(
            index,
            initialLocation: index == navigationShell.currentIndex,
          );
        },
        destinations: [
          NavigationDestination(
            icon: const Icon(Icons.home_outlined),
            selectedIcon: const Icon(Icons.home),
            label: l10n.navHome,
          ),
          NavigationDestination(
            icon: const Icon(Icons.map_outlined),
            selectedIcon: const Icon(Icons.map),
            label: l10n.navMap,
          ),
          NavigationDestination(
            icon: const Icon(Icons.schedule_outlined),
            selectedIcon: const Icon(Icons.schedule),
            label: l10n.navSchedules,
          ),
          NavigationDestination(
            icon: Badge(
              isLabelVisible: unackedCount > 0,
              label: Text('$unackedCount'),
              backgroundColor: cs.error,
              textColor: cs.onError,
              child: const Icon(Icons.notifications_outlined),
            ),
            selectedIcon: Badge(
              isLabelVisible: unackedCount > 0,
              label: Text('$unackedCount'),
              backgroundColor: cs.error,
              textColor: cs.onError,
              child: const Icon(Icons.notifications),
            ),
            label: l10n.navAlerts,
          ),
        ],
      ),
    );
  }
}
