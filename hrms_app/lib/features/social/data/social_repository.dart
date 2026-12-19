import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/network/api_client.dart';
import 'social_models.dart';

class SocialRepository {
  SocialRepository(this._ref);
  final Ref _ref;
  ApiClient get _api => _ref.read(apiClientProvider);

  Future<({List<FeedPost> posts, List<UpcomingEvent> upcoming, String? nextBefore})> feed({String? before}) async {
    final j = await _api.get('/feed', query: {'limit': 15, 'before': before}) as Map<String, dynamic>;
    return (
      posts: [for (final p in (j['items'] as List)) FeedPost.fromJson(p as Map<String, dynamic>)],
      upcoming: [
        for (final u in (j['upcoming'] as List? ?? const [])) UpcomingEvent.fromJson(u as Map<String, dynamic>),
      ],
      nextBefore: j['next_before'] as String?,
    );
  }

  Future<({Map<String, int> reactions, String? mine})> react(String postId, String? reaction) async {
    final j = await _api.post('/feed/$postId/react', body: {'reaction': reaction}) as Map<String, dynamic>;
    return (
      reactions: {for (final e in (j['reactions'] as Map).entries) e.key as String: (e.value as num).toInt()},
      mine: j['my_reaction'] as String?,
    );
  }

  Future<List<FeedComment>> comments(String postId) async => [
    for (final c in (await _api.get('/feed/$postId/comments') as List)) FeedComment.fromJson(c as Map<String, dynamic>),
  ];

  Future<FeedComment> addComment(String postId, String text) async =>
      FeedComment.fromJson(await _api.post('/feed/$postId/comments', body: {'text': text}) as Map<String, dynamic>);

  Future<void> deleteComment(String id) => _api.delete('/feed/comments/$id');

  Future<({List<PersonCard> people, List<String> departments})> directory({String? q, String? department}) async {
    final j = await _api.get('/directory', query: {'q': q, 'department': department}) as Map<String, dynamic>;
    return (
      people: [for (final p in (j['items'] as List)) PersonCard.fromJson(p as Map<String, dynamic>)],
      departments: [for (final d in (j['departments'] as List)) d as String],
    );
  }

  Future<Profile> profile(String id) async =>
      Profile.fromJson(await _api.get('/directory/$id') as Map<String, dynamic>);
}

final socialRepositoryProvider = Provider<SocialRepository>(SocialRepository.new);

final profileProvider = FutureProvider.autoDispose.family<Profile, String>(
  (ref, id) => ref.read(socialRepositoryProvider).profile(id),
);
