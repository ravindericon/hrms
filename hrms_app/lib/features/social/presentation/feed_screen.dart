import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../app/theme.dart';
import '../../../core/network/api_exception.dart';
import '../data/social_models.dart';
import '../data/social_repository.dart';

const _reactions = {'like': '👍', 'celebrate': '🎉', 'love': '❤️'};

/// Visual theme per post kind.
({List<Color> gradient, String emoji, String tag}) _theme(String kind) => switch (kind) {
  'birthday' => (gradient: const [Color(0xFFFFE4EC), Color(0xFFFFF4D6)], emoji: '🎂', tag: 'Birthday'),
  'anniversary' => (gradient: const [Color(0xFFE3F4FD), Color(0xFFEDE9FE)], emoji: '🏆', tag: 'Work anniversary'),
  'new_joiner' => (gradient: const [Color(0xFFDCFCE7), Color(0xFFE3F4FD)], emoji: '👋', tag: 'New joiner'),
  'holiday' => (gradient: const [Color(0xFFFEF4DC), Color(0xFFFDE2C4)], emoji: '🪔', tag: 'Holiday'),
  _ => (gradient: const [Colors.white, Colors.white], emoji: '📣', tag: 'Announcement'),
};

/// Company feed: birthdays, work anniversaries, new joiners, holidays and HR announcements. Infinite scroll.
class FeedScreen extends ConsumerStatefulWidget {
  const FeedScreen({super.key});

  @override
  ConsumerState<FeedScreen> createState() => _FeedScreenState();
}

class _FeedScreenState extends ConsumerState<FeedScreen> {
  final _posts = <FeedPost>[];
  List<UpcomingEvent> _upcoming = const [];
  String? _next;
  bool _loading = false;
  bool _done = false;
  String? _error;
  final _scroll = ScrollController();

  @override
  void initState() {
    super.initState();
    _scroll.addListener(() {
      if (_scroll.position.pixels > _scroll.position.maxScrollExtent - 600) _load();
    });
    _load(reset: true);
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _load({bool reset = false}) async {
    if (_loading || (_done && !reset)) return;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final r = await ref.read(socialRepositoryProvider).feed(before: reset ? null : _next);
      setState(() {
        if (reset) {
          _posts.clear();
          _upcoming = r.upcoming;
        }
        _posts.addAll(r.posts);
        _next = r.nextBefore;
        _done = r.nextBefore == null;
      });
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  void _replace(FeedPost p) {
    final i = _posts.indexWhere((x) => x.id == p.id);
    if (i >= 0) setState(() => _posts[i] = p);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Feed')),
      body: RefreshIndicator(
        onRefresh: () => _load(reset: true),
        child: ListView.builder(
          controller: _scroll,
          padding: const EdgeInsets.fromLTRB(12, 12, 12, 24),
          itemCount: _posts.length + 2,
          itemBuilder: (context, i) {
            if (i == 0) return _upcoming.isEmpty ? const SizedBox.shrink() : _UpcomingStrip(_upcoming);
            if (i == _posts.length + 1) {
              if (_error != null) {
                return Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    children: [
                      Text(_error!),
                      TextButton(
                        onPressed: () => _load(reset: _posts.isEmpty),
                        child: const Text('Retry'),
                      ),
                    ],
                  ),
                );
              }
              if (_loading) {
                return const Padding(
                  padding: EdgeInsets.all(24),
                  child: Center(child: CircularProgressIndicator()),
                );
              }
              return Padding(
                padding: const EdgeInsets.all(24),
                child: Center(
                  child: Text(
                    _posts.isEmpty ? 'Nothing here yet' : "You're all caught up 🎉",
                    style: const TextStyle(color: Brand.inkSoft),
                  ),
                ),
              );
            }
            return _PostCard(_posts[i - 1], onChanged: _replace);
          },
        ),
      ),
    );
  }
}

class _UpcomingStrip extends StatelessWidget {
  const _UpcomingStrip(this.items);
  final List<UpcomingEvent> items;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      const Padding(
        padding: EdgeInsets.only(left: 4, bottom: 8),
        child: Text(
          'Coming up',
          style: TextStyle(fontWeight: FontWeight.w700, color: Brand.inkSoft),
        ),
      ),
      SizedBox(
        height: 92,
        child: ListView.separated(
          scrollDirection: Axis.horizontal,
          itemCount: items.length,
          separatorBuilder: (_, _) => const SizedBox(width: 8),
          itemBuilder: (context, i) {
            final e = items[i];
            final when = e.inDays == 1 ? 'Tomorrow' : 'In ${e.inDays} days';
            return InkWell(
              onTap: () => context.push('/people/${e.person.id}'),
              borderRadius: BorderRadius.circular(Brand.radius),
              child: Container(
                width: 150,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(Brand.radius),
                  border: Border.all(color: Brand.border),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      e.kind == 'birthday' ? '🎂 Birthday' : '🏆 ${e.years} yr anniversary',
                      style: const TextStyle(fontSize: 11, color: Brand.inkSoft),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      e.person.name,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    const Spacer(),
                    Text(
                      when,
                      style: const TextStyle(color: Brand.blueDark, fontWeight: FontWeight.w600, fontSize: 12),
                    ),
                  ],
                ),
              ),
            );
          },
        ),
      ),
      const SizedBox(height: 12),
    ],
  );
}

