import 'package:material_ui/material_ui.dart';

import '../../self_service/data/my_models.dart';
import '../../self_service/presentation/staff_home_screen.dart';
import 'feed_screen.dart';
import 'people_screen.dart';

/// Bottom navigation for employees: Home · Feed · People. Tabs keep their state (IndexedStack).
class StaffShell extends StatefulWidget {
  const StaffShell({super.key, required this.me});
  final MyProfile me;

  @override
  State<StaffShell> createState() => _StaffShellState();
}

class _StaffShellState extends State<StaffShell> {
  int _tab = 0;
  final _loaded = <int>{0};

  @override
  Widget build(BuildContext context) {
    final pages = <Widget>[
      StaffHomeScreen(me: widget.me),
      _loaded.contains(1) ? const FeedScreen() : const SizedBox.shrink(),
      _loaded.contains(2) ? const PeopleScreen() : const SizedBox.shrink(),
    ];
    return Scaffold(
      body: IndexedStack(index: _tab, children: pages),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (i) => setState(() {
          _tab = i;
          _loaded.add(i);
        }),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.home_outlined), selectedIcon: Icon(Icons.home), label: 'Home'),
          NavigationDestination(
            icon: Icon(Icons.dynamic_feed_outlined),
            selectedIcon: Icon(Icons.dynamic_feed),
            label: 'Feed',
          ),
          NavigationDestination(icon: Icon(Icons.groups_outlined), selectedIcon: Icon(Icons.groups), label: 'People'),
        ],
      ),
    );
  }
}
