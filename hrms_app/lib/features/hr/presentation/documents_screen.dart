import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../../core/network/api_exception.dart';
import '../../leave/presentation/leave_widgets.dart';
import '../data/hr_models.dart';
import '../data/hr_repository.dart';

/// The documents every employee is asked for (checklist at the top).
const _required = [
  ('pan', 'PAN card'),
  ('aadhaar', 'Aadhaar card'),
  ('uan', 'UAN (PF number)'),
  ('class10', '10th marksheet'),
  ('class12', '12th marksheet'),
  ('degree', 'Degree / diploma'),
];

/// My documents: identity numbers and education certificates, uploaded by me or by HR.
class DocumentsScreen extends ConsumerWidget {
  const DocumentsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final data = ref.watch(myDocumentsProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('My documents')),
      floatingActionButton: data.hasValue
          ? FloatingActionButton.extended(
              onPressed: () => _upload(context, ref, data.value!.types, data.value!.docs),
              icon: const Icon(Icons.upload_file),
              label: const Text('Upload'),
            )
          : null,
      body: RefreshIndicator(
        onRefresh: () => ref.refresh(myDocumentsProvider.future),
        child: switch (data) {
          AsyncData(:final value) => _body(context, ref, value.docs, value.types),
          AsyncError(:final error) => ListView(
            children: [
              const SizedBox(height: 120),
              Center(child: Text(error is ApiException ? error.message : '$error')),
            ],
          ),
          _ => const Center(child: CircularProgressIndicator()),
        },
      ),
    );
  }

  Widget _body(BuildContext context, WidgetRef ref, List<EmpDocument> docs, List<DocType> types) {
    final text = Theme.of(context).textTheme;
    final done = {
      for (final d in docs)
        if (d.status != 'rejected') d.type,
    };
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 96),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Checklist  ${_required.where((r) => done.contains(r.$1)).length}/${_required.length}',
                  style: text.titleSmall,
                ),
                const SizedBox(height: 8),
                for (final r in _required)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 3),
                    child: Row(
                      children: [
                        Icon(
                          done.contains(r.$1) ? Icons.check_circle : Icons.radio_button_unchecked,
                          size: 18,
                          color: done.contains(r.$1) ? Brand.success : Brand.muted,
                        ),
                        const SizedBox(width: 8),
                        Expanded(child: Text(r.$2)),
                        if (!done.contains(r.$1))
                          TextButton(
                            onPressed: () => _upload(context, ref, types, docs, preselect: r.$1),
                            child: const Text('Add'),
                          ),
                      ],
                    ),
                  ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 8),
        Text('Uploaded', style: text.titleMedium),
        if (docs.isEmpty)
          const Padding(
            padding: EdgeInsets.all(24),
            child: Center(child: Text('Nothing uploaded yet')),
          ),
        for (final d in docs) _DocCard(d),
      ],
    );
  }

  Future<void> _upload(
    BuildContext context,
    WidgetRef ref,
    List<DocType> types,
    List<EmpDocument> docs, {
    String? preselect,
  }) async {
    final ok = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => _UploadSheet(types: types, existing: docs, preselect: preselect),
    );
    if (ok == true) ref.invalidate(myDocumentsProvider);
  }
}