class _PostCard extends ConsumerStatefulWidget {
  const _PostCard(this.post, {required this.onChanged});
  final FeedPost post;
  final ValueChanged<FeedPost> onChanged;

  @override
  ConsumerState<_PostCard> createState() => _PostCardState();
}

class _PostCardState extends ConsumerState<_PostCard> {
  Future<void> _react(String r) async {
    final p = widget.post;
    final newMine = p.myReaction == r ? null : r;
    // optimistic update
    final counts = Map<String, int>.of(p.reactions);
    if (p.myReaction != null) counts[p.myReaction!] = (counts[p.myReaction!] ?? 1) - 1;
    if (newMine != null) counts[newMine] = (counts[newMine] ?? 0) + 1;
    counts.removeWhere((_, v) => v <= 0);
    widget.onChanged(p.copyWith(reactions: counts, myReaction: newMine, clearMine: newMine == null));
    try {
      final res = await ref.read(socialRepositoryProvider).react(p.id, newMine);
      widget.onChanged(p.copyWith(reactions: res.reactions, myReaction: res.mine, clearMine: res.mine == null));
    } on ApiException {
      widget.onChanged(p);
    }
  }

  Future<void> _openComments() async {
    final n = await showModalBottomSheet<int>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => _CommentsSheet(post: widget.post),
    );
    if (n != null) widget.onChanged(widget.post.copyWith(commentCount: n));
  }

  @override
  Widget build(BuildContext context) {
    final p = widget.post;
    final t = _theme(p.kind);
    final text = Theme.of(context).textTheme;
    final isEvent = p.kind != 'announcement';
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // header
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 12, 14, 8),
            child: Row(
              children: [
                CircleAvatar(
                  radius: 18,
                  backgroundColor: isEvent ? Brand.goldTint : Brand.blueTint,
                  child: Text(isEvent ? t.emoji : '📣', style: const TextStyle(fontSize: 16)),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(p.kind == 'announcement' ? (p.author ?? 'HR') : 'Company', style: text.titleSmall),
                      Text('${t.tag} · ${timeAgo(p.createdAt)}', style: text.bodySmall?.copyWith(color: Brand.inkSoft)),
                    ],
                  ),
                ),
                if (p.pinned) const Icon(Icons.push_pin, size: 18, color: Brand.goldDark),
              ],
            ),
          ),
          // celebration banner
          if (isEvent)
            InkWell(
              onTap: p.staff == null ? null : () => context.push('/people/${p.staff!.id}'),
              child: Container(
                margin: const EdgeInsets.symmetric(horizontal: 12),
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  gradient: LinearGradient(colors: t.gradient),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Row(
                  children: [
                    if (p.staff != null)
                      CircleAvatar(
                        radius: 28,
                        backgroundColor: Colors.white,
                        child: Text(
                          p.staff!.initials,
                          style: const TextStyle(color: Brand.ink, fontWeight: FontWeight.w700, fontSize: 18),
                        ),
                      )
                    else
                      Text(t.emoji, style: const TextStyle(fontSize: 40)),
                    const SizedBox(width: 14),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(p.title, style: text.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
                          if (p.staff?.subtitle.isNotEmpty ?? false)
                            Text(p.staff!.subtitle, style: text.bodySmall?.copyWith(color: Brand.inkSoft)),
                        ],
                      ),
                    ),
                    if (p.staff != null) Text(t.emoji, style: const TextStyle(fontSize: 30)),
                  ],
                ),
              ),
            )
          else
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14),
              child: Text(p.title, style: text.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
            ),
          if (p.body.isNotEmpty) Padding(padding: const EdgeInsets.fromLTRB(14, 10, 14, 0), child: Text(p.body)),
          // counts
          if (p.commentCount > 0)
            Padding(
              padding: const EdgeInsets.fromLTRB(14, 10, 14, 0),
              child: Row(
                children: [
                  const Spacer(),
                  if (p.commentCount > 0)
                    InkWell(
                      onTap: _openComments,
                      child: Text(
                        '${p.commentCount} ${p.kind == 'birthday' ? 'wish' : 'comment'}${p.commentCount == 1 ? '' : (p.kind == 'birthday' ? 'es' : 's')}',
                        style: text.bodySmall,
                      ),
                    ),
                ],
              ),
            ),
          const SizedBox(height: 10),
          // actions
          Padding(
            padding: const EdgeInsets.fromLTRB(6, 0, 6, 6),
            child: Row(
              children: [
                for (final e in _reactions.entries)
                  Padding(
                    padding: const EdgeInsets.only(right: 6),
                    child: Material(
                      color: p.myReaction == e.key ? Brand.blue : Brand.bgSoft,
                      elevation: p.myReaction == e.key ? 3 : 0,
                      shadowColor: Brand.blue.withValues(alpha: 0.4),
                      shape: StadiumBorder(
                        side: BorderSide(color: p.myReaction == e.key ? Brand.blue : Colors.transparent, width: 1.2),
                      ),
                      child: InkWell(
                        customBorder: const StadiumBorder(),
                        onTap: () => _react(e.key),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Text(e.value, style: const TextStyle(fontSize: 16)),
                              if ((p.reactions[e.key] ?? 0) > 0) ...[
                                const SizedBox(width: 5),
                                Text(
                                  '${p.reactions[e.key]}',
                                  style: TextStyle(
                                    fontWeight: FontWeight.w700,
                                    fontSize: 13,
                                    color: p.myReaction == e.key ? Colors.white : Brand.inkSoft,
                                  ),
                                ),
                              ],
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                const Spacer(),
                TextButton.icon(
                  onPressed: _openComments,
                  icon: const Icon(Icons.chat_bubble_outline, size: 18),
                  label: Text(p.kind == 'birthday' ? 'Wish' : 'Comment'),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _CommentsSheet extends ConsumerStatefulWidget {
  const _CommentsSheet({required this.post});
  final FeedPost post;

  @override
  ConsumerState<_CommentsSheet> createState() => _CommentsSheetState();
}

class _CommentsSheetState extends ConsumerState<_CommentsSheet> {
  List<FeedComment>? _items;
  final _text = TextEditingController();
  bool _sending = false;

  @override
  void initState() {
    super.initState();
    ref.read(socialRepositoryProvider).comments(widget.post.id).then((v) {
      if (mounted) setState(() => _items = v);
    });
  }

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final t = _text.text.trim();
    if (t.isEmpty) return;
    setState(() => _sending = true);
    try {
      final c = await ref.read(socialRepositoryProvider).addComment(widget.post.id, t);
      _text.clear();
      setState(() => _items = [...?_items, c]);
    } on ApiException catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final birthday = widget.post.kind == 'birthday';
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) Navigator.pop(context, _items?.length ?? widget.post.commentCount);
      },
      child: Padding(
        padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
        child: SizedBox(
          height: MediaQuery.sizeOf(context).height * 0.6,
          child: Column(
            children: [
              Text(birthday ? 'Wishes' : 'Comments', style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: 8),
              Expanded(
                child: _items == null
                    ? const Center(child: CircularProgressIndicator())
                    : _items!.isEmpty
                    ? Center(child: Text(birthday ? 'Be the first to wish!' : 'No comments yet'))
                    : ListView(
                        padding: const EdgeInsets.symmetric(horizontal: 16),
                        children: [
                          for (final c in _items!)
                            ListTile(
                              contentPadding: EdgeInsets.zero,
                              leading: CircleAvatar(
                                backgroundColor: Brand.blueTint,
                                child: Text(c.name[0], style: const TextStyle(color: Brand.blueDark)),
                              ),
                              title: Text(c.name, style: const TextStyle(fontWeight: FontWeight.w600)),
                              subtitle: Text(c.text),
                              trailing: c.mine
                                  ? IconButton(
                                      icon: const Icon(Icons.delete_outline, size: 18),
                                      onPressed: () async {
                                        await ref.read(socialRepositoryProvider).deleteComment(c.id);
                                        setState(() => _items = _items!.where((x) => x.id != c.id).toList());
                                      },
                                    )
                                  : Text(timeAgo(c.createdAt), style: Theme.of(context).textTheme.bodySmall),
                            ),
                        ],
                      ),
              ),
              if (birthday)
                SizedBox(
                  height: 40,
                  child: ListView(
                    scrollDirection: Axis.horizontal,
                    padding: const EdgeInsets.symmetric(horizontal: 12),
                    children: [
                      for (final s in ['Happy birthday! 🎂', 'Many happy returns! 🎉', 'Have a great year ahead! 🥳'])
                        Padding(
                          padding: const EdgeInsets.only(right: 6),
                          child: ActionChip(label: Text(s), onPressed: () => _text.text = s),
                        ),
                    ],
                  ),
                ),
              Padding(
                padding: const EdgeInsets.fromLTRB(12, 6, 12, 12),
                child: Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _text,
                        minLines: 1,
                        maxLines: 3,
                        maxLength: 500,
                        decoration: InputDecoration(
                          hintText: birthday ? 'Write a wish…' : 'Write a comment…',
                          counterText: '',
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    IconButton.filled(onPressed: _sending ? null : _send, icon: const Icon(Icons.send)),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
