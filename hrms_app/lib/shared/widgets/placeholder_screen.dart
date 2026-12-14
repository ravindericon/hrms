import 'package:material_ui/material_ui.dart';

/// Screens whose UI is not built yet. Lists what the real screen must do so the stub doubles as a spec.
class PlaceholderScreen extends StatelessWidget {
  const PlaceholderScreen({super.key, required this.title, required this.steps});

  final String title;
  final List<String> steps;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(title)),
    body: ListView(
      padding: const EdgeInsets.all(24),
      children: [
        Text('Not built yet. This screen will:', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 12),
        for (final (i, s) in steps.indexed)
          ListTile(
            leading: CircleAvatar(radius: 14, child: Text('${i + 1}')),
            title: Text(s),
          ),
      ],
    ),
  );
}