class _DocCard extends ConsumerWidget {
  const _DocCard(this.d);
  final EmpDocument d;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final text = Theme.of(context).textTheme;
    final details = d.details.entries.where((e) => e.key != 'degree').map((e) => e.value).join(' · ');
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(
                  d.type == 'degree' || d.type.startsWith('class') ? Icons.school_outlined : Icons.badge_outlined,
                  color: Brand.blueDark,
                ),
                const SizedBox(width: 10),
                Expanded(child: Text(d.title, style: text.titleSmall)),
                LeaveStatusChip(d.status),
              ],
            ),
            if (d.number != null) Padding(padding: const EdgeInsets.only(top: 6), child: Text(d.number!)),
            if (details.isNotEmpty) Text(details, style: text.bodySmall),
            if (d.rejectReason != null)
              Text('Rejected: ${d.rejectReason}', style: text.bodySmall?.copyWith(color: Brand.danger)),
            Row(
              children: [
                Text(d.uploadedVia == 'dashboard' ? 'Added by HR' : 'Uploaded by you', style: text.bodySmall),
                const Spacer(),
                if (d.hasFile)
                  TextButton.icon(
                    onPressed: () async {
                      try {
                        await ref
                            .read(hrRepositoryProvider)
                            .openFile('/documents/${d.id}/file', d.fileName ?? '${d.type}.pdf');
                      } on ApiException catch (e) {
                        if (context.mounted) {
                          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
                        }
                      }
                    },
                    icon: const Icon(Icons.visibility_outlined, size: 18),
                    label: const Text('View'),
                  ),
                if (d.status != 'verified')
                  IconButton(
                    tooltip: 'Delete',
                    icon: const Icon(Icons.delete_outline),
                    onPressed: () async {
                      final yes = await showDialog<bool>(
                        context: context,
                        builder: (c) => AlertDialog(
                          title: Text('Delete ${d.title}?'),
                          actions: [
                            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Keep')),
                            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Delete')),
                          ],
                        ),
                      );
                      if (yes != true) return;
                      try {
                        await ref.read(hrRepositoryProvider).deleteDocument(d.id);
                        ref.invalidate(myDocumentsProvider);
                      } on ApiException catch (e) {
                        if (context.mounted) {
                          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
                        }
                      }
                    },
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _UploadSheet extends ConsumerStatefulWidget {
  const _UploadSheet({required this.types, required this.existing, this.preselect});
  final List<DocType> types;
  final List<EmpDocument> existing;
  final String? preselect;

  @override
  ConsumerState<_UploadSheet> createState() => _UploadSheetState();
}

class _UploadSheetState extends ConsumerState<_UploadSheet> {
  late String? _type = widget.preselect;
  final _number = TextEditingController();
  final _fields = <String, TextEditingController>{};
  Uint8List? _bytes;
  String? _fileName;
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _number.dispose();
    for (final c in _fields.values) {
      c.dispose();
    }
    super.dispose();
  }

  TextEditingController _f(String key) => _fields.putIfAbsent(key, TextEditingController.new);

  Future<void> _pick() async {
    final f = await FilePicker.pickFile(
      type: FileType.custom,
      allowedExtensions: ['pdf', 'jpg', 'jpeg', 'png', 'webp'],
    );
    if (f == null) return;
    final bytes = await f.readAsBytes();
    if (bytes.length > 5 * 1024 * 1024) {
      setState(() => _error = 'File is larger than 5 MB');
      return;
    }
    setState(() {
      _bytes = bytes;
      _fileName = f.name;
      _error = null;
    });
  }

  Future<void> _submit(DocType t) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref
          .read(hrRepositoryProvider)
          .uploadDocument(
            type: t.code,
            number: t.hasNumber ? _number.text : null,
            details: {
              for (final f in t.fields)
                if (_f(f.key).text.trim().isNotEmpty) f.key: _f(f.key).text.trim(),
            },
            bytes: _bytes,
            fileName: _fileName,
          );
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    // single-copy types that are already pending/verified can't be added again
    final taken = {
      for (final d in widget.existing)
        if (d.status != 'rejected') d.type,
    };
    final choices = widget.types.where((t) => t.multiple || !taken.contains(t.code)).toList();
    final t = choices.where((x) => x.code == _type).firstOrNull;
    final ready = t != null && (!t.fileRequired || _bytes != null) && (!t.hasNumber || _number.text.trim().isNotEmpty);
    return Padding(
      padding: EdgeInsets.fromLTRB(20, 0, 20, MediaQuery.viewInsetsOf(context).bottom + 20),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('Upload document', style: Theme.of(context).textTheme.titleLarge),
            const SizedBox(height: 16),
            DropdownButtonFormField<String>(
              initialValue: t?.code,
              decoration: const InputDecoration(labelText: 'Document type'),
              items: [for (final c in choices) DropdownMenuItem(value: c.code, child: Text(c.label))],
              onChanged: (v) => setState(() => _type = v),
            ),
            if (t != null && t.hasNumber) ...[
              const SizedBox(height: 12),
              TextField(
                controller: _number,
                textCapitalization: TextCapitalization.characters,
                onChanged: (_) => setState(() {}),
                decoration: InputDecoration(labelText: t.numberLabel ?? 'Number'),
              ),
            ],
            if (t != null)
              for (final f in t.fields) ...[
                const SizedBox(height: 12),
                TextField(
                  controller: _f(f.key),
                  decoration: InputDecoration(labelText: f.label),
                ),
              ],
            if (t != null && (t.fileRequired || t.code == 'uan')) ...[
              const SizedBox(height: 12),
              OutlinedButton.icon(
                onPressed: _pick,
                icon: Icon(
                  _bytes == null ? Icons.attach_file : Icons.check_circle,
                  color: _bytes == null ? null : Brand.success,
                ),
                label: Text(
                  _fileName ?? (t.fileRequired ? 'Choose PDF or photo (required)' : 'Attach file (optional)'),
                ),
                style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(52)),
              ),
            ],
            if (_error != null)
              Padding(
                padding: const EdgeInsets.only(top: 10),
                child: Text(_error!, style: const TextStyle(color: Brand.danger)),
              ),
            const SizedBox(height: 16),
            FilledButton.icon(
              onPressed: ready && !_busy ? () => _submit(t) : null,
              icon: _busy
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.cloud_upload),
              label: const Text('Upload'),
            ),
            const SizedBox(height: 6),
            Text(
              'HR will verify it. PDF, JPG or PNG up to 5 MB.',
              textAlign: TextAlign.center,
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
        ),
      ),
    );
  }
}
